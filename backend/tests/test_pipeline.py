import asyncio
import logging
import time
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import main, pipeline
from backend.app.config import settings
from backend.app.main import app
from backend.app.models import AnalyzeRequest
from backend.app.pipeline import create_run, run_analysis
from backend.app.storage import JsonStore
from backend.argi import client as market_client
from backend.argi.client import ArtiClient, ArtiError, ArtiNotConfigured
from backend.report.html import render_report_html
from tradingagents_adapter import AGENT_LABELS, AGENT_ORDER
from tradingagents_adapter.base import PRIMARY_AGENTS


@pytest.fixture
def store(tmp_path):
    return JsonStore(tmp_path)


@pytest.fixture(autouse=True)
def offline_settings(monkeypatch, store):
    from backend.app.ledger import RequestLedger
    from backend.argi import transport
    monkeypatch.setattr(transport, "live_budget", RequestLedger(store.root / "budget.db", 24, 24))
    monkeypatch.setenv("ARTI_ALLOW_LIVE", "false")
    config = replace(settings, mode="mock", arti_api_key="")
    monkeypatch.setattr(main, "settings", config)
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(pipeline, "settings", config)
    monkeypatch.setattr(market_client, "settings", config)
    async def forbid_request(*args, **kwargs):
        pytest.fail("Tests must supply a local HTTP response instead of calling ARTi")
    monkeypatch.setattr(httpx.AsyncClient, "post", forbid_request)
    monkeypatch.setattr(httpx.AsyncClient, "get", forbid_request)


def test_mock_pipeline_builds_structured_report(store):
    run = create_run(AnalyzeRequest(symbol="NVDA"), store)
    result = asyncio.run(run_analysis(run.run_id, store, delay=0))

    assert result is not None
    assert result.status.value == "completed"
    assert result.progress == 100
    assert len(result.agent_outputs) == 7

    report = result.report
    assert report is not None
    assert report.symbol == "NVDA"
    assert report.data_mode == "mock"

    payload = report.model_dump()
    for key in (
        "summary", "business_model", "valuation", "risks", "bull_case", "bear_case",
        "evidence", "invalidation_conditions", "confidence", "dissent", "data_sources",
        "agent_outputs",
    ):
        assert key in payload

    assert any(item.stance.value == "support" for item in report.evidence)
    assert any(item.stance.value == "counter" for item in report.evidence)
    assert report.invalidation_conditions
    assert report.confidence.reasons
    assert report.dissent
    assert store.get_report(run.run_id) is not None


def test_html_export_includes_required_sections(store):
    run = create_run(AnalyzeRequest(symbol="NVDA"), store)
    result = asyncio.run(run_analysis(run.run_id, store, delay=0))
    html = render_report_html(result.report)

    for section in ("总结判断", "公司盈利模式", "当前估值", "支持证据与反方证据",
                    "多空观点与分歧原因", "什么情况会推翻当前判断", "置信度解释", "数据来源与时间"):
        assert section in html
    assert "示例数据" in html


def test_default_mode_never_calls_real_api():
    client = ArtiClient()
    assert client.mode == "mock"
    with pytest.raises(ArtiNotConfigured):
        asyncio.run(client.fetch("quote", {"symbol": "NVDA"}))


def test_api_key_is_not_written_to_logs(monkeypatch, caplog):
    async def failed_connection(self, url, **kwargs):
        raise httpx.ConnectError("local test failure")
    monkeypatch.setattr(httpx.AsyncClient, "get", failed_connection)
    monkeypatch.setenv("ARTI_ALLOW_LIVE", "true")
    secret = "SUPER_SECRET_DO_NOT_LOG"
    config = replace(
        settings,
        mode="live",
        arti_api_key=secret,
        arti_base_url="http://127.0.0.1:1",
        arti_endpoints={"quote": "/v1/quote"},
        arti_auth_header="Authorization",
        arti_max_retries=0,
        arti_timeout=0.2,
    )
    client = ArtiClient(config)

    with caplog.at_level(logging.DEBUG):
        with pytest.raises(ArtiError):
            asyncio.run(client.fetch("quote", {"symbol": "NVDA"}))

    assert secret not in caplog.text
    assert "<redacted:" in caplog.text


