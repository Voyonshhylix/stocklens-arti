from __future__ import annotations

import asyncio
from collections import defaultdict


class EventHub:
    """进程内 SSE 广播。每个 runId 可有多个订阅者。"""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[asyncio.Queue]] = defaultdict(list)
        self._lock = asyncio.Lock()

    async def subscribe(self, run_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=300)
        async with self._lock:
            self._subscribers[run_id].append(queue)
        return queue

    async def unsubscribe(self, run_id: str, queue: asyncio.Queue) -> None:
        async with self._lock:
            queues = self._subscribers.get(run_id, [])
            if queue in queues:
                queues.remove(queue)
            if not queues:
                self._subscribers.pop(run_id, None)

    async def publish(self, run_id: str, event: str, payload: dict) -> None:
        message = {"event": event, "data": payload}
        async with self._lock:
            queues = list(self._subscribers.get(run_id, []))
        for queue in queues:
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                pass


hub = EventHub()
