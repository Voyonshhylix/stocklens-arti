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


@pytest.fixture
def store(tmp_path):
    return JsonStore(tmp_path)


@pytest.fixture(autouse=True)
def offline_settings(monkeypatch, store):
    config = replace(settings, mode="mock", arti_api_key="")
    monkeypatch.setattr(main, "settings", config)
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(pipeline, "settings", config)
    monkeypatch.setattr(market_client, "settings", config)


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


def test_api_key_is_not_written_to_logs(caplog):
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
    config = replace(settings, mode="live", arti_api_key="test-credential", arti_endpoints={})
    monkeypatch.setattr(pipeline, "settings", config)
    calls = []

    async def post(self, url, *, headers, json):
        agent = AGENT_ORDER[len(calls)]
        assert url.endswith("/chat/completions")
        assert headers["Authorization"] == "Bearer test-credential"
        assert json["model"] == "arti-chat"
        assert json["stream"] is False
        prompt = json["messages"][0]["content"]
        assert AGENT_LABELS[agent] in prompt
        calls.append(agent)
        if agent == "final_synthesis":
            assert "基本面分析：研究摘要" in prompt
            content = (
                "**综合判断：** 需求仍有支撑。\n盈利模式：销售算力芯片。\n"
                "估值判断：缺少可比较的价格数据。\n主要下行：需求放缓。\n"
                "推翻条件：主要客户下调资本开支。\n"
                "分歧原因：对需求持续性的判断不同。\n置信度：中，估值信息有限。"
            )
        else:
            content = (
                "研究摘要\n- 测试要点\n"
                "证据：支持｜2026-12-01｜测试财报｜芯片销量增长｜https://example.com/report"
            )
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
    assert len({item.id for item in result.report.evidence}) == 6
    assert result.report.summary["three_questions"]["business"] == "销售算力芯片。"
    assert result.report.invalidation_conditions[0].condition == "主要客户下调资本开支。"
    assert result.report.data_sources[0].name == "ARTi · arti-chat"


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
