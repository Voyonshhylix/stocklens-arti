"""TradingAgents 适配层：统一不同分析引擎的输出格式。"""

from .base import AGENT_LABELS, AGENT_ORDER, AgentContext, BaseAnalysisAdapter
from .mock_adapter import MockAnalysisAdapter
from .real_adapter import AdapterUnavailable, ArtiAnalysisAdapter

__all__ = [
    "AGENT_LABELS",
    "AGENT_ORDER",
    "AgentContext",
    "BaseAnalysisAdapter",
    "MockAnalysisAdapter",
    "ArtiAnalysisAdapter",
    "AdapterUnavailable",
]
