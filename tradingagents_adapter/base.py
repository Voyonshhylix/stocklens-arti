from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field

from backend.app.models import AgentMessage

AGENT_ORDER = [
    "fundamental",
    "news",
    "technical",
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


class AgentContext(BaseModel):
    run_id: str
    symbol: str
    market: str
    as_of: str
    depth: str
    market_data: dict[str, Any] = Field(default_factory=dict)
    prior_outputs: list[AgentMessage] = Field(default_factory=list)


class BaseAnalysisAdapter(ABC):
    """所有分析引擎必须实现的统一接口。"""

    name = "base"

    @abstractmethod
    async def analyze(self, agent: str, context: AgentContext) -> AgentMessage:
        """返回单个 Agent 的结构化输出。"""
        raise NotImplementedError
