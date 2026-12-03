"""把各 Agent 的结构化输出收敛为统一报告。不做长文本拼接。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, TypeVar

from pydantic import BaseModel

from tradingagents_adapter.base import AGENT_LABELS, AGENT_ORDER, sourced_primary_agents

from ..app.models import (
    AnalysisRun,
    AgentMessage,
    AgentStatus,
    ClaimBlock,
    Confidence,
    DataSource,
    DissentTopic,
    Evidence,
    Invalidation,
    Report,
    ReportCoverage,
    RiskItem,
)

T = TypeVar("T", bound=BaseModel)


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _models(model: type[T], items: Any) -> list[T]:
    result: list[T] = []
    if not isinstance(items, list):
        return result
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            result.append(model.model_validate(item))
        except Exception:
            continue
    return result


def build_report(
    run: AnalysisRun,
    agent_outputs: list[AgentMessage],
    data_mode: str,
    market_data: dict[str, Any],
    as_of: str,
) -> Report:
    completed = {
        output.agent: output for output in agent_outputs if output.status == AgentStatus.COMPLETED
    }
    evidence_map: dict[str, Evidence] = {}
    for output in completed.values():
        for item in output.evidence:
            evidence_map.setdefault(item.id, item if item.source_agent else item.model_copy(
                update={"source_agent": output.agent}
            ))
    evidence = list(evidence_map.values())
    linked = {item.id: item for item in evidence if item.url.startswith(("https://", "http://"))}
    missing = [AGENT_LABELS[key] for key in AGENT_ORDER if key not in completed]

    final = completed.get("final_synthesis")
    live = data_mode in {"arti", "live"}
    primary = sourced_primary_agents(agent_outputs)
    cited_sources = {linked[ref].source_agent for ref in final.evidence_refs if ref in linked} if final else set()
    cited_urls = {linked[ref].url for ref in final.evidence_refs if ref in linked} if final else set()
    synthesized = bool(not missing and final and final.structured and (
        not live or (len(cited_sources & primary) >= 2 and len(cited_urls) >= 2)
    ))
    structured = dict(final.structured) if synthesized else {}
    coverage = ReportCoverage(
        synthesized=synthesized, completed_agents=len(completed), total_agents=len(AGENT_ORDER),
        missing_agents=missing, linked_evidence=len(linked), sourced_primary_agents=len(primary),
    )

    summary = structured.get("summary") or {
        "stance": "证据不足，暂不作方向性判断",
        "one_liner": "以下保留已取得的证据和执行记录。完成缺失的分析并补充来源后，才能形成综合判断。",
        "three_questions": {
            "business": "尚无法确认主要利润来源。",
            "valuation": "尚无法判断估值水平。",
            "downside": "尚无法界定最坏情形。",
            "invalidation": "待补充可验证的推翻条件。",
        },
        "key_takeaways": ["尚缺少 " + "、".join(missing)] if missing else [],
    }

    business_model = structured.get("business_model") or {
        "model": "待补充",
        "revenue_drivers": [],
        "moat": "待补充",
        "customers": "待补充",
        "margin_note": "待补充",
        "evidence_ids": [],
    }

    valuation = structured.get("valuation") or {
        "verdict": "待补充",
        "method": "待补充",
        "metrics": [],
        "evidence_ids": [],
    }

    confidence_data = structured.get("confidence") if not live and synthesized else None
    if confidence_data is None:
        confidence_data = {
            "level": "中" if synthesized else "证据不足",
            "score": 0.6 if synthesized else 0,
            "reasons": [
                {
                    "factor": "执行完整度", "direction": "已满足" if synthesized else "待补充",
                    "detail": f"{len(completed)}/{len(AGENT_ORDER)} 个角色完成。",
                },
                {
                    "factor": "来源覆盖", "direction": "已引用" if synthesized else "待补充",
                    "detail": f"{len(primary)} 个基础角色提供原文链接，链接由模型提供，内容待核验。",
                },
            ],
            "what_would_change": [] if synthesized else ["补齐基础角色及带原文链接的证据。"],
        }

    data_sources = _models(DataSource, structured.get("data_sources", []))
    if data_mode in {"arti", "live"}:
        data_sources.append(
            DataSource(
                name="ARTi · arti-chat",
                kind="model",
                as_of=as_of,
                note="证据条目由 ARTi 提供，原文与引述内容尚未经独立核验。",
            )
        )
    if data_mode in {"live", "mock_fallback"} and market_data:
        note = (
            "真实 API 返回"
            if data_mode == "live"
            else "真实 API 不可用，已回退示例数据（未接通真实 API）"
        )
        data_sources.append(
            DataSource(
                name="ARTi Enterprise API",
                kind=data_mode,
                as_of=as_of,
                note=note,
            )
        )

    cutoff = as_of if data_mode == "live" else f"{as_of}（示例数据，非实时行情）"
    if data_mode == "arti":
        cutoff = f"{as_of}（研究基准日，未接入独立行情数据）"

    return Report(
        run_id=run.run_id,
        symbol=run.symbol,
        company_name=str(structured.get("company_name") or run.symbol),
        market=run.market,
        as_of=as_of,
        generated_at=_utcnow(),
        data_mode=data_mode,
        data_cutoff=cutoff,
        summary=summary,
        business_model=business_model,
        valuation=valuation,
        risks=_models(RiskItem, structured.get("risks", [])),
        bull_case=_models(ClaimBlock, structured.get("bull_case", [])),
        bear_case=_models(ClaimBlock, structured.get("bear_case", [])),
        evidence=evidence,
        invalidation_conditions=_models(
            Invalidation, structured.get("invalidation_conditions", [])
        ),
        confidence=Confidence.model_validate(confidence_data),
        dissent=_models(DissentTopic, structured.get("dissent", [])),
        data_sources=data_sources,
        agent_outputs=agent_outputs,
        coverage=coverage,
    )
