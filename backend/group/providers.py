"""All research providers accept the same isolated, structured agent request."""
from __future__ import annotations

import asyncio
import json
import re
from dataclasses import asdict, dataclass
from typing import Protocol

import httpx

from backend.app.budget import BudgetExhausted
from backend.app.config import settings
from backend.argi.transport import LiveDisabled, request_json
from tradingagents_adapter.real_adapter import ARTI_CHAT_MODEL, ARTI_CHAT_URL

from .context import read_role
from .models import Delegation, EvidenceCard, Result, Task


class ProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class AgentRequest:
    symbol: str
    task: Task
    system_prompt: str
    skill: dict
    knowledge: list[dict]
    evidence: list[EvidenceCard]
    private_notes: list[str]
    local_data: dict
    shared_findings: dict[str, str]
    session_id: str = "group"


class Provider(Protocol):
    async def execute(self, request: AgentRequest) -> Result: ...


def sample_card(agent: str, task_id: str) -> EvidenceCard:
    sample = read_role(agent)["sample"]
    return EvidenceCard(
        id=f"{agent}-{task_id}", agent=agent, claim=sample["claim"],
        source=sample["label"], source_url=f"/api/groups/library/{agent}#sample",
        example=True,
    )


class DemoProvider:
    """Pre-authored dialogue and research cards for a deterministic replay."""
    async def execute(self, request: AgentRequest) -> Result:
        sample = read_role(request.task.agent)["sample"]
        return Result(
            summary=sample["claim"],
            points=[item["text"] for item in request.knowledge],
            evidence=[sample_card(request.task.agent, request.task.id)],
            chart=sample.get("chart"), financials=sample.get("financials"), event=sample.get("event"),
        )


class MockProvider:
    """Deterministic research logic with zero outbound traffic."""
    def __init__(self, fail: bool = False, latency: float = 0.22):
        self.fail = fail
        self.latency = latency

    async def execute(self, request: AgentRequest) -> Result:
        await asyncio.sleep(self.latency)
        if self.fail:
            raise ProviderError("模拟 HTTP 502，成功的研究结果已保存。")
        task = request.task
        points = [
            f"{request.skill['checklist'][0]}：{request.knowledge[0]['text']}",
            request.knowledge[-1]["text"],
        ]
        summary = read_role(task.agent)["sample"]["claim"]
        requests = []
        if (task.agent == "bear" and task.depth == 0
                and not any(item.agent == "fundamental" for item in request.evidence)):
            requests.append(Delegation(agent="fundamental", question="请补充证据，说明资本开支如何转化为芯片收入和自由现金流。"))
        if task.agent == "bull" and task.depth == 0:
            requests.append(Delegation(agent="bear", question="请反驳软件生态锁定带来的定价权假设，并说明如何验证。"))
        assumptions = []
        invalidations = []
        if task.agent == "risk":
            if request.evidence:
                summary = f"这轮复核引用 {min(len(request.evidence), 4)} 条群内证据。{summary}"
            assumptions = ["云客户采购转化为现金流", "自研芯片分流有限", "增长足以覆盖估值溢价"]
            invalidations = [request.knowledge[-1]["text"], "若主要客户下修采购指引或可比口径毛利持续转弱，复查原论点。"]
        if task.agent == "director" and request.shared_findings:
            sides = int("bull" in request.shared_findings) + int("bear" in request.shared_findings)
            points.append(f"已汇总 {len(request.shared_findings)} 位专家，覆盖 {sides}/2 个多空视角。")
        return Result(
            summary=summary, points=points, requests=requests,
            evidence=[sample_card(task.agent, task.id)] if request.local_data else [],
            refs=[item.id for item in request.evidence[-4:]],
            chart=request.local_data.get("chart"),
            financials=request.local_data.get("financials"), event=request.local_data.get("event"),
            assumptions=assumptions, invalidations=invalidations,
        )


def public_model_content(text: str) -> str:
    """Only publish the model's structured answer payload."""
    text = re.sub(r"<(think|analysis)\b[^>]*>.*?(?:</\1\s*>|\Z)", "", text, flags=re.I | re.S).strip()
    if text.startswith("```") and text.endswith("```"):
        return text.partition("\n")[2][:-3].strip()
    return text


class LiveArtiProvider:
    """ARTi text completions with application-owned context and result validation."""
    async def execute(self, request: AgentRequest) -> Result:
        if not settings.is_live or not settings.arti_api_key:
            raise ProviderError("真实 ARTi 模式需要服务端配置。")
        data = asdict(request)
        data["task"] = request.task.model_dump(mode="json")
        data["evidence"] = [item.model_dump(mode="json") for item in request.evidence]
        data.pop("local_data")  # Synthetic tool data belongs to Mock only.
        schema = Result.model_json_schema()
        messages = [
            {"role": "system", "content": request.system_prompt + "\n仅输出可公开、符合 JSON Schema 的研究结果。不要输出内部推理。只可引用输入中的已登记证据 ID。未经核验的事实标注待核验。不要发明市场数据或来源。"},
            {"role": "user", "content": json.dumps({"request": data, "schema": schema}, ensure_ascii=False)},
        ]
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(60, connect=10)) as client:
                payload = await request_json(
                    client, "POST", ARTI_CHAT_URL, session=request.session_id,
                    channel=f"group:{request.task.agent}", retry=request.task.attempts > 1,
                    request_id=f"{request.session_id}-{request.task.id}-{request.task.attempts}",
                    headers={"Authorization": f"Bearer {settings.arti_api_key}"},
                    json={"model": ARTI_CHAT_MODEL, "messages": messages, "stream": False},
                )
            content = payload["choices"][0]["message"]["content"]
            result = Result.model_validate_json(public_model_content(content.replace(settings.arti_api_key, "[已隐藏]")))
            result.summary = public_model_content(result.summary)
            for field in ("points", "assumptions", "invalidations"):
                setattr(result, field, [text for item in getattr(result, field) if (text := public_model_content(item))])
            result.requests = [
                item.model_copy(update={"question": question})
                for item in result.requests if (question := public_model_content(item.question))
            ]
            if not result.summary:
                raise ValueError("Empty public answer")
        except BudgetExhausted:
            raise
        except LiveDisabled as exc:
            raise ProviderError(str(exc)) from None
        except httpx.HTTPStatusError as exc:
            raise ProviderError(f"ARTi HTTP {exc.response.status_code}") from None
        except (httpx.RequestError, KeyError, IndexError, TypeError, ValueError, AttributeError):
            raise ProviderError("ARTi 连接或响应格式无效。") from None
        result.evidence = []
        result.chart = None
        result.financials = None
        result.event = None
        result.trace = None
        return result
