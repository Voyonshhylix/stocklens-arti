import asyncio
import time
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import main
from backend.app.budget import BudgetExhausted
from backend.app.ledger import RequestLedger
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
    monkeypatch.setattr(transport, "live_budget", RequestLedger(tmp_path / "budget.db", 24, 12))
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
    assert [task["agent"] for task in state["tasks"] if task["attempts"]] == ["bear", "fundamental"]
    messages = state["messages"]
    handoff = next(message for message in messages if message["kind"] == "collaboration")
    assert handoff["mentions"] == ["fundamental"] and handoff["author"] == "bear"
    supplement = next(message for message in messages if message["reply_to"] == handoff["id"])
    assert supplement["author"] == "fundamental"
    assert "区分收入与现金流" in " ".join(supplement["result"]["points"])
    assert any(item["agent"] == "fundamental" for item in state["evidence"].values())
    assert state["report"]["version"] == 1
    assert state["report"]["updated_agents"] == ["bear", "fundamental"]
    assert not state["report"]["assumptions"]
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
    browser_api.post(url + "/messages", json={"text": "请全面研究 NVDA 的投资逻辑"})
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


def test_market_legacy_chat_and_group_live_share_pre_dispatch_budget(monkeypatch, tmp_path):
    calls = []
    config = replace(settings, mode="live", arti_api_key="test-only", arti_base_url="https://example.invalid",
                     arti_endpoints={"quote": "/quote"}, arti_auth_header="Authorization", arti_max_retries=1)
    monkeypatch.setattr(providers, "settings", config)
    monkeypatch.setattr(transport, "live_budget", RequestLedger(tmp_path / "budget.db", 4, 4))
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


@pytest.mark.parametrize(("question", "agent", "skill", "card"), [
    ("NVDA 的盈利能力如何？请分析利润率。", "fundamental", "盈利与回款核对", "financials"),
    ("这家公司近期新闻有哪些？", "news", "披露时间核对", "event"),
])
def test_specialized_intent_only_runs_its_own_desk(browser_api, question, agent, skill, card):
    url = create(browser_api)
    assert browser_api.post(url + "/messages", json={"text": question}).status_code == 202
    state = settled(browser_api, url)
    assert state["simulated_used"] == 1
    assert [task["agent"] for task in state["tasks"]] == [agent]
    result = next(message["result"] for message in state["messages"] if message["kind"] == "result")
    assert result[card]
    assert result["trace"]["skill"] == skill
    assert result["trace"]["knowledge_ids"]
    assert state["report"]["updated_agents"] == [agent]
    assert state["reports"]["1"] == state["report"]


def test_bear_delegation_depends_on_evidence_and_risk_reuses_context(browser_api):
    url = create(browser_api)
    browser_api.post(url + "/messages", json={"text": "请看空研究员挑战我的投资判断。"})
    fresh = settled(browser_api, url)
    assert fresh["simulated_used"] == 2
    assert fresh["report"]["updated_agents"] == ["bear", "fundamental"]
    assert len([m for m in fresh["messages"] if m["kind"] == "collaboration"]) == 1
    existing_ids = set(fresh["evidence"])
    assert existing_ids
    browser_api.post(url + "/messages", json={"text": "@看空研究员 再次挑战这个判断。"})
    later = settled(browser_api, url)
    assert later["simulated_used"] == 3
    assert later["report"]["updated_agents"] == ["bear"]
    assert len([m for m in later["messages"] if m["kind"] == "collaboration"]) == 1
    browser_api.post(url + "/messages", json={"text": "@风险专家 请基于已有证据重新分析风险。"})
    risk = settled(browser_api, url)
    assert risk["simulated_used"] == 4
    assert risk["report"]["updated_agents"] == ["risk"]
    assert risk["reports"]["1"] == fresh["report"]
    assert risk["report"]["version"] == 3 and risk["report"]["assumptions"]
    result = next(m["result"] for m in risk["messages"] if m["author"] == "risk" and m["kind"] == "result")
    assert set(result["refs"]) == existing_ids
    assert result["trace"]["skill"] == "证据驱动的风险复查"


