"""分析任务编排：创建 runId → 逐 Agent 执行 → 生成统一报告。"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx

from tradingagents_adapter import (
    AGENT_LABELS,
    AGENT_ORDER,
    AdapterUnavailable,
    AgentContext,
    ArtiAnalysisAdapter,
    MockAnalysisAdapter,
)

from ..argi.client import fetch_market_data, get_arti_client
from .config import settings
from ..report.builder import build_report
from .events import hub
from .models import (
    AgentMessage,
    AgentStatus,
    AnalyzeRequest,
    AnalysisRun,
    RunStatus,
)
from .storage import JsonStore

AGENT_TIMEOUT_SECONDS = 90


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create_run(request: AnalyzeRequest, store: JsonStore) -> AnalysisRun:
    timestamp = _utcnow()
    run = AnalysisRun(
        run_id=f"run-{uuid.uuid4().hex[:12]}",
        symbol=request.symbol.strip().upper(),
        market=request.market,
        as_of=request.as_of.strip() or datetime.now().date().isoformat(),
        depth=request.depth,
        status=RunStatus.PENDING,
        progress=0,
        created_at=timestamp,
        updated_at=timestamp,
        data_mode="arti" if settings.is_live else "mock",
    )
    store.save_run(run)
    return run


async def run_analysis(
    run_id: str, store: JsonStore, delay: float | None = None
) -> AnalysisRun | None:
    run = store.get_run(run_id)
    if not run:
        return None

    step_delay = 0.35 if delay is None else max(0.0, delay)
    if delay is None:
        step_delay = {"quick": 0.6, "standard": 1.4, "deep": 2.2}.get(run.depth, 1.4)
    run.status = RunStatus.RUNNING
    run.updated_at = _utcnow()
    store.save_run(run)
    await hub.publish(run_id, "run_started", _snapshot(run))

    context_data: dict[str, Any] = {}
    data_mode = "arti" if settings.is_live else "mock"
    outputs: list[AgentMessage] = []
    total = len(AGENT_ORDER)
    client: httpx.AsyncClient | None = None

    try:
        adapter = MockAnalysisAdapter()
        if settings.is_live:
            if not settings.arti_api_key:
                raise AdapterUnavailable("请先在后端配置 ARTI_API_KEY，然后重启服务。")
            if settings.arti_configured:
                market_data, market_mode = await fetch_market_data(
                    get_arti_client(), run.symbol, run.as_of
                )
                if market_mode == "live":
                    context_data, data_mode = market_data, market_mode
            client = httpx.AsyncClient(timeout=AGENT_TIMEOUT_SECONDS)
            adapter = ArtiAnalysisAdapter(settings.arti_api_key, client)

        run.data_mode = data_mode
        for index, agent in enumerate(AGENT_ORDER, start=1):
            run.current_agent = agent
            run.progress = int((index - 1) / total * 90)
            run.updated_at = _utcnow()
            store.save_run(run)
            await hub.publish(
                run_id,
                "agent_started",
                {"agent": agent, "label": AGENT_LABELS.get(agent, agent), "progress": run.progress},
            )
            if step_delay:
                await asyncio.sleep(step_delay)

            context = AgentContext(
                run_id=run.run_id,
                symbol=run.symbol,
                market=run.market,
                as_of=run.as_of,
                depth=run.depth,
                market_data=context_data,
                prior_outputs=outputs,
            )
            started_at = _utcnow()
            try:
                output = await asyncio.wait_for(
                    adapter.analyze(agent, context), timeout=AGENT_TIMEOUT_SECONDS
                )
            except Exception as exc:
                output = AgentMessage(
                    agent=agent,
                    label=AGENT_LABELS.get(agent, agent),
                    status=AgentStatus.FAILED,
                    summary="该 Agent 执行失败，已在报告中保留失败记录。",
                    error=(
                        str(exc) if isinstance(exc, AdapterUnavailable)
                        else "Agent 未能在规定时间内完成分析。"
                        if isinstance(exc, TimeoutError)
                        else "Agent 执行时发生内部错误。"
                    ),
                    started_at=started_at,
                    finished_at=_utcnow(),
                )

            output.started_at = output.started_at or started_at
            output.finished_at = output.finished_at or _utcnow()
            outputs.append(output)

            run.agent_outputs = list(outputs)
            run.progress = int(index / total * 90)
            run.updated_at = _utcnow()
            store.save_run(run)
            await hub.publish(
                run_id,
                "agent_completed",
                {**output.model_dump(mode="json"), "progress": run.progress},
            )
        if settings.is_live and outputs[-1].status == AgentStatus.FAILED:
            raise AdapterUnavailable(f"最终整合失败。{outputs[-1].error}")

        report = build_report(run, outputs, data_mode, context_data, run.as_of)
        store.save_report(report)

        run.status = RunStatus.COMPLETED
        run.progress = 100
        run.current_agent = ""
        run.report = report
        run.updated_at = _utcnow()
        store.save_run(run)

        await hub.publish(
            run_id,
            "report_ready",
            {"run_id": run_id, "report": report.model_dump(mode="json")},
        )
        await hub.publish(run_id, "done", {"run_id": run_id, "status": "completed"})
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        run.status = RunStatus.FAILED
        run.error = str(exc) if isinstance(exc, AdapterUnavailable) else "生成报告时发生内部错误。"
        run.updated_at = _utcnow()
        store.save_run(run)
        await hub.publish(
            run_id, "failed", {"run_id": run_id, "status": "failed", "error": run.error}
        )
    finally:
        if client is not None:
            await client.aclose()

    return run


def _snapshot(run: AnalysisRun) -> dict[str, Any]:
    return {
        "run_id": run.run_id,
        "symbol": run.symbol,
        "market": run.market,
        "as_of": run.as_of,
        "depth": run.depth,
        "status": run.status.value,
        "progress": run.progress,
        "current_agent": run.current_agent,
        "data_mode": run.data_mode,
        "error": run.error,
        "agent_outputs": [item.model_dump(mode="json") for item in run.agent_outputs],
    }

