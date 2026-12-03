import asyncio

from backend.app.budget import BudgetExhausted, BudgetManager


def test_concurrent_calls_cannot_exceed_limit():
    async def scenario():
        budget = BudgetManager(limit=3, concurrency=10)
        started = 0

        async def request():
            nonlocal started
            started += 1
            await asyncio.sleep(0.01)
            return "ok"

        results = await asyncio.gather(
            *(budget.call(request) for _ in range(12)), return_exceptions=True
        )
        assert started == 3
        assert sum(isinstance(item, BudgetExhausted) for item in results) == 9
        assert (await budget.snapshot()).succeeded == 3

    asyncio.run(scenario())


def test_failure_and_stop_consume_no_extra_requests():
    async def scenario():
        budget = BudgetManager(limit=2)

        async def fail():
            raise TimeoutError()

        try:
            await budget.call(fail, retry=True)
        except TimeoutError:
            pass
        await budget.stop()
        try:
            await budget.call(fail)
        except BudgetExhausted:
            pass
        snapshot = await budget.snapshot()
        assert (snapshot.started, snapshot.failed, snapshot.retries) == (1, 1, 1)

    asyncio.run(scenario())
