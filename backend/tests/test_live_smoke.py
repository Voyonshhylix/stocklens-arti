import asyncio
from dataclasses import replace

import httpx

from backend.app import main
from backend.app.config import settings
from backend.app.ledger import RequestLedger
from backend.app.storage import JsonStore
from backend.argi import transport
from backend.group import api, providers
from examples.live_arti_smoke import run_smoke


def test_live_smoke_success_path_with_local_http_fixture(monkeypatch, tmp_path):
    config = replace(settings, mode="live", arti_api_key="fixture-token")
    ledger = RequestLedger(tmp_path / "budget.sqlite3", global_limit=5, session_limit=5)
    monkeypatch.setenv("ARTI_ALLOW_LIVE", "true")
    monkeypatch.setattr(main, "store", JsonStore(tmp_path))
    monkeypatch.setattr(api, "settings", config)
    monkeypatch.setattr(providers, "settings", config)
    monkeypatch.setattr(transport, "live_budget", ledger)
    calls = []

    async def fake(self, url, **kwargs):
        calls.append(kwargs["json"])
        assert (await ledger.snapshot()).started == 1
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "choices": [{"message": {"content": '{"summary":"营业利润率衡量营业利润占营业收入的比例。"}'}}],
        })

    monkeypatch.setattr(httpx.AsyncClient, "post", _post_for_model_only(fake))
    result = asyncio.run(run_smoke(main.app, ledger))
    assert result["passed"] and result["requests_reserved"] == len(calls) == 1
    assert result["report_version"] == 1 and result["report_partial"]
    assert asyncio.run(ledger.snapshot()).limit == 5
    assert asyncio.run(ledger.snapshot(result["group_id"])).limit == 1


def _post_for_model_only(fake):
    original_post = httpx.AsyncClient.post

    async def post(self, url, **kwargs):
        if url.startswith("/api/"):
            return await original_post(self, url, **kwargs)
        return await fake(self, url, **kwargs)

    return post
