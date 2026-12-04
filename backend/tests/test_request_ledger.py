import asyncio
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.app.budget import BudgetExhausted
from backend.app.ledger import DuplicateRequest, RequestLedger


def test_process_exit_holds_reservation_and_reopening_keeps_saved_limits(tmp_path):
    db = tmp_path / "ledger.db"
    code = """
import os
import sys
from pathlib import Path
from backend.app.ledger import RequestLedger
ledger = RequestLedger(Path(sys.argv[1]), 1, 1)
ledger.reserve('alpha', 'group:risk', request_id='crash')
os._exit(17)
"""
    result = subprocess.run([sys.executable, "-c", code, str(db)], check=False)
    assert result.returncode == 17
    reopened = RequestLedger(db, 100, 100)
    assert reopened.history()[0]["state"] == "started"
    assert asyncio.run(reopened.snapshot()).limit == 1
    with pytest.raises(BudgetExhausted):
        reopened.reserve("new-group", "group:news")


def test_atomic_ceiling_across_independent_instances(tmp_path):
    path = tmp_path / "shared.db"
    RequestLedger(path, 7, 3).initialize()

    def reserve(index):
        try:
            bucket = f"session-{index % 4}"
            RequestLedger(path, 7, 3).reserve(bucket, "group:fundamental")
            return bucket
        except BudgetExhausted:
            return None

    with ThreadPoolExecutor(max_workers=12) as pool:
        granted = [item for item in pool.map(reserve, range(40)) if item]
    assert len(granted) == 7
    assert all(granted.count(bucket) <= 3 for bucket in granted)


def test_session_limit_explicit_adjustment_and_duplicate_are_atomic(tmp_path):
    ledger = RequestLedger(tmp_path / "budget.db", 5, 1)
    ledger.reserve("one", "classic:news", request_id="original")
    with pytest.raises(DuplicateRequest):
        ledger.reserve("another", "group:risk", request_id="original")
    with pytest.raises(BudgetExhausted):
        ledger.reserve("one", "market:quote", retry=True)
    with pytest.raises(PermissionError):
        ledger.set_limit(2, session="one")
    ledger.set_limit(2, session="one", confirmed=True)
    ledger.reserve("one", "market:quote", retry=True)
    ledger.reserve("two", "group:news")
    assert asyncio.run(ledger.snapshot("one")).started == 2
    assert asyncio.run(ledger.snapshot()).started == 3


def test_cancelled_requests_are_durable_failures(tmp_path):
    async def scenario():
        ledger = RequestLedger(tmp_path / "budget.db", 1, 1)
        entered = asyncio.Event()

        async def dispatch():
            entered.set()
            await asyncio.Event().wait()

        call = asyncio.create_task(ledger.call(dispatch, session="alpha", channel="group:risk"))
        await entered.wait()
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call
        reopened = RequestLedger(ledger.path, 10, 10)
        assert (await reopened.snapshot()).failed == 1
        assert reopened.history()[0]["outcome"] == "CancelledError"

    asyncio.run(scenario())
