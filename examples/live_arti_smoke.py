"""Opt-in single-request smoke test for the real group-chat provider."""

from __future__ import annotations

import argparse
import asyncio
import json
import os

import httpx

QUESTION = (
    "@基本面专家 本次仅验证接口连通性。请用一句中文解释营业利润率的含义，"
    "按要求返回 JSON，省略行情、数字、证据和委派。"
)


async def run_smoke(app, ledger) -> dict:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://stocklens.local") as client:
        created = await client.post("/api/groups", json={"mode": "live"})
        created.raise_for_status()
        group_id = created.json()["id"]
        session_url = f"/api/groups/{group_id}"

        # Use the deployment's real global ledger. Only cap this new session.
        ledger.set_limit(1, session=group_id, confirmed=True)
        started = await client.post(f"{session_url}/messages", json={"text": QUESTION})
        started.raise_for_status()

        deadline = asyncio.get_running_loop().time() + 80
        while True:
            response = await client.get(session_url)
            response.raise_for_status()
            state = response.json()
            if not state["active"]:
                break
            if asyncio.get_running_loop().time() >= deadline:
                break
            await asyncio.sleep(0.35)

    rows = ledger.history(group_id)
    tasks = state["tasks"]
    report = state["report"]
    task_done = len(tasks) == 1 and tasks[0]["agent"] == "fundamental" and tasks[0]["status"] == "done"
    passed = task_done and report is not None and len(rows) == 1 and rows[0]["state"] == "succeeded"
    return {
        "passed": passed,
        "group_id": group_id,
        "requests_reserved": len(rows),
        "request": rows[0] if rows else None,
        "task_status": tasks[0]["status"] if tasks else None,
        "report_version": report["version"] if report else None,
        "report_partial": report["partial"] if report else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute-live", action="store_true", help="Authorize at most one real ARTI request")
    args = parser.parse_args()
    if not args.execute_live:
        parser.error("One real ARTI request requires --execute-live")

    # Set before importing settings. Changes apply to this process only.
    os.environ["STOCKLENS_MODE"] = "live"
    os.environ["ARTI_ALLOW_LIVE"] = "true"
    from backend.app.config import settings

    if not settings.arti_api_key:
        print(json.dumps({"passed": False, "requests_reserved": 0, "reason": "ARTI_API_KEY missing"}))
        return 1

    from backend.app.main import app
    from backend.argi.transport import live_budget

    try:
        result = asyncio.run(run_smoke(app, live_budget))
    except httpx.HTTPStatusError as exc:
        print(json.dumps({"passed": False, "local_api_status": exc.response.status_code}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
