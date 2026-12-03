"""Task execution, collaboration routing and checkpointed group orchestration."""
from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable

from backend.app.budget import BudgetExhausted, BudgetManager
from tradingagents_adapter.registry import EXPERTS, require_tool

from .context import (
    PROFILES, SPECIAL_TOOLS, AgentRegistry, KnowledgeRetriever, LocalTools,
    SessionMemory, SharedEvidenceStore, SkillLoader,
)
from .intent import select_desks
from .models import Message, ResearchReport, ResearchTrace, Result, Session, Task, UserMessage
from .providers import AgentRequest, LiveArtiProvider, MockProvider, Provider, ProviderError

logger = logging.getLogger(__name__)
FULL_PLAN = ("fundamental", "technical", "news", "bull", "bear", "risk", "director")
REVIEWERS = ("risk", "director")
MAX_ROUND_DELEGATIONS = 2


class MessageRouter:
    def mentions(self, text: str) -> list[str]:
        aliases = {alias: key for key, role in EXPERTS.items() for alias in (role.name, key, PROFILES[key].name)}
        names = "|".join(re.escape(alias) for alias in sorted(aliases, key=len, reverse=True))
        return list(dict.fromkeys(
            aliases[match.group(1)] for match in re.finditer(rf"@({names})(?![a-zA-Z0-9_])", text)
        ))

    def accept(self, group: Session, payload: UserMessage) -> list[Task]:
        text = payload.text.strip()
        if not text:
            raise ValueError("请输入研究问题。")
        replied_to = next((item for item in group.messages if item.id == payload.reply_to), None)
        if payload.reply_to and replied_to is None:
            raise ValueError("回复的消息不存在。")
        mentions = self.mentions(text)
        user = Message(author="user", kind="user", text=text, reply_to=payload.reply_to, mentions=mentions)
        group.messages.append(user)
        targets = mentions or ([replied_to.author] if replied_to and replied_to.author in EXPERTS else [])
        targets = targets or select_desks(text)
        plan = targets or list(FULL_PLAN)
        assignment = Message(
            author="director", kind="assignment", reply_to=user.id, mentions=plan,
            text="这轮交给相关专家。研究发布后会汇入报告。" if targets else
            "先拆分业务、技术和事件证据，再交由多空研究员辩论、风控审议并汇总。",
        )
        group.messages.append(assignment)
        question = text if replied_to is None else f"{text}\n回复内容：{replied_to.text[:900]}"
        return [Task(agent=key, question=question, reply_to=assignment.id, round_id=assignment.id) for key in plan]

    def delegate(self, group: Session, task: Task, result: Result, reply_to: str) -> list[Task]:
        if not result.requests or task.depth >= 1:
            return []
        require_tool(task.agent, "delegate")
        remaining = MAX_ROUND_DELEGATIONS - sum(
            item.depth > 0 and item.round_id == task.round_id for item in group.tasks
        )
        followups = []
        assigned = set()
        for request in result.requests:
            if len(followups) >= remaining:
                break
            target = request.agent
            if target not in EXPERTS or target in {task.agent, *REVIEWERS} or target in assigned:
                continue
            assigned.add(target)
            message = Message(
                author=task.agent, kind="collaboration", text=request.question,
                mentions=[target], reply_to=reply_to,
            )
            group.messages.append(message)
            followups.append(Task(
                agent=target, question=request.question, reply_to=message.id, depth=task.depth + 1, round_id=task.round_id,
            ))
        return followups


class AgentRuntime:
    def __init__(self, memory: SessionMemory):
        self.memory = memory
        self.registry = AgentRegistry()
        self.skills = SkillLoader()
        self.knowledge = KnowledgeRetriever()
        self.evidence = SharedEvidenceStore()
        self.tools = LocalTools()

    async def execute(self, group: Session, task: Task, provider: Provider) -> Result:
        role = self.registry.get(task.agent)
        tool = SPECIAL_TOOLS.get(task.agent)
        evidence = self.evidence.read(group, task.agent)
        request = AgentRequest(
            symbol=group.symbol, session_id=group.id, task=task.model_copy(deep=True), system_prompt=role.prompt,
            skill=self.skills.load(task.agent, task.question), knowledge=self.knowledge.retrieve(task.agent, task.question),
            evidence=[item.model_copy() for item in evidence],
            private_notes=self.memory.read_private(group, task.agent),
            local_data=self.tools.execute(task.agent, tool) if tool and group.mode == "mock" else {},
            shared_findings={key: value.summary for key, value in group.outputs.items() if key != task.agent},
        )
        result = await provider.execute(request)
        if result.requests:
            require_tool(task.agent, "delegate")
        allowed_refs = {item.id for item in evidence}
        result.refs = list(dict.fromkeys(ref for ref in result.refs if ref in allowed_refs))
        result.trace = ResearchTrace(
            skill=request.skill["name"], knowledge_ids=[passage["id"] for passage in request.knowledge],
            tools_used=["shared_evidence", *([tool] if tool and request.local_data else [])],
        )
        self.evidence.publish(group, task.agent, result.evidence)
        self.memory.remember(group, task.agent, task.question)
        return result


