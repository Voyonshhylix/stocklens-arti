"""Single outbound boundary shared by chat and optional market-data calls."""
from __future__ import annotations

import os
from typing import Any

import httpx

from ..app.ledger import default_ledger

live_budget = default_ledger()


class LiveDisabled(RuntimeError):
    pass


def live_allowed() -> bool:
    return os.getenv("ARTI_ALLOW_LIVE", "").strip().lower() == "true"


async def request_json(
    client: httpx.AsyncClient, method: str, url: str, *, session: str, channel: str,
    retry: bool = False, request_id: str | None = None, **kwargs,
) -> dict[str, Any]:
    if not live_allowed():
        raise LiveDisabled("真实 ARTi 请求未启用。")
    if method not in {"GET", "POST"}:
        raise ValueError("Unsupported ARTi request method")

    async def send():
        if not live_allowed():
            raise LiveDisabled("真实 ARTi 请求未启用。")
        response = await (client.get if method == "GET" else client.post)(
            url, follow_redirects=False, **kwargs,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("ARTi response must be a JSON object")
        return payload

    return await live_budget.call(send, session=session, channel=channel, retry=retry, request_id=request_id)
