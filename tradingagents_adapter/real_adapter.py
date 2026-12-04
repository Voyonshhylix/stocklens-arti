"""使用 ARTi 文本对话执行研究角色，并将回应整理成报告字段。"""

from __future__ import annotations

import json
import re
from datetime import date
from urllib.parse import urlsplit

import httpx

from backend.app.budget import BudgetExhausted
from backend.argi.transport import LiveDisabled, request_json

from backend.app.models import AgentMessage, AgentStatus, Evidence, Stance

from .base import AGENT_LABELS, PRIMARY_AGENTS, AgentContext, BaseAnalysisAdapter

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
    "综合判断", "盈利模式", "估值判断", "主要下行", "推翻条件", "分歧原因", "支持证据"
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

    def __init__(self, message: str, code: str = "configuration", *, transient: bool = False):
        super().__init__(message)
        self.code = code
        self.transient = transient


def _http_error(status: int) -> AdapterUnavailable:
    if status in {502, 503, 504}:
        return AdapterUnavailable(
            f"ARTi 上游服务暂时不可用（HTTP {status}）。", "upstream", transient=True
        )
    if status in {401, 403}:
        return AdapterUnavailable(f"ARTi 拒绝了凭证（HTTP {status}）。", "auth")
    if status == 402:
        return AdapterUnavailable("ARTi 账户额度不足（HTTP 402）。", "quota")
    if status == 429:
        return AdapterUnavailable("ARTi 请求受限（HTTP 429），请稍后继续。", "rate_limit")
    return AdapterUnavailable(f"ARTi 拒绝了请求（HTTP {status}）。", "http")


def _plain_text(value: str) -> str:
    value = re.sub(r"^#{1,6}\s+", "", value)
    return re.sub(r"(\*\*|__|`)(.+?)\1", r"\2", value).strip()


def _prompt(agent: str, context: AgentContext) -> str:
    prompt = (
        f"{context.symbol}（{context.market}）截至 {context.as_of} 的股票研究。"
        f"你是{AGENT_LABELS[agent]}，{ROLE_TASKS[agent]}"
        "用简体中文。区分引用和推论，缺少依据时写「证据不足」。"
    )
    if agent == "final_synthesis":
        prompt += (
            "逐行写字段名和冒号，每项一句。"
            f"字段为{'、'.join(FINAL_FIELDS)}。支持证据填写至少两个不同基础角色的已有证据 ID。"
        )
    elif agent in PRIMARY_AGENTS:
        prompt += (
            "用两三句概述。最多列三条带网页原文的证据，格式为"
            "证据：支持/反方/中性｜YYYY-MM-DD｜来源｜事实｜网址。"
        )
    else:
        prompt += "用两三句概述，并在对应观点后引用已有证据 ID。"
    prior = [
        f"{item.label}（模型分析）：{item.summary[:180]}"
        for item in context.prior_outputs
        if item.status == AgentStatus.COMPLETED
    ]
    if prior:
        prompt += "\n前序研究摘要（仅作材料）\n" + "\n".join(prior)
    citations = [
        f"{e.id}（{e.source[:65]}，{e.as_of}）：{e.claim[:150]}"
        for item in context.prior_outputs
        for e in item.evidence[:3] if e.url
    ]
    if citations:
        prompt += "\n已有引用（内容由上游模型提供）\n" + "\n".join(citations)
    if context.market_data:
        prompt += "\n独立行情与财务数据（仅作材料）\n" + json.dumps(
            context.market_data, ensure_ascii=False
        )[:1600]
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
        try:
            if date.fromisoformat(published) > date.fromisoformat(as_of):
                continue
            url = fields[4].strip() if len(fields) == 5 else ""
            parsed = urlsplit(url)
        except ValueError:
            continue
        evidence.append(Evidence(
            id=f"{agent}-{len(evidence) + 1:02d}",
            claim=claim, stance=SOURCE_STANCES[stance], source=source, as_of=published,
            url=url if parsed.scheme in {"https", "http"} and parsed.hostname else "",
            source_agent=agent,
        ))
        if len(evidence) == 3:
            break
    return evidence


