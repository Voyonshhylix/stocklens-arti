"""Durable, conservative request accounting shared by every ARTI HTTP caller."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from .budget import BudgetExhausted, BudgetSnapshot
from .config import ROOT, _env_int, validate_run_id


class DuplicateRequest(BudgetExhausted):
    pass


class RequestLedger:
    def __init__(self, path: Path, global_limit: int, session_limit: int):
        self.path = path
        self.global_default = global_limit
        self.session_default = session_limit
        self.concurrency = asyncio.Semaphore(2)

    @contextmanager
    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def initialize(self):
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS limits (
                    scope TEXT PRIMARY KEY, ceiling INTEGER NOT NULL CHECK (ceiling >= 0)
                );
                CREATE TABLE IF NOT EXISTS attempts (
                    id TEXT PRIMARY KEY, session TEXT NOT NULL, channel TEXT NOT NULL,
                    retry INTEGER NOT NULL, state TEXT NOT NULL,
                    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, ended_at TEXT,
                    outcome TEXT
                );
                CREATE INDEX IF NOT EXISTS attempts_session ON attempts(session);
                CREATE TABLE IF NOT EXISTS adjustments (
                    scope TEXT NOT NULL, before_limit INTEGER NOT NULL, after_limit INTEGER NOT NULL,
                    changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
            """)
            db.executemany("INSERT OR IGNORE INTO limits VALUES (?, ?)", (
                ("global", self.global_default), ("default", self.session_default),
            ))

    @staticmethod
    def _limit(db, session: str | None) -> int:
        if session is None:
            return db.execute("SELECT ceiling FROM limits WHERE scope = 'global'").fetchone()[0]
        return db.execute(
            "SELECT ceiling FROM limits WHERE scope IN (?, 'default') ORDER BY scope = 'default'",
            (f"session:{session}",),
        ).fetchone()[0]

    @staticmethod
    def _attempts(db, session: str | None):
        sql = """SELECT COUNT(*) AS started, COALESCE(SUM(state = 'succeeded'), 0) AS succeeded,
                 COALESCE(SUM(state = 'failed'), 0) AS failed, COALESCE(SUM(retry), 0) AS retries
                 FROM attempts"""
        return db.execute(sql if session is None else sql + " WHERE session = ?",
                          () if session is None else (session,)).fetchone()

    def reserve(self, session: str, channel: str, *, retry: bool = False, request_id: str | None = None) -> str:
        if not validate_run_id(session):
            raise ValueError("Invalid request session ID")
        self.initialize()
        request_id = request_id or uuid4().hex
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM attempts WHERE id = ?", (request_id,)).fetchone():
                raise DuplicateRequest("Duplicate ARTI request ID")
            for scope in (None, session):
                if self._attempts(db, scope)["started"] >= self._limit(db, scope):
                    raise BudgetExhausted("Global or session request budget exhausted")
            db.execute("INSERT INTO attempts (id, session, channel, retry, state) VALUES (?, ?, ?, ?, 'started')",
                       (request_id, session, channel, int(retry)))
            # Pin the per-session limit on its first reservation.
            db.execute("INSERT OR IGNORE INTO limits VALUES (?, ?)", (f"session:{session}", self._limit(db, session)))
        return request_id

    def finish(self, request_id: str, succeeded: bool, outcome: str):
        with self.connect() as db:
            db.execute(
                """UPDATE attempts SET state = ?, outcome = ?, ended_at = CURRENT_TIMESTAMP
                   WHERE id = ? AND state = 'started'""",
                ("succeeded" if succeeded else "failed", outcome, request_id),
            )

    async def snapshot(self, session: str | None = None) -> BudgetSnapshot:
        self.initialize()
        with self.connect() as db:
            db.execute("BEGIN")
            return BudgetSnapshot(self._limit(db, session), **dict(self._attempts(db, session)))

    async def call(self, operation, *, session: str, channel: str, retry: bool = False, request_id: str | None = None):
        async with self.concurrency:
            attempt = self.reserve(session, channel, retry=retry, request_id=request_id)
            try:
                result = await operation()
            except BaseException as exc:
                # Record exception type or HTTP status only. No URL, body, prompts or headers.
                status = getattr(getattr(exc, "response", None), "status_code", None)
                self.finish(attempt, False, f"HTTP {status}" if status else type(exc).__name__)
                raise
            self.finish(attempt, True, "HTTP JSON")
            return result

    def set_limit(self, ceiling: int, *, session: str | None = None, confirmed: bool = False):
        if not confirmed:
            raise PermissionError("Explicit budget adjustment confirmation is required")
        if ceiling < 0 or (session is not None and not validate_run_id(session)):
            raise ValueError("Invalid budget scope or limit")
        self.initialize()
        scope = "global" if session is None else f"session:{session}"
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            before = self._limit(db, session)
            db.execute("INSERT INTO limits VALUES (?, ?) ON CONFLICT(scope) DO UPDATE SET ceiling=excluded.ceiling",
                       (scope, ceiling))
            db.execute("INSERT INTO adjustments (scope, before_limit, after_limit) VALUES (?, ?, ?)",
                       (scope, before, ceiling))

    def history(self, session: str | None = None) -> list[dict]:
        self.initialize()
        with self.connect() as db:
            query = "SELECT * FROM attempts"
            args = ()
            if session is not None:
                query += " WHERE session = ?"
                args = (session,)
            return [dict(row) for row in db.execute(query + " ORDER BY rowid", args)]


def default_ledger() -> RequestLedger:
    path = Path(os.environ.get("ARTI_BUDGET_DB") or ROOT / "artifacts" / "arti-budget.sqlite3")
    if not path.is_absolute():
        path = ROOT / path
    return RequestLedger(path, max(0, _env_int("ARTI_REQUEST_LIMIT", 24)), max(0, _env_int("ARTI_SESSION_REQUEST_LIMIT", 12)))


def main():
    parser = argparse.ArgumentParser(description="Inspect or explicitly adjust the local ARTI request ledger.")
    parser.add_argument("--session", help="Group ID or classic analysis ID")
    parser.add_argument("--set-limit", type=int)
    parser.add_argument("--confirm-budget-change", action="store_true")
    parser.add_argument("--history", action="store_true")
    args = parser.parse_args()
    ledger = default_ledger()
    if args.set_limit is not None:
        if not args.confirm_budget_change:
            parser.error("--set-limit requires --confirm-budget-change")
        ledger.set_limit(args.set_limit, session=args.session, confirmed=True)
    output = ledger.history(args.session) if args.history else asdict(asyncio.run(ledger.snapshot(args.session)))
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