def test_public_profiles_use_registry_without_exposing_prompts(browser_api):
    from tradingagents_adapter.registry import EXPERTS

    demo = browser_api.get("/api/groups/demo").json()
    for expert in demo["agents"]:
        key = expert["id"]
        assert key in EXPERTS and expert["scope"] and len(expert["skills"]) == 2
        assert expert["tools"] == sorted(EXPERTS[key].tools)
        source = browser_api.get(expert["library"][0]["url"]).text
        assert 'id="method"' in source and 'id="validation"' in source
        assert EXPERTS[key].prompt not in source
        assert "prompt" not in expert


def test_group_live_contract_with_fake_http_exposes_only_public_answer(monkeypatch, tmp_path):
    config = replace(settings, mode="live", arti_api_key="fixture-token")
    monkeypatch.setenv("ARTI_ALLOW_LIVE", "true")
    monkeypatch.setattr(providers, "settings", config)
    monkeypatch.setattr(transport, "live_budget", RequestLedger(tmp_path / "live.db", 1, 1))

    async def fake(self, url, *, headers, json, follow_redirects):
        assert json["messages"][0]["role"] == "system"
        assert json["messages"][0]["content"].startswith("role guidance")
        assert not follow_redirects and json["stream"] is False
        result = '{"summary":"公开结论","points":["<think>hidden</think>可公开证据","fixture-token"]}'
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "choices": [{"message": {"content": "<think>hidden</think>" + result, "reasoning_content": "secret reasoning"}}],
        })

    monkeypatch.setattr(httpx.AsyncClient, "post", fake)
    req = providers.AgentRequest(
        "NVDA", Task(agent="fundamental", question="应用契约", reply_to="test", attempts=1),
        "role guidance", {"name": "finance"}, [], [], [], {}, {}, session_id="isolated",
    )
    result = asyncio.run(providers.LiveArtiProvider().execute(req))
    assert result.summary == "公开结论"
    assert result.points == ["可公开证据", "[已隐藏]"]
    assert not result.evidence
    assert transport.live_budget.history("isolated")[0]["state"] == "succeeded"


def test_live_budget_block_admits_task_after_confirmed_limit_change(browser_api, monkeypatch, tmp_path):
    config = replace(settings, mode="live", arti_api_key="fixture-token")
    monkeypatch.setenv("ARTI_ALLOW_LIVE", "true")
    monkeypatch.setattr(api, "settings", config)
    monkeypatch.setattr(providers, "settings", config)
    ledger = RequestLedger(tmp_path / "approval.db", 0, 1)
    monkeypatch.setattr(transport, "live_budget", ledger)

    async def fake(self, url, **kwargs):
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "choices": [{"message": {"content": '{"summary":"公开结果"}'}}],
        })

    monkeypatch.setattr(httpx.AsyncClient, "post", fake)
    url = create(browser_api, mode="live")
    browser_api.post(url + "/messages", json={"text": "@新闻专家 公开结果测试"})
    blocked = settled(browser_api, url)
    assert blocked["live_budget"]["started"] == 0
    task = blocked["tasks"][0]
    assert task["status"] == "blocked"
    route = f"{url}/tasks/{task['id']}/retry"
    assert browser_api.post(route).status_code == 409
    ledger.set_limit(1, confirmed=True)
    assert browser_api.post(route).status_code == 202
    recovered = settled(browser_api, url)
    assert recovered["tasks"][0]["status"] == "done"
    assert recovered["live_budget"]["started"] == recovered["session_live_budget"]["started"] == 1
    assert recovered["report"]["partial"]  # Model text alone cannot fill the source gap.


def test_one_round_caps_delegation_across_multiple_experts():
    from backend.group.runtime import MessageRouter

    router = MessageRouter()
    group = Session(mode="mock")
    first = Task(agent="bull", question="增长", reply_to="plan", round_id="plan")
    second = Task(agent="bear", question="反证", reply_to="plan", round_id="plan")
    proposals = Result(summary="公开结论", requests=[
        Delegation(agent="fundamental", question="财务核对"),
        Delegation(agent="news", question="核对公告"),
    ])
    group.tasks = [first, second, *router.delegate(group, first, proposals, "public")]
    assert len(group.tasks) == 4
    assert not router.delegate(group, second, proposals, "public")
