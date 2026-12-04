"""分析任务编排、执行检查点和失败恢复。"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx

from tradingagents_adapter import (
    AGENT_LABELS,
    AGENT_ORDER,
    AdapterUnavailable,
    AgentContext,
    BaseAnalysisAdapter,
    ArtiAnalysisAdapter,
    MockAnalysisAdapter,
)
from tradingagents_adapter.base import PRIMARY_AGENTS, sourced_primary_agents, sufficient_primary_evidence

from ..argi.client import fetch_market_data, get_arti_client
from ..report.builder import build_report
from .config import settings
from .events import hub
from .models import AgentMessage, AgentStatus, AnalysisRun, AnalyzeRequest, RunStatus
from .storage import JsonStore

logger = logging.getLogger(__name__)
AGENT_TIMEOUT_SECONDS = 90
FINAL_AGENT = "final_synthesis"
ACTIVE_FAILURES = {"auth", "quota", "rate_limit", "configuration", "budget"}
SETTLED = {AgentStatus.COMPLETED, AgentStatus.FAILED, AgentStatus.SKIPPED}

DEPENDENCIES = {
    "bull_researcher": PRIMARY_AGENTS,
    "bear_researcher": PRIMARY_AGENTS,
    "risk_management": (*PRIMARY_AGENTS, "bull_researcher", "bear_researcher"),
    FINAL_AGENT: tuple(AGENT_ORDER[:-1]),
}


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def live_run(run: AnalysisRun) -> bool:
    return run.data_mode in {"arti", "live"}


def create_run(request: AnalyzeRequest, store: JsonStore) -> AnalysisRun:
    timestamp = _utcnow()
    run = AnalysisRun(
        run_id=f"run-{uuid.uuid4().hex[:12]}",
        symbol=request.symbol.strip().upper(),
        market=request.market,
        as_of=request.as_of.strip() or datetime.now().date().isoformat(),
        depth=request.depth,
        status=RunStatus.PENDING,
        created_at=timestamp,
        updated_at=timestamp,
        data_mode="arti" if settings.is_live else "mock",
    )
    store.save_run(run)
    return run


def retryable_agents(run: AnalysisRun) -> list[str]:
    outputs = {item.agent: item for item in run.agent_outputs}
    sourced = sourced_primary_agents(run.agent_outputs)
    return [
        agent for agent in AGENT_ORDER
        if agent not in outputs or outputs[agent].status != AgentStatus.COMPLETED
        or (live_run(run) and agent in PRIMARY_AGENTS and agent not in sourced)
        or (live_run(run) and agent == FINAL_AGENT and not outputs[agent].evidence_refs)
    ]


def _gate(agent: str, prior: list[AgentMessage]) -> str:
    if agent in PRIMARY_AGENTS:
        return ""
    if agent == FINAL_AGENT:
        missing = [
            AGENT_LABELS[key] for key in DEPENDENCIES[agent]
            if not any(item.agent == key and item.status == AgentStatus.COMPLETED for item in prior)
        ]
        if missing:
            return "仍缺少已完成的上游分析：" + "、".join(missing) + "。"
    if not sufficient_primary_evidence(prior):
        return "至少需要两个基础角色提供来自不同原文链接的证据。"
    return ""


def _save_checkpoint(
    run: AnalysisRun, outputs: dict[str, AgentMessage], store: JsonStore
) -> None:
    run.agent_outputs = [outputs[agent] for agent in AGENT_ORDER if agent in outputs]
    run.progress = 100 * sum(item.status in SETTLED for item in run.agent_outputs) // len(AGENT_ORDER)
    run.updated_at = _utcnow()
    store.save_run(run)


def _skipped(agent: str, message: str, code: str, attempts: int) -> AgentMessage:
    return AgentMessage(
        agent=agent, label=AGENT_LABELS[agent], status=AgentStatus.SKIPPED,
        error=message, error_code=code, attempts=attempts, finished_at=_utcnow(),
    )


async def _request_agent(
    adapter: BaseAnalysisAdapter, agent: str, context: AgentContext,
) -> AgentMessage:
    try:
        return await asyncio.wait_for(adapter.analyze(agent, context), timeout=AGENT_TIMEOUT_SECONDS)
    except TimeoutError:
        raise AdapterUnavailable("Agent 执行超时。", "timeout") from None
    except AdapterUnavailable:
        raise
    except Exception as exc:
        logger.warning("Agent %s failed locally (%s)", agent, type(exc).__name__)
        raise AdapterUnavailable("Agent 执行时发生内部错误。", "internal") from None


async def _execute(
    run: AnalysisRun, store: JsonStore, adapter: BaseAnalysisAdapter, *,
    delay: float, only_agent: str | None, auto_retries: int,
) -> None:
    outputs = {item.agent: item for item in run.agent_outputs}
    blocked = ""
    for agent in (only_agent,) if only_agent else AGENT_ORDER:
        previous = outputs.get(agent)
        unchecked_final = (
            live_run(run) and agent == FINAL_AGENT and previous and not previous.evidence_refs
        )
        if only_agent is None and previous and previous.status == AgentStatus.COMPLETED and not unchecked_final:
            continue

        dependencies = DEPENDENCIES.get(agent, ())
        prior = [outputs[key] for key in dependencies if key in outputs]
        reason = (blocked or _gate(agent, prior)) if live_run(run) else ""
        attempts = previous.attempts if previous else 0
        if reason:
            outputs[agent] = _skipped(agent, reason, "blocked" if blocked else "dependency", attempts)
            _save_checkpoint(run, outputs, store)
            await hub.publish(run.run_id, "snapshot", _snapshot(run))
            continue

        run.current_agent = agent
        started_at = _utcnow()
        running = AgentMessage(
            agent=agent, label=AGENT_LABELS[agent], status=AgentStatus.RUNNING,
            started_at=started_at, attempts=attempts,
        )
        outputs[agent] = running
        _save_checkpoint(run, outputs, store)
        await hub.publish(run.run_id, "snapshot", _snapshot(run))
        if delay:
            await asyncio.sleep(delay)
        context = AgentContext(
            run_id=run.run_id, symbol=run.symbol, market=run.market, as_of=run.as_of,
            depth=run.depth, market_data=run.market_data, prior_outputs=[
                item for item in prior if item.status == AgentStatus.COMPLETED
            ],
        )
        while True:
            context.is_retry = running.attempts > 0
            running.attempts += 1
            _save_checkpoint(run, outputs, store)
            try:
                output = await _request_agent(adapter, agent, context)
                break
            except AdapterUnavailable as exc:
                if exc.transient and auto_retries > 0:
                    auto_retries -= 1
                    await asyncio.sleep(1)
                    continue
                if exc.code in ACTIVE_FAILURES:
                    blocked = str(exc)
                output = AgentMessage(
                    agent=agent, label=AGENT_LABELS[agent], status=AgentStatus.FAILED,
                    error=str(exc), error_code=exc.code,
                )
                break
        output.attempts = running.attempts
        output.started_at = started_at
        output.finished_at = _utcnow()
        if output.status == AgentStatus.FAILED and previous and previous.status == AgentStatus.COMPLETED:
            outputs[agent] = previous.model_copy(update={
                "attempts": output.attempts,
                "error": "补充证据时失败。" + output.error,
                "error_code": output.error_code,
            })
        else:
            outputs[agent] = output
        if output.status == AgentStatus.COMPLETED and (previous is not None or only_agent):
            for dependent, inputs in DEPENDENCIES.items():
                old = outputs.get(dependent)
                if agent in inputs and old and old.status == AgentStatus.COMPLETED:
                    outputs[dependent] = _skipped(
                        dependent, "上游结果已更新，可继续分析以刷新此角色。", "stale_inputs", old.attempts
                    )
        run.current_agent = ""
        _save_checkpoint(run, outputs, store)
        await hub.publish(run.run_id, "snapshot", _snapshot(run))


async def run_analysis(
    run_id: str, store: JsonStore, delay: float | None = None, *,
    only_agent: str | None = None,
) -> AnalysisRun | None:
    run = store.get_run(run_id)
    if not run:
        return None

    step_delay = max(0.0, delay) if delay is not None else (
        0 if live_run(run) else {"quick": 0.6, "standard": 1.4, "deep": 2.2}.get(run.depth, 1.4)
    )
    initial_run = run.status == RunStatus.PENDING and not run.agent_outputs
    run.status = RunStatus.RUNNING
    run.error = ""
    run.report = None
    run.current_agent = ""
    run.updated_at = _utcnow()
    store.save_run(run)
    await hub.publish(run_id, "snapshot", _snapshot(run))

    try:
        if live_run(run):
            if not settings.arti_api_key or not settings.is_live:
                raise AdapterUnavailable("请启用 ARTi 并配置 ARTI_API_KEY 后再继续。")
            if initial_run and settings.arti_configured:
                market_data, market_mode = await fetch_market_data(get_arti_client(run.run_id), run.symbol, run.as_of)
                if market_mode == "live":
                    run.market_data, run.data_mode = market_data, market_mode
            timeout = httpx.Timeout(AGENT_TIMEOUT_SECONDS, connect=10)
            async with httpx.AsyncClient(timeout=timeout) as client:
                await _execute(
                    run, store, ArtiAnalysisAdapter(settings.arti_api_key, client),
                    delay=step_delay, only_agent=only_agent, auto_retries=settings.arti_auto_retries,
                )
        else:
            await _execute(
                run, store, MockAnalysisAdapter(), delay=step_delay, only_agent=only_agent, auto_retries=0,
            )

        if any(item.status == AgentStatus.COMPLETED for item in run.agent_outputs):
            report = build_report(run, run.agent_outputs, run.data_mode, run.market_data, run.as_of)
            store.save_report(report)
            run.report = report
            run.status = RunStatus.COMPLETED if report.coverage.synthesized else RunStatus.PARTIAL
        else:
            run.status = RunStatus.FAILED
            run.error = "本次研究未获得可用的 Agent 输出，可以重试失败角色。"
    except AdapterUnavailable as exc:
        run.status = RunStatus.FAILED
        run.error = str(exc)
    except Exception as exc:
        logger.warning("Analysis %s failed locally (%s)", run_id, type(exc).__name__)
        run.status = RunStatus.FAILED
        run.error = "保存或生成报告时发生内部错误，可从已保存的进度继续。"

    run.current_agent = ""
    run.updated_at = _utcnow()
    store.save_run(run)
    await hub.publish(run_id, "snapshot", _snapshot(run))
    await hub.publish(run_id, "done", {"run_id": run_id, "status": run.status.value})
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
        "has_report": run.report is not None,
        "retryable_agents": retryable_agents(run),
    }