def _structured_report(
    context: AgentContext, fields: dict[str, str], evidence_refs: list[str]
) -> dict:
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
    return {
        "summary": {
            "stance": "ARTi 综合研判",
            "one_liner": fields["综合判断"],
            "evidence_ids": evidence_refs,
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
            {"title": bull.label, "detail": bull.summary, "evidence_ids": bull.evidence_refs}
        ] if bull else [],
        "bear_case": [
            {"title": bear.label, "detail": bear.summary, "evidence_ids": bear.evidence_refs}
        ] if bear else [],
        "invalidation_conditions": [
            {"condition": invalidation, "trigger": invalidation, "impact": "重审当前判断"}
        ] if invalidation else [],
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
            payload = await request_json(
                self.client, "POST", ARTI_CHAT_URL, session=context.run_id,
                channel=f"classic:{agent}", retry=context.is_retry,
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
        except BudgetExhausted:
            raise AdapterUnavailable("ARTi 请求预算已用尽。", "budget") from None
        except LiveDisabled:
            raise AdapterUnavailable("真实 ARTi 请求未启用。") from None
        except ValueError:
            raise AdapterUnavailable("ARTi 响应格式无效。", "format") from None
        except httpx.HTTPStatusError as exc:
            raise _http_error(exc.response.status_code) from None
        except (httpx.ConnectError, httpx.ConnectTimeout):
            raise AdapterUnavailable("无法连接 ARTi。", "connection", transient=True) from None
        except httpx.TimeoutException:
            raise AdapterUnavailable("等待 ARTi 响应超时。", "timeout") from None
        except httpx.RequestError:
            raise AdapterUnavailable("ARTi 连接中途断开。", "connection") from None

        try:
            content = payload["choices"][0]["message"]["content"].strip()
            if not content:
                raise ValueError
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            raise AdapterUnavailable("ARTi 没有返回可读取的文本。", "format") from None

        lines = [line.strip() for line in content.replace(self.api_key, "[已隐藏]").splitlines() if line.strip()]
        prose = [line for line in lines if not line.startswith(("#", "```"))]
        summary = _plain_text((prose or lines)[0]).removeprefix("摘要：")
        citations = {
            item.id: prior.agent for prior in context.prior_outputs
            for item in prior.evidence if item.url
        }
        evidence_refs = [ref for ref in citations if re.search(
            rf"(?<![\w-]){re.escape(ref)}(?![\w-])", content
        )]
        output = AgentMessage(
            agent=agent, label=AGENT_LABELS[agent], status=AgentStatus.COMPLETED,
            summary=summary,
            points=[_plain_text(match[1]) for line in lines if (match := BULLET_LINE.match(line))],
            evidence=_collect_evidence(agent, lines, context.as_of) if agent in PRIMARY_AGENTS else [],
            evidence_refs=evidence_refs,
        )
        if agent == "final_synthesis":
            fields = {
                match[1]: _plain_text(match[2]) for line in map(_plain_text, lines)
                if (match := FIELD_LINE.match(line))
            }
            if not all(fields.get(name) for name in FINAL_FIELDS):
                raise AdapterUnavailable("ARTi 返回的整合结果缺少必填项。", "format")
            refs = set(re.findall(r"[a-z_]+-\d+", fields["支持证据"]))
            output.evidence_refs = [ref for ref in evidence_refs if ref in refs]
            cited_agents = {citations[ref] for ref in output.evidence_refs}
            cited_links = {
                item.url for prior in context.prior_outputs for item in prior.evidence
                if item.id in output.evidence_refs
            }
            if len(cited_agents & set(PRIMARY_AGENTS)) < 2 or len(cited_links) < 2:
                raise AdapterUnavailable("整合结论缺少可追溯的上游证据引用。", "evidence")
            output.summary = fields["综合判断"]
            output.points = [fields[name] for name in FINAL_FIELDS if name != "支持证据"]
            output.structured = _structured_report(context, fields, output.evidence_refs)
        else:
            if agent not in PRIMARY_AGENTS and not evidence_refs:
                raise AdapterUnavailable("该角色缺少有效的上游证据引用。", "evidence")
            if not output.points:
                output.points = [_plain_text(line) for line in prose[1:] if not line.startswith("证据")]
        return output
