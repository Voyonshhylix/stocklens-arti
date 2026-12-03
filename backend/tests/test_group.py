import asyncio
import time
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import main
from backend.app.budget import BudgetExhausted, BudgetManager
from backend.app.config import settings
from backend.app.storage import JsonStore
from backend.argi import transport
from backend.argi.client import ArtiClient, ArtiNotConfigured, ArtiRequestError
from backend.group import api, providers
from backend.group.context import LocalTools, SessionMemory
from backend.group.models import Delegation, Result, Session, Task
from backend.group.runtime import AgentRuntime
from tradingagents_adapter.base import AgentContext
from tradingagents_adapter.real_adapter import AdapterUnavailable, ArtiAnalysisAdapter


@pytest.fixture
def browser_api(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "store", JsonStore(tmp_path))
    monkeypatch.setattr(transport, "live_budget", BudgetManager(24))
    monkeypatch.setenv("ARTI_ALLOW_LIVE", "false")
    with TestClient(main.app) as client:
        yield client


def create(client, **options):
    response = client.post("/api/groups", json=options)
    assert response.status_code == 201
    return "/api/groups/" + response.json()["id"]


def settled(client, url):
    for _ in range(180):
        state = client.get(url).json()
        if not state["active"]:
            return state
        time.sleep(0.04)
    pytest.fail("Group did not settle")


def test_demo_is_fixed_complete_and_offline(browser_api):
    demo = browser_api.get("/api/groups/demo").json()
    assert demo["mode"] == "demo" and demo["status"] == "complete"
    assert len(demo["agents"]) == 7
    assert len({message["author"] for message in demo["messages"]}) == 8
    assert sum(message["kind"] == "user" for message in demo["messages"]) == 2
    assert any(message.get("result") and message["result"]["chart"] for message in demo["messages"])
    assert demo["report"]["invalidations"]
    assert demo["live_budget"]["started"] == 0
    for item in demo["evidence"].values():
        source = browser_api.get(item["source_url"].split("#")[0])
        assert item["example"] and item["claim"] in source.text
    assert browser_api.post("/api/groups", json={"mode": "live"}).status_code == 403


def test_mention_and_agent_delegation_update_report(browser_api):
    url = create(browser_api)
    response = browser_api.post(url + "/messages", json={"text": "@看空研究员 检查需求证据"})
    assert response.status_code == 202
    state = settled(browser_api, url)
    assert [task["agent"] for task in state["tasks"] if task["attempts"]] == [
        "bear", "risk", "director", "fundamental",
    ]
    messages = state["messages"]
    handoff = next(message for message in messages if message["kind"] == "collaboration")
    assert handoff["mentions"] == ["fundamental"] and handoff["author"] == "bear"
    supplement = next(message for message in messages if message["reply_to"] == handoff["id"])
    assert supplement["author"] == "fundamental"
    assert "区分收入与现金流" in " ".join(supplement["result"]["points"])
    assert any(item["agent"] == "fundamental" for item in state["evidence"].values())
    assert state["report"]["assumptions"] and state["report"]["version"] == 1
    assert state["report"]["partial"] is False
    response = browser_api.post(url + "/messages", json={"text": "再检查客户集中度", "reply_to": supplement["id"]})
    assert response.status_code == 202
    assert settled(browser_api, url)["report"]["version"] == 2


def test_502_partial_and_single_retry_preserves_successful_checkpoints(browser_api):
    url = create(browser_api, fail_agent="technical")
    browser_api.post(url + "/messages", json={"text": "研究英伟达长期增长"})
    first = settled(browser_api, url)
    assert first["status"] == "partial" and first["report"]["partial"]
    assert len(first["report"]["findings"]) == 6
    task = next(task for task in first["tasks"] if task["status"] == "failed")
    assert task["agent"] == "technical" and task["attempts"] == 1 and "502" in task["error"]
    assert browser_api.post(f"{url}/tasks/{task['id']}/retry").status_code == 202
    second = settled(browser_api, url)
    assert second["status"] == "complete" and second["report"]["version"] == 2
    assert second["simulated_used"] == first["simulated_used"] + 1
    assert set(first["evidence"]) < set(second["evidence"])
    assert first["messages"] == second["messages"][:len(first["messages"])]
    assert second["live_budget"]["started"] == 0


