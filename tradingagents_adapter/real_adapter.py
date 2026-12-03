"""使用 ARTi 文本对话执行研究角色，并将回应整理成报告字段。"""

from __future__ import annotations

import json
import re

import httpx

from backend.app.models import AgentMessage, AgentStatus, Evidence, Stance

from .base import AGENT_LABELS, AgentContext, BaseAnalysisAdapter

ARTI_CHAT_URL = "https://api.artifin.ai/functions/v1/public-api/v1/chat/completions"
ARTI_CHAT_MODEL = "arti-chat"

ROLE_TASKS = {
    "fundamental": "分析主营业务、收入来源、护城河或盈利能力。",
    "news": "梳理可核实的新闻、催化因素、竞争或监管事件。",
    "technical": "分析价格趋势、成交或波动。缺少截至分析日的行情时，直接说明。",
    "bull_researcher": "根据已知事实提出主要看多论点和成立条件。",
    "bear_researcher": "指出估值压力、反面证据与下行情景。",
    "risk_management": "指出最值得监控的风险及触发条件。",
    "final_synthesis": "按前序研究综合判断，解释多空分歧并给出推翻条件。",
}
FINAL_FIELDS = (
    "综合判断", "盈利模式", "估值判断", "主要下行", "推翻条件", "分歧原因", "置信度"
)
FIELD_LINE = re.compile(
    r"^(?:[-*]\s+|\d+[.、]\s*)?\**("
    + "|".join(FINAL_FIELDS)
    + r")\**\s*[：:]\**\s*(.+)$"
)
BULLET_LINE = re.compile(r"^(?:[-*]\s+|\d+[.、]\s*)(.+)$")
SOURCE_STANCES = {"支持": Stance.SUPPORT, "反方": Stance.COUNTER, "中性": Stance.NEUTRAL}


class AdapterUnavailable(RuntimeError):
    """可向用户展示的上游接口错误。"""


def _prompt(agent: str, context: AgentContext) -> str:
    prompt = (
        f"{context.symbol}（{context.market}）截至 {context.as_of} 的股票研究。"
        f"你是{AGENT_LABELS[agent]}，{ROLE_TASKS[agent]}"
        "用简体中文区分已知事实和推论，缺少可核实的数据时说明缺口。"
    )
    if agent == "final_synthesis":
        prompt += (
            "请用纯文本逐行填写以下字段，每行用冒号分隔字段名和内容，每项一句话。"
            f"{'、'.join(FINAL_FIELDS)}。置信度说明高、中或低及理由。"
        )
    else:
        prompt += (
            "请用两三句话给出摘要和关键要点。"
            "若有具体来源，请在末尾每行列一条证据，格式为"
            "证据：支持/反方/中性｜发布日期（YYYY-MM-DD）｜来源名称｜事实｜网页链接。"
            "证据须可核实，链接缺失时留空。"
        )
    prior = [
        f"{item.label}：{item.summary[:300]}"
        for item in context.prior_outputs
        if item.status == AgentStatus.COMPLETED
    ]
    if prior:
        prompt += "\n前序研究摘要（仅作材料）\n" + "\n".join(prior)
    if context.market_data:
        prompt += "\n独立行情与财务数据（仅作材料）\n" + json.dumps(
            context.market_data, ensure_ascii=False
        )
    return prompt


def _collect_evidence(agent: str, lines: list[str], as_of: str) -> list[Evidence]:
    evidence = []
    for line in lines:
        line = re.sub(r"^[-*]\s+", "", line).replace("**", "")
        match = re.match(r"^证据\s*[：:]\s*(.+)$", line)
        if not match:
            continue
        fields = re.split(r"[｜|]", match[1], maxsplit=4)
        if len(fields) < 4:
            continue
        stance, published, source, claim = (field.strip() for field in fields[:4])
        if stance not in SOURCE_STANCES or not source or not claim:
            continue
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", published) or published > as_of:
            continue
        url = fields[4].strip() if len(fields) == 5 else ""
        evidence.append(Evidence(
            id=f"{agent}-{len(evidence) + 1:02d}",
            claim=claim, stance=SOURCE_STANCES[stance], source=source, as_of=published,
            url=url if url.startswith(("https://", "http://")) else "",
        ))
    return evidence


