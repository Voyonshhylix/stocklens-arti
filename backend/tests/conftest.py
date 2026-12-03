import httpx
import pytest


@pytest.fixture(autouse=True)
def forbid_outbound_http(monkeypatch):
    async def blocked(*args, **kwargs):
        pytest.fail("Tests must not dispatch outbound HTTP")

    initialize = httpx.AsyncClient.__init__

    def offline_client(self, *args, **kwargs):
        # Bypass platform trust-store and proxy discovery for in-process fixtures.
        if kwargs.get("transport") is None:
            kwargs["transport"] = httpx.MockTransport(blocked)
        kwargs["trust_env"] = False
        initialize(self, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "__init__", offline_client)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", blocked)
