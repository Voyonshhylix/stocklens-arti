"""Scripted NVDA playback. This path executes no research or network calls."""
from pathlib import Path
import json

from .context import KnowledgeRetriever, SkillLoader
from .models import Message, ResearchReport, Session, Task
from .providers import AgentRequest, DemoProvider

STORY = Path(__file__).resolve().parents[2] / "examples" / "nvda-demo.json"


async def demo_session() -> Session:
    group = Session(id="nvda-demo", mode="demo", status="complete", simulated_limit=0)
    provider = DemoProvider()
    for index, (author, kind, text, mentions, parent) in enumerate(json.loads(STORY.read_text(encoding="utf-8"))):
        previous = group.messages[parent].id if parent is not None else None
        message = Message(
            id=f"demo-{index}", at=f"2026-12-03T01:{index:02d}:00+00:00",
            author=author, kind=kind, text=text, mentions=mentions, reply_to=previous,
        )
        if kind == "result":
            task = Task(id=message.id, agent=author, question=text, reply_to=previous, status="done")
            result = await provider.execute(AgentRequest(
                group.symbol, task, "", SkillLoader().load(author),
                KnowledgeRetriever().retrieve(author, text), [], [], {}, {},
            ))
            result.summary = text
            if author == "risk":
                result.assumptions = ["采购兑现", "替代分流有限", "利润率稳定"]
                result.invalidations = ["若多个核心客户下修外购指引，且库存或应收连续两期快于收入增长，重新评估。"]
            group.tasks.append(task)
            group.evidence.update({card.id: card for card in result.evidence})
            group.outputs[author] = result
            message.result = result
        group.messages.append(message)
    final = group.messages[-1]
    group.outputs["director"] = await provider.execute(AgentRequest(
        group.symbol, Task(id=final.id, agent="director", question=final.text, reply_to=final.reply_to, status="done"),
        "", SkillLoader().load("director"), KnowledgeRetriever().retrieve("director", final.text), [], [], {}, {},
    ))
    group.outputs["director"].summary = final.text
    group.tasks.append(Task(id=final.id, agent="director", question=final.text, reply_to=final.reply_to, status="done"))
    group.report = ResearchReport(
        version=1, partial=False, summary=final.text,
        findings={key: value.summary for key, value in group.outputs.items()},
        evidence_ids=list(group.evidence),
        assumptions=["推理需求形成持续付费", "自研芯片分流有限", "收入增长兑现为经营现金流"],
        invalidations=[
            "如果多个核心客户下调外购采购指引，重估市场份额假设。",
            "如果库存或应收增速连续两期超过营收增速，检查收入向现金流转化。",
            "如果主要场景出现价格下降且单位成本降幅不足，重估利润率与估值。",
        ],
        gaps=[], updated_agents=list(group.outputs),
    )
    final.report_version = 1
    group.reports[1] = group.report
    return group
