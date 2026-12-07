"""StockLens FastAPI 入口。"""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse

from ..group.api import router as group_router
from ..report.html import render_report_html
from ..report.builder import build_report
from .config import settings, validate_run_id
from .events import hub
from .models import AnalysisRun, AnalyzeRequest, RunStatus, TERMINAL_RUN_STATUSES
from .pipeline import _snapshot, create_run, live_run, retryable_agents, run_analysis
from .storage import JsonStore
from ..argi.transport import live_allowed

store = JsonStore(settings.artifacts_dir)
_background_tasks: dict[str, asyncio.Task] = {}

app = FastAPI(title="StockLens API", version="2.0.0")
app.state.group_store = lambda: store
app.include_router(group_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _report_coverage(run: AnalysisRun) -> AnalysisRun:
    if live_run(run) and run.report is not None and run.report.coverage is None:
        previous = run.report
        outputs = run.agent_outputs or previous.agent_outputs
        run.report = build_report(run, outputs, run.data_mode, run.market_data, run.as_of)
        run.report.generated_at = previous.generated_at
        run.agent_outputs = outputs
        if run.status == RunStatus.COMPLETED and not run.report.coverage.synthesized:
            run.status = RunStatus.PARTIAL
    return run


def _get_run(run_id: str) -> AnalysisRun:
    if not validate_run_id(run_id):
        raise HTTPException(status_code=400, detail="非法 runId")
    run = store.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="分析任务不存在")
    return _report_coverage(run)


def _public_snapshot(run: AnalysisRun) -> dict[str, Any]:
    return {**_snapshot(run), "active": run.run_id in _background_tasks}


def _queue_run(run: AnalysisRun, only_agent: str | None = None) -> dict[str, Any]:
    task = asyncio.create_task(run_analysis(run.run_id, store, only_agent=only_agent))
    _background_tasks[run.run_id] = task
    task.add_done_callback(lambda _: _background_tasks.pop(run.run_id, None))
    return _public_snapshot(run)


def _recoverable_run(run_id: str) -> AnalysisRun:
    run = _get_run(run_id)
    if run_id in _background_tasks:
        raise HTTPException(status_code=409, detail="该研究正在执行。")
    if live_run(run) and (not settings.is_live or not settings.arti_api_key):
        raise HTTPException(status_code=503, detail="请启用 ARTi 并配置 ARTI_API_KEY 后再继续。")
    if live_run(run) and os.getenv("ARTI_ALLOW_LIVE", "").lower() != "true":
        raise HTTPException(status_code=403, detail="真实调用未启用，请先设置 ARTI_ALLOW_LIVE=true。")
    return run


def _sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _event_stream(run_id: str, request: Request):
    queue = await hub.subscribe(run_id)
    try:
        yield "retry: 3000\n\n"

        current = _get_run(run_id)
        if current:
            yield _sse("snapshot", _public_snapshot(current))
        if current.status in TERMINAL_RUN_STATUSES and run_id not in _background_tasks:
            yield _sse("done", {"run_id": run_id, "status": current.status.value})
            return

        while True:
            if await request.is_disconnected():
                break
            try:
                message = await asyncio.wait_for(queue.get(), timeout=15)
            except asyncio.TimeoutError:
                yield ": keepalive\n\n"
                current = _get_run(run_id)
                if current.status in TERMINAL_RUN_STATUSES and run_id not in _background_tasks:
                    yield _sse("snapshot", _public_snapshot(current))
                    yield _sse("done", {"run_id": run_id, "status": current.status.value})
                    break
                continue

            yield _sse(message["event"], message["data"])
            if message["event"] in {"done", "failed"}:
                break
    finally:
        await hub.unsubscribe(run_id, queue)


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "stocklens"}


@app.get("/api/config")
async def config() -> dict[str, Any]:
    """只返回非敏感配置，便于前端显示当前模式。"""
    return {
        "mode": settings.mode,
        "arti_configured": bool(settings.arti_api_key),
        "live_enabled": settings.is_live and bool(settings.arti_api_key) and live_allowed(),
        "analysis_engine": "arti" if settings.is_live else "mock",
        "data_mode_note": (
            "7 个 Agent 使用 ARTi arti-chat"
            if settings.is_live and settings.arti_api_key
            else "等待配置 ARTI_API_KEY" if settings.is_live
            else "使用离线示例数据"
        ),
    }


@app.post("/api/analyses", status_code=202)
async def start_analysis(request: AnalyzeRequest) -> dict[str, Any]:
    if settings.is_live and os.getenv("ARTI_ALLOW_LIVE", "").lower() != "true":
        raise HTTPException(status_code=403, detail="真实调用未启用，请先设置 ARTI_ALLOW_LIVE=true。")
    if settings.is_live and not settings.arti_api_key:
        raise HTTPException(status_code=503, detail="请在后端配置 ARTI_API_KEY 后重启服务。")
    run = create_run(request, store)
    return _queue_run(run)


@app.post("/api/analyses/{run_id}/resume", status_code=202)
async def resume_analysis(run_id: str) -> dict[str, Any]:
    run = _recoverable_run(run_id)
    if run.status == RunStatus.COMPLETED and not retryable_agents(run):
        raise HTTPException(status_code=409, detail="所有角色均已完成。")
    return _queue_run(run)


@app.post("/api/analyses/{run_id}/agents/{agent}/retry", status_code=202)
async def retry_analysis_agent(run_id: str, agent: str) -> dict[str, Any]:
    run = _recoverable_run(run_id)
    if agent not in retryable_agents(run):
        raise HTTPException(status_code=409, detail="该角色已完成且已有所需输出，或角色不存在。")
    return _queue_run(run, only_agent=agent)


@app.get("/api/analyses")
async def list_analyses(limit: int = 20) -> list[dict[str, Any]]:
    return [_public_snapshot(_report_coverage(run)) for run in store.list_runs(limit=min(max(limit, 1), 50))]


@app.get("/api/analyses/{run_id}")
async def get_analysis(run_id: str) -> dict[str, Any]:
    run = _get_run(run_id)
    return {**run.model_dump(mode="json", exclude={"market_data"}), **_public_snapshot(run)}


@app.get("/api/analyses/{run_id}/report")
async def get_report(run_id: str) -> dict[str, Any]:
    run = _get_run(run_id)
    if not run.report:
        raise HTTPException(status_code=409, detail="报告尚未生成")
    return run.report.model_dump(mode="json")


@app.get("/api/analyses/{run_id}/events")
async def stream_events(run_id: str, request: Request) -> StreamingResponse:
    _get_run(run_id)
    return StreamingResponse(
        _event_stream(run_id, request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/analyses/{run_id}/export")
async def export_report(run_id: str) -> Response:
    run = _get_run(run_id)
    if not run.report:
        raise HTTPException(status_code=409, detail="报告尚未生成")
    html = render_report_html(run.report)
    return Response(
        content=html,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="stocklens-{run_id}.html"'
        },
    )
