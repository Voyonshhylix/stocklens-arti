from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field

from backend.app.models import AgentMessage, AgentStatus

PRIMARY_AGENTS = ("fundamental", "news", "technical")

AGENT_ORDER = [
    *PRIMARY_AGENTS,
    "bull_researcher",
    "bear_researcher",
    "risk_management",
    "final_synthesis",
]

AGENT_LABELS = {
    "fundamental": "基本面分析",
    "news": "新闻与事件",
    "technical": "技术面分析",
    "bull_researcher": "看多研究员",
    "bear_researcher": "看空研究员",
    "risk_management": "风险管理",
    "final_synthesis": "最终整合",
}


def sourced_primary_agents(outputs: list[AgentMessage]) -> set[str]:
    return {
        output.agent for output in outputs
        if output.agent in PRIMARY_AGENTS
        and output.status == AgentStatus.COMPLETED
        and any(item.url.startswith(("https://", "http://")) for item in output.evidence)
    }


def sufficient_primary_evidence(outputs: list[AgentMessage]) -> bool:
    agents = sourced_primary_agents(outputs)
    links = {
        item.url for output in outputs
        if output.agent in agents and output.status == AgentStatus.COMPLETED
        for item in output.evidence if item.url.startswith(("https://", "http://"))
    }
    return len(agents) >= 2 and len(links) >= 2


class AgentContext(BaseModel):
    run_id: str
    symbol: str
    market: str
    as_of: str
    depth: str
    is_retry: bool = False
    market_data: dict[str, Any] = Field(default_factory=dict)
    prior_outputs: list[AgentMessage] = Field(default_factory=list)


class BaseAnalysisAdapter(ABC):
    """所有分析引擎必须实现的统一接口。"""

    name = "base"

    @abstractmethod
    async def analyze(self, agent: str, context: AgentContext) -> AgentMessage:
        """返回单个 Agent 的结构化输出。"""
        raise NotImplementedError
