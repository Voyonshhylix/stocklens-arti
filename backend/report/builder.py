"""把各 Agent 的结构化输出收敛为统一报告。不做长文本拼接。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, TypeVar

from pydantic import BaseModel

from ..app.models import (
    AnalysisRun,
    AgentMessage,
    ClaimBlock,
    Confidence,
    DataSource,
    DissentTopic,
    Evidence,
    Invalidation,
    Report,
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
    evidence_map: dict[str, Evidence] = {}
    for output in agent_outputs:
        for item in output.evidence:
            evidence_map.setdefault(item.id, item)
    evidence = list(evidence_map.values())

    final = next((a for a in agent_outputs if a.agent == "final_synthesis"), None)
    structured: dict[str, Any] = dict(final.structured) if final and final.structured else {}

    summary = structured.get("summary") or {
        "stance": "证据不足，暂不作方向性判断",
        "one_liner": "当前证据不足以形成结论，请补充数据源后重新分析。",
        "three_questions": {
            "business": "尚无法确认主要利润来源。",
            "valuation": "尚无法判断估值水平。",
            "downside": "尚无法界定最坏情形。",
            "invalidation": "待补充可验证的推翻条件。",
        },
        "key_takeaways": ["本报告为示例结构，等待补充真实数据。"],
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

    confidence_data = structured.get("confidence") or {
        "level": "低",
        "score": 0.2,
        "reasons": [
            {
                "factor": "数据完整性",
                "direction": "负向",
                "detail": "缺少结构化最终结论，置信度被下调。",
            }
        ],
        "what_would_change": ["补充完整的多 Agent 输出"],
    }

    data_sources = _models(DataSource, structured.get("data_sources", []))
    if data_mode in {"arti", "live"}:
        data_sources.append(
            DataSource(
                name="ARTi · arti-chat",
                kind="model",
                as_of=as_of,
                note="各 Agent 通过 ARTi 生成研究分析，引用来源见证据库。",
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
    )