def test_arti_pipeline_uses_live_text_for_every_role(monkeypatch, store):
    monkeypatch.setenv("ARTI_ALLOW_LIVE", "true")
    config = replace(settings, mode="live", arti_api_key="test-credential", arti_endpoints={})
    monkeypatch.setattr(pipeline, "settings", config)
    calls = []

    async def post(self, url, *, headers, json, follow_redirects):
        agent = AGENT_ORDER[len(calls)]
        assert url.endswith("/chat/completions")
        assert headers["Authorization"] == "Bearer test-credential"
        assert json["model"] == "arti-chat"
        assert json["stream"] is False
        prompt = json["messages"][0]["content"]
        assert AGENT_LABELS[agent] in prompt
        calls.append(agent)
        if agent == "final_synthesis":
            assert "基本面分析（模型分析）：研究摘要" in prompt
            content = (
                "**综合判断：** 需求仍有支撑。\n盈利模式：销售算力芯片。\n"
                "估值判断：缺少可比较的价格数据。\n主要下行：需求放缓。\n"
                "推翻条件：主要客户下调资本开支。\n"
                "分歧原因：对需求持续性的判断不同。\n支持证据：fundamental-01、technical-01"
            )
        elif agent in PRIMARY_AGENTS:
            content = (
                "研究摘要\n- 测试要点\n"
                f"证据：支持｜2026-12-01｜测试财报｜芯片销量增长｜https://example.com/{agent}"
            )
        else:
            content = "研究摘要（fundamental-01）"
        return httpx.Response(
            200, json={"choices": [{"message": {"content": content}}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    run = create_run(AnalyzeRequest(symbol="NVDA", as_of="2026-12-03"), store)
    result = asyncio.run(run_analysis(run.run_id, store, delay=0))

    assert calls == AGENT_ORDER
    assert result.status.value == "completed"
    assert result.report.data_mode == "arti"
    assert len({item.id for item in result.report.evidence}) == 3
    assert result.report.summary["evidence_ids"] == ["fundamental-01", "technical-01"]
    assert result.report.summary["three_questions"]["business"] == "销售算力芯片。"
    assert result.report.invalidation_conditions[0].condition == "主要客户下调资本开支。"
    assert result.report.data_sources[0].name == "ARTi · arti-chat"


@pytest.fixture
def simulated_arti(monkeypatch):
    def install(failures, auto_retries=0, bad_references=False):
        monkeypatch.setenv("ARTI_ALLOW_LIVE", "true")
        config = replace(
            settings, mode="live", arti_api_key="test-credential", arti_endpoints={},
            arti_auto_retries=auto_retries,
        )
        monkeypatch.setattr(pipeline, "settings", config)
        monkeypatch.setattr(main, "settings", config)
        calls = []

        async def post(self, url, *, headers, json, follow_redirects):
            prompt = json["messages"][0]["content"]
            agent = next(key for key, label in AGENT_LABELS.items() if f"你是{label}，" in prompt)
            calls.append(agent)
            response_status = failures.get(agent, []).pop(0) if failures.get(agent) else 200
            request = httpx.Request("POST", url)
            if response_status != 200:
                return httpx.Response(response_status, request=request)
            if agent == "final_synthesis":
                refs = "technical-01、invented-99" if bad_references else "fundamental-01、technical-01"
                content = (
                    "综合判断：需求稳健。\n盈利模式：销售芯片。\n估值判断：证据不足。\n"
                    "主要下行：市场收缩。\n推翻条件：订单收缩。\n分歧原因：假设不同。\n支持证据：" + refs
                )
            elif agent in PRIMARY_AGENTS:
                content = (
                    "研究摘要\n- 研究要点\n"
                    f"证据：支持｜2026-12-01｜测试财报｜行业持续增长｜https://example.com/{agent}"
                )
            else:
                content = "研究摘要（technical-01）"
            return httpx.Response(
                200, json={"choices": [{"message": {"content": content}}]}, request=request
            )

        monkeypatch.setattr(httpx.AsyncClient, "post", post)
        return calls
    return install


def _settled_snapshot(client, path):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        state = client.get(path).json()
        if state["status"] in {"completed", "partial", "failed"} and not state["active"]:
            return state
        time.sleep(0.05)
    pytest.fail("Analysis did not settle")


def test_gateway_errors_produce_partial_report_and_recover_without_repeating_successes(simulated_arti):
    calls = simulated_arti({"fundamental": [502], "news": [502]})
    with TestClient(app) as client:
        result = client.post("/api/analyses", json={"symbol": "NVDA", "as_of": "2026-12-03"})
        path = f"/api/analyses/{result.json()['run_id']}"
        state = _settled_snapshot(client, path)
        assert calls == ["fundamental", "news", "technical"]
        assert state["status"] == "partial"
        assert state["report"]["confidence"]["score"] == 0
        assert state["report"]["coverage"]["completed_agents"] == 1
        assert state["report"]["coverage"]["synthesized"] is False
        assert state["agent_outputs"][0]["error_code"] == "upstream"
        assert state["agent_outputs"][-1]["status"] == "skipped"
        assert "部分结果" in client.get(f"{path}/export").text

        assert client.post(f"{path}/agents/fundamental/retry").status_code == 202
        state = _settled_snapshot(client, path)
        assert calls == ["fundamental", "news", "technical", "fundamental"]
        assert state["status"] == "partial"
        assert state["agent_outputs"][0]["attempts"] == 2
        assert client.post(f"{path}/agents/technical/retry").status_code == 409

        assert client.post(f"{path}/resume").status_code == 202
        state = _settled_snapshot(client, path)
        assert state["status"] == "completed"
        assert calls[4:] == ["news", *AGENT_ORDER[3:]]
        assert state["report"]["coverage"]["synthesized"] is True
        assert state["report"]["summary"]["evidence_ids"] == ["fundamental-01", "technical-01"]


def test_only_one_automatic_retry_is_spent_across_the_run(store, simulated_arti):
    calls = simulated_arti({"fundamental": [502, 502], "news": [503]}, auto_retries=1)
    run = create_run(AnalyzeRequest(symbol="NVDA", as_of="2026-12-03"), store)
    result = asyncio.run(run_analysis(run.run_id, store, delay=0))
    assert calls == ["fundamental", "fundamental", "news", "technical"]
    assert result.status.value == "partial"
    assert result.agent_outputs[0].attempts == 2


def test_quota_failure_skips_remaining_requests(store, simulated_arti):
    calls = simulated_arti({"fundamental": [402]}, auto_retries=1)
    run = create_run(AnalyzeRequest(symbol="NVDA", as_of="2026-12-03"), store)
    result = asyncio.run(run_analysis(run.run_id, store, delay=0))
    assert calls == ["fundamental"]
    assert result.status.value == "failed"
    assert result.report is None
    assert result.agent_outputs[0].error_code == "quota"
    assert all(item.status.value == "skipped" for item in result.agent_outputs[1:])


def test_unknown_final_citations_cannot_become_a_conclusion(store, simulated_arti):
    simulated_arti({}, bad_references=True)
    run = create_run(AnalyzeRequest(symbol="NVDA", as_of="2026-12-03"), store)
    result = asyncio.run(run_analysis(run.run_id, store, delay=0))
    assert result.status.value == "partial"
    assert result.agent_outputs[-1].error_code == "evidence"
    assert not result.report.summary.get("evidence_ids")


def test_api_end_to_end_via_http():
    # 必须用上下文管理器，TestClient 才会复用同一个事件循环，后台任务才能继续执行
    with TestClient(app) as client:
        created = client.post("/api/analyses", json={"symbol": "AAPL", "depth": "quick"})
        assert created.status_code == 202
        run_id = created.json()["run_id"]

        snapshot = None
        for _ in range(60):
            snapshot = client.get(f"/api/analyses/{run_id}").json()
            if snapshot["status"] in {"completed", "failed"}:
                break
            time.sleep(0.1)

        assert snapshot["status"] == "completed"

        report_response = client.get(f"/api/analyses/{run_id}/report")
        assert report_response.status_code == 200
        assert report_response.json()["symbol"] == "AAPL"

        export_response = client.get(f"/api/analyses/{run_id}/export")
        assert export_response.status_code == 200
        assert "text/html" in export_response.headers["content-type"]
