"""Deterministic desk selection for explicit roles and common research questions."""
from __future__ import annotations

SIGNALS = {
    "fundamental": ("盈利", "毛利", "收入构成", "现金流", "财务", "profitability", "margin", "cash flow"),
    "news": ("近期新闻", "最新新闻", "最近发生", "新闻", "事件", "公告", "headlines", "news"),
    "technical": ("走势", "技术面", "波动", "回撤", "trend", "volatility"),
    "bear": ("看空", "反驳", "挑战", "反证", "bear case"),
    "bull": ("看多", "上行机会", "bull case"),
    "risk": ("重新评估风险", "重新分析风险", "风控", "风险", "推翻条件", "risk"),
}
FULL = ("专家团", "全面", "多空", "各位专家", "全员", "投资逻辑", "长线逻辑", "长期增长", "full research")


def select_desks(question: str) -> list[str]:
    query = question.casefold()
    if any(term in query for term in FULL):
        return []
    return [desk for desk, terms in SIGNALS.items() if any(term in query for term in terms)]