def test_budget_stop_retains_outputs(browser_api):
    url = create(browser_api, budget=2)
    browser_api.post(url + "/messages", json={"text": "研究 NVDA"})
    first = settled(browser_api, url)
    assert first["simulated_used"] == 2 and first["report"]["partial"]
    assert len(first["evidence"]) == 2
    assert sum(task["attempts"] for task in first["tasks"]) == 2
    assert set(task["status"] for task in first["tasks"]) == {"done", "blocked"}
    browser_api.post(url + "/messages", json={"text": "@新闻专家 请再查事件"})
    second = settled(browser_api, url)
    assert second["simulated_used"] == 2 and second["evidence"] == first["evidence"]
    assert second["report"]["findings"] == first["report"]["findings"]
    assert second["live_budget"]["started"] == 0


def test_role_context_permissions_and_private_memory(tmp_path):
    captured = []

    class RecordingProvider:
        async def execute(self, request):
            captured.append(request)
            if request.task.agent == "technical":
                return Result(summary="禁止委托", requests=[Delegation(agent="bear", question="delegation")])
            return Result(summary="发布研究", refs=["invented"])

    async def scenario():
        memory = SessionMemory(JsonStore(tmp_path))
        runtime = AgentRuntime(memory)
        group = Session(mode="mock", private_notes={"bear": ["private bear"], "fundamental": ["private fundamental"]})
        for role in ["bear", "fundamental"]:
            result = await runtime.execute(group, Task(agent=role, question="增长", reply_to="test"), RecordingProvider())
            assert not result.refs
        with pytest.raises(PermissionError):
            await runtime.execute(group, Task(agent="technical", question="增长", reply_to="test"), RecordingProvider())
        with pytest.raises(PermissionError):
            LocalTools().execute("bear", "financials")
        public = await api.snapshot(group)
        assert "private_notes" not in public and "outputs" not in public

    asyncio.run(scenario())
    bear, fundamental, _ = captured
    assert bear.system_prompt != fundamental.system_prompt
    assert bear.skill != fundamental.skill
    assert bear.knowledge != fundamental.knowledge
    assert bear.private_notes == ["private bear"]
    assert fundamental.private_notes == ["private fundamental"]
    assert not bear.local_data and fundamental.local_data["example"]


def test_market_legacy_chat_and_group_live_share_pre_dispatch_budget(monkeypatch):
    calls = []
    config = replace(settings, mode="live", arti_api_key="test-only", arti_base_url="https://example.invalid",
                     arti_endpoints={"quote": "/quote"}, arti_auth_header="Authorization", arti_max_retries=1)
    monkeypatch.setattr(providers, "settings", config)
    monkeypatch.setattr(transport, "live_budget", BudgetManager(4))
    monkeypatch.setenv("ARTI_ALLOW_LIVE", "false")

    async def mock_http(self, url, *, follow_redirects, **kwargs):
        assert follow_redirects is False
        reserved = await transport.live_budget.snapshot()
        assert reserved.started == len(calls) + 1
        calls.append(url)
        status = 502 if len(calls) in {1, 4} else 200
        payload = {"choices": [{"message": {"content": "Legacy fixture summary"}}]} if len(calls) == 3 else {}
        return httpx.Response(status, request=httpx.Request("GET", url), json=payload)

    monkeypatch.setattr(httpx.AsyncClient, "get", mock_http)
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_http)

    async def scenario():
        market = ArtiClient(config)
        context = AgentContext(run_id="test", symbol="NVDA", market="US", as_of="2026-12-03", depth="quick")
        group_context = providers.AgentRequest(
            "NVDA", Task(agent="bear", question="增长", reply_to="test"), "prompt", {}, [], [], [], {}, {},
        )
        async with httpx.AsyncClient() as client:
            adapter = ArtiAnalysisAdapter("test-only", client)
            with pytest.raises(ArtiNotConfigured):
                await market.fetch("quote", {})
            with pytest.raises(AdapterUnavailable, match="未启用"):
                await adapter.analyze("fundamental", context)
            with pytest.raises(providers.ProviderError, match="未启用"):
                await providers.LiveArtiProvider().execute(group_context)
            assert not calls

            monkeypatch.setenv("ARTI_ALLOW_LIVE", "true")
            assert await market.fetch("quote", {}) == {}
            assert (await adapter.analyze("fundamental", context)).summary == "Legacy fixture summary"
            with pytest.raises(providers.ProviderError, match="502"):
                await providers.LiveArtiProvider().execute(group_context)
            with pytest.raises(AdapterUnavailable, match="预算"):
                await adapter.analyze("fundamental", context)
            with pytest.raises(ArtiRequestError, match="budget"):
                await market.fetch("quote", {})
            with pytest.raises(BudgetExhausted):
                await providers.LiveArtiProvider().execute(group_context)
        budget = await transport.live_budget.snapshot()
        assert (len(calls), budget.started, budget.succeeded, budget.failed, budget.retries) == (4, 4, 2, 2, 1)

    asyncio.run(scenario())
