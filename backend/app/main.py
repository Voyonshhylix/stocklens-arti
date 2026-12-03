"""StockLens FastAPI 入口。"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse

from ..report.html import render_report_html
from .config import settings, validate_run_id
from .events import hub
from .models import AnalyzeRequest, RunStatus
from .pipeline import _snapshot, create_run, run_analysis
from .storage import JsonStore

store = JsonStore(settings.artifacts_dir)
_background_tasks: set[asyncio.Task] = set()

app = FastAPI(title="StockLens API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _get_run(run_id: str):
    if not validate_run_id(run_id):
        raise HTTPException(status_code=400, detail="非法 runId")
    run = store.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="分析任务不存在")
    return run


def _sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _event_stream(run_id: str, request: Request):
    queue = await hub.subscribe(run_id)
    try:
        yield "retry: 3000\n\n"

        current = store.get_run(run_id)
        if current:
            yield _sse("snapshot", _snapshot(current))
        if current and current.status in {RunStatus.COMPLETED, RunStatus.FAILED}:
            yield _sse("done", {"run_id": run_id, "status": current.status.value})
            return

        while True:
            if await request.is_disconnected():
                break
            try:
                message = await asyncio.wait_for(queue.get(), timeout=15)
            except asyncio.TimeoutError:
                yield ": keepalive\n\n"
                current = store.get_run(run_id)
                if current and current.status in {RunStatus.COMPLETED, RunStatus.FAILED}:
                    yield _sse("snapshot", _snapshot(current))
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
    if settings.is_live and not settings.arti_api_key:
        raise HTTPException(status_code=503, detail="请在后端配置 ARTI_API_KEY 后重启服务。")
    run = create_run(request, store)
    task = asyncio.create_task(run_analysis(run.run_id, store))
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return _snapshot(run)


@app.get("/api/analyses")
async def list_analyses(limit: int = 20) -> list[dict[str, Any]]:
    return [_snapshot(run) for run in store.list_runs(limit=min(max(limit, 1), 50))]


@app.get("/api/analyses/{run_id}")
async def get_analysis(run_id: str) -> dict[str, Any]:
    return _get_run(run_id).model_dump(mode="json")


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
