"""FastAPI entry points for the NVDA expert group and its checkpoint stream."""
from __future__ import annotations

import asyncio
import html
import json
from dataclasses import asdict

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, StreamingResponse

from backend.app.config import settings
from backend.app.events import hub
from backend.app.storage import JsonStore
from backend.argi import transport

from .context import AgentRegistry, SessionMemory, SkillLoader, read_role
from .demo import demo_session
from .models import CreateGroup, Session, Task, UserMessage
from .runtime import GroupOrchestrator

router = APIRouter(prefix="/api/groups", tags=["groups"])
active: dict[str, asyncio.Task] = {}


def memory(request: Request) -> SessionMemory:
    store: JsonStore = request.app.state.group_store()
    return SessionMemory(store)


def get_group(request: Request, group_id: str) -> Session:
    group = memory(request).load(group_id)
    if group is None:
        raise HTTPException(404, "研究群不存在。")
    return group


async def snapshot(group: Session) -> dict:
    return {
        **group.model_dump(mode="json", exclude={"private_notes", "outputs", "fail_once", "fault_fired", "tasks"}),
        "tasks": [task.model_dump(mode="json", exclude={"question"}) for task in group.tasks],
        "agents": AgentRegistry().roster(),
        "active": group.status == "running" and group.id in active,
        "live_budget": asdict(await transport.live_budget.snapshot()),
        "session_live_budget": asdict(await transport.live_budget.snapshot(group.id)) if group.mode == "live" else None,
    }


async def publish(group: Session) -> None:
    await hub.publish(f"group:{group.id}", "group", await snapshot(group))


def orchestrator(request: Request) -> GroupOrchestrator:
    return GroupOrchestrator(memory(request), publish)


def require_live() -> None:
    if not transport.live_allowed() or not settings.is_live or not settings.arti_api_key:
        raise HTTPException(403, "真实 ARTi 调用未启用。")


def require_idle(group: Session) -> None:
    if group.id in active:
        raise HTTPException(409, "专家正在执行，请等待当前研究完成。")
    if group.mode == "live":
        require_live()


def start(group: Session, plan: list[Task], engine: GroupOrchestrator) -> None:
    group.status = "running"
    engine.memory.save(group)
    task = asyncio.create_task(engine.run(group, plan))
    active[group.id] = task
    task.add_done_callback(lambda _: active.pop(group.id, None))


@router.get("/demo")
async def demo() -> dict:
    return await snapshot(await demo_session())


@router.get("/library/{agent}", response_class=HTMLResponse)
async def library(agent: str) -> str:
    try:
        profile = AgentRegistry().public_profile(agent)
        content = read_role(agent)
    except KeyError:
        raise HTTPException(404, "知识库条目不存在。") from None
    escape = html.escape
    items = "".join(
        f"<h3>{escape(skill['name'])}</h3><ul>"
        + "".join(f"<li>{escape(item)}</li>" for item in skill["checklist"]) + "</ul>"
        for skill in SkillLoader().list(agent)
    )
    sample = content["sample"]
    details = "".join(
        f"<p>{escape(item['label'])}：{escape(item['value'])} {escape(item['unit'])}</p>"
        for item in sample.get("financials", {}).get("metrics", [])
    )
    if sample.get("event"):
        details += f"<p>{escape(sample['event']['phase'])}。{escape(sample['event']['detail'])}</p>"
    passages = "".join(
        f'<p id="{escape(item["id"])}">{escape(item["text"])}</p>' for item in content["knowledge"]
    )
    return (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        '<title>StockLens · 知识库与 Skills</title><style>body{font:17px/1.7 system-ui;max-width:52rem;margin:4rem auto;padding:0 1rem}'
        ':target{background:#dcf7eb}</style>'
        f'<h1>{escape(profile["role"])}</h1><p>{escape(profile["scope"])}</p>'
        f'<h2 id="skill">Skill</h2>{items}<h2>本地知识库</h2>{passages}'
        f'<h2 id="sample">示例证据</h2><p>{escape(sample["claim"])}</p>{details}'
        '<p>来源为 StockLens 随附的合成案例和研究方法，不代表已核验行情、财报或投资结论。</p></html>'
    )


@router.post("", status_code=201)
async def create(payload: CreateGroup, request: Request) -> dict:
    if payload.mode == "live":
        require_live()
        if payload.fail_agent is not None:
            raise HTTPException(422, "故障模拟仅适用于 Mock。")
    if payload.fail_agent and payload.fail_agent not in {agent["id"] for agent in AgentRegistry().roster()}:
        raise HTTPException(422, "模拟故障的专家不存在。")
    group = Session(mode=payload.mode, simulated_limit=payload.budget, fail_once=payload.fail_agent)
    memory(request).save(group)
    return await snapshot(group)


@router.get("/{group_id}")
async def get(group_id: str, request: Request) -> dict:
    return await snapshot(get_group(request, group_id))


@router.post("/{group_id}/messages", status_code=202)
async def send(group_id: str, payload: UserMessage, request: Request) -> dict:
    group = get_group(request, group_id)
    require_idle(group)
    engine = orchestrator(request)
    if any(task.status in {"queued", "running"} for task in group.tasks):
        raise HTTPException(409, "上次研究已中断，请重试该专家以恢复。")
    try:
        plan = engine.router.accept(group, payload)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    group.tasks.extend(plan)
    start(group, plan, engine)
    return await snapshot(group)


@router.post("/{group_id}/tasks/{task_id}/retry", status_code=202)
async def retry(group_id: str, task_id: str, request: Request) -> dict:
    group = get_group(request, group_id)
    require_idle(group)
    task = next((item for item in group.tasks if item.id == task_id), None)
    retry_statuses = {"failed", "running", "queued"}
    if group.mode == "live":
        retry_statuses.add("blocked")
    if not task or task.status not in retry_statuses:
        raise HTTPException(409, "该任务不可重试。")
    if task.status == "blocked":
        budgets = (await transport.live_budget.snapshot(), await transport.live_budget.snapshot(group.id))
        if any(item.started >= item.limit for item in budgets):
            raise HTTPException(409, "真实请求仍受预算限制。")
    pending = [item for item in group.tasks if item.status in {"queued", "running"} and item.id != task_id]
    task.status = "queued"
    start(group, [task, *pending], orchestrator(request))
    return await snapshot(group)


@router.get("/{group_id}/events")
async def events(group_id: str, request: Request) -> StreamingResponse:
    get_group(request, group_id)
    key = f"group:{group_id}"

    async def stream():
        queue = await hub.subscribe(key)
        try:
            yield f"data: {json.dumps(await snapshot(get_group(request, group_id)), ensure_ascii=False)}\n\n"
            while not await request.is_disconnected():
                try:
                    event = await asyncio.wait_for(queue.get(), 15)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                yield f"data: {json.dumps(event['data'], ensure_ascii=False)}\n\n"
        finally:
            await hub.unsubscribe(key, queue)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache", "X-Accel-Buffering": "no",
    })
