"""Concurrency-safe reservation for calls to a model provider."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass


class BudgetExhausted(RuntimeError):
    pass


@dataclass(frozen=True)
class BudgetSnapshot:
    limit: int
    started: int
    succeeded: int
    failed: int
    retries: int


class BudgetManager:
    """Count requests when reserved, including requests that later fail."""

    def __init__(self, limit: int, concurrency: int = 1):
        if limit < 0 or concurrency < 1:
            raise ValueError("Invalid request budget or concurrency")
        self.limit = limit
        self._semaphore = asyncio.Semaphore(concurrency)
        self._lock = asyncio.Lock()
        self._started = 0
        self._succeeded = 0
        self._failed = 0
        self._retries = 0
        self._stopped = False

    async def stop(self) -> None:
        async with self._lock:
            self._stopped = True

    async def snapshot(self) -> BudgetSnapshot:
        async with self._lock:
            return BudgetSnapshot(
                self.limit, self._started, self._succeeded, self._failed, self._retries
            )

    async def call(self, operation, *, retry: bool = False):
        async with self._semaphore:
            async with self._lock:
                if self._stopped or self._started >= self.limit:
                    raise BudgetExhausted("Request budget exhausted or stopped")
                self._started += 1
                self._retries += int(retry)
            try:
                result = await operation()
            except BaseException:
                async with self._lock:
                    self._failed += 1
                raise
            async with self._lock:
                self._succeeded += 1
            return result