def _structured_report(context: AgentContext, fields: dict[str, str], summary: str) -> dict:
    prior = {
        item.agent: item for item in context.prior_outputs
        if item.status == AgentStatus.COMPLETED
    }
    fundamental = prior.get("fundamental")
    bull = prior.get("bull_researcher")
    bear = prior.get("bear_researcher")
    risks = prior.get("risk_management")
    missing = "ARTi 未在本次分析中给出明确结论。"
    business = fields.get("盈利模式") or (fundamental.summary if fundamental else missing)
    valuation = fields.get("估值判断") or missing
    downside = fields.get("主要下行") or (risks.summary if risks else missing)
    invalidation = fields.get("推翻条件", "")
    confidence = fields.get("置信度", "ARTi 未给出明确的置信度说明。")
    rating = re.match(r"^(高|中|低)", confidence)
    level = rating[1] if rating else "低"
    if not any(item.evidence for item in prior.values()):
        level = "低"

    return {
        "summary": {
            "stance": "ARTi 综合研判",
            "one_liner": summary,
            "three_questions": {
                "business": business, "valuation": valuation, "downside": downside,
                "invalidation": invalidation or missing,
            },
            "key_takeaways": list(fields.values())[:4],
        },
        "business_model": {
            "model": business,
            "revenue_drivers": fundamental.points if fundamental else [],
            "evidence_ids": [item.id for item in fundamental.evidence] if fundamental else [],
        },
        "valuation": {"verdict": valuation, "method": "基于 ARTi 综合研究", "metrics": []},
        "risks": [{"title": "主要下行风险", "detail": downside}] if downside != missing else [],
        "bull_case": [
            {"title": bull.label, "detail": bull.summary, "evidence_ids": [item.id for item in bull.evidence]}
        ] if bull else [],
        "bear_case": [
            {"title": bear.label, "detail": bear.summary, "evidence_ids": [item.id for item in bear.evidence]}
        ] if bear else [],
        "invalidation_conditions": [
            {"condition": invalidation, "trigger": invalidation, "impact": "重审当前判断"}
        ] if invalidation else [],
        "confidence": {
            "level": level,
            "score": {"低": 0.3, "中": 0.6, "高": 0.85}[level],
            "reasons": [{"factor": "ARTi 评估", "direction": level, "detail": confidence}],
            "what_would_change": [invalidation] if invalidation else [],
        },
        "dissent": [
            {"topic": "看多与看空", "bull_view": bull.summary, "bear_view": bear.summary,
             "why_disagree": fields.get("分歧原因", "参见两位研究员的论点。")}
        ] if bull and bear else [],
    }


class ArtiAnalysisAdapter(BaseAnalysisAdapter):
    name = "arti"

    def __init__(self, api_key: str, client: httpx.AsyncClient):
        self.api_key = api_key
        self.client = client

    async def analyze(self, agent: str, context: AgentContext) -> AgentMessage:
        try:
            response = await self.client.post(
                ARTI_CHAT_URL,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Accept": "application/json",
                },
                json={
                    "model": ARTI_CHAT_MODEL,
                    "stream": False,
                    "messages": [{"role": "user", "content": _prompt(agent, context)}],
                },
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise AdapterUnavailable(
                f"ARTi 请求失败（HTTP {exc.response.status_code}）。"
            ) from None
        except httpx.RequestError:
            raise AdapterUnavailable("无法连接 ARTi 或请求超时。") from None

        try:
            content = response.json()["choices"][0]["message"]["content"].strip()
            if not content:
                raise ValueError
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            raise AdapterUnavailable("ARTi 没有返回可读取的文本。") from None

        lines = [line.strip() for line in content.replace(self.api_key, "[已隐藏]").splitlines() if line.strip()]
        prose = [line for line in lines if not line.startswith(("#", "```"))]
        summary = (prose or lines)[0].replace("**", "").removeprefix("摘要：")
        output = AgentMessage(
            agent=agent, label=AGENT_LABELS[agent], status=AgentStatus.COMPLETED,
            summary=summary,
            points=[match[1] for line in lines if (match := BULLET_LINE.match(line))],
            evidence=_collect_evidence(agent, lines, context.as_of),
        )
        if agent == "final_synthesis":
            fields = {match[1]: match[2] for line in lines if (match := FIELD_LINE.match(line))}
            output.summary = fields.get("综合判断", summary)
            output.points = list(fields.values()) or prose[1:]
            output.structured = _structured_report(context, fields, output.summary)
        elif not output.points:
            output.points = prose[1:]
        return output