class GroupOrchestrator:
    def __init__(self, memory: SessionMemory, publish: Callable[[Session], Awaitable[None]]):
        self.memory = memory
        self.publish = publish
        self.runtime = AgentRuntime(memory)
        self.router = MessageRouter()

    async def checkpoint(self, group: Session) -> None:
        group.version += 1
        self.memory.save(group)
        await self.publish(group)

    async def _execute_task(
        self, group: Session, task: Task, simulated_budget: BudgetManager,
    ) -> Result:
        async def execute(provider: Provider) -> Result:
            task.attempts += 1
            task.status = "running"
            task.error = ""
            await self.checkpoint(group)
            return await self.runtime.execute(group, task, provider)

        async def simulate() -> Result:
            group.simulated_used += 1
            fail = group.fail_once == task.agent and not group.fault_fired
            group.fault_fired |= fail
            return await execute(MockProvider(fail=fail))

        if group.mode == "mock":
            return await simulated_budget.call(simulate, retry=task.attempts > 0)
        return await execute(LiveArtiProvider())

    async def run(self, group: Session, plan: list[Task]) -> None:
        simulated_budget = BudgetManager(max(0, group.simulated_limit - group.simulated_used))
        group.status = "running"
        await self.checkpoint(group)
        try:
            for index, task in enumerate(plan):
                try:
                    result = await self._execute_task(group, task, simulated_budget)
                except BudgetExhausted:
                    for remaining in plan[index:]:
                        remaining.status = "blocked"
                        remaining.error = "请求预算已用尽。"
                    group.messages.append(Message(
                        author="director", kind="error", text="请求预算已用尽，保留现有研究并生成部分报告。",
                    ))
                    break
                except (ProviderError, PermissionError) as exc:
                    self._fail(group, task, str(exc))
                except Exception:
                    logger.exception("Group task failed (%s)", task.agent)
                    self._fail(group, task, "专家执行中断，可单独重试。")
                else:
                    task.status = "done"
                    group.outputs[task.agent] = result
                    message = Message(
                        author=task.agent, kind="result", text=result.summary,
                        result=result, reply_to=task.reply_to,
                    )
                    group.messages.append(message)
                    followups = self.router.delegate(group, task, result, message.id)
                    plan[index + 1:index + 1] = followups
                    group.tasks.extend(followups)
                await self.checkpoint(group)
        finally:
            self.finish(group, [task.agent for task in plan if task.status == "done"])
            await asyncio.shield(self.checkpoint(group))

    @staticmethod
    def _fail(group: Session, task: Task, error: str) -> None:
        task.status = "failed"
        task.error = error
        group.messages.append(Message(
            author=task.agent, kind="error", text=error, reply_to=task.reply_to,
        ))

    @staticmethod
    def finish(group: Session, updated: list[str]) -> None:
        gaps = [
            f"{EXPERTS[task.agent].name}：{task.error or '待处理'}"
            for task in group.tasks if task.status in {"failed", "blocked", "running", "queued"}
        ]
        if group.mode == "live" and not group.evidence:
            gaps.append("当前仅有模型文本，缺少已核验可登记的研究来源。")
        director = group.outputs.get("director")
        risk = group.outputs.get("risk")
        version = group.report.version + 1 if group.report else 1
        summary = (
            f"当前已有 {len(group.outputs)}/7 位专家发布研究，登记 {len(group.evidence)} 条证据。"
            + (" 部分任务待补充。" if gaps else " 可按下方假设与条件继续验证。")
        )
        if director and "director" in updated:
            summary += " " + director.summary
        elif updated:
            summary += " 本轮更新：" + "、".join(EXPERTS[key].name for key in dict.fromkeys(updated)) + "。"
        group.report = ResearchReport(
            version=version, partial=bool(gaps), summary=summary,
            findings={key: value.summary for key, value in group.outputs.items()},
            evidence_ids=list(group.evidence),
            assumptions=risk.assumptions if risk else [],
            invalidations=risk.invalidations if risk else [],
            gaps=list(dict.fromkeys(gaps)), updated_agents=list(dict.fromkeys(updated)),
        )
        group.reports[version] = group.report
        group.status = "partial" if gaps else "complete"
        group.messages.append(Message(
            author="director", kind="report", report_version=version, text=f"{'部分报告' if gaps else '研究报告'} · 第 {version} 版\n{summary}",
        ))
