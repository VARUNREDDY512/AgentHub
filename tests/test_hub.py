import asyncio
import time

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


async def wait_done(c, ids, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        rs = [(await c.get(f"/tasks/{i}")).json() for i in ids]
        if all(r["status"] in ("done", "failed") for r in rs):
            return rs
        await asyncio.sleep(0.2)
    raise TimeoutError


@pytest.mark.asyncio
async def test_concurrency_cap_and_cache():
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
            # 10 tasks, cap of 5 => peak of 5 running at once
            r = await c.post("/tasks/batch", json={"tasks": [{"goal": f"goal {i}", "agent": "researcher"} for i in range(10)]})
            ids = [t["id"] for t in r.json()["tasks"]]
            peak = 0
            for _ in range(10):
                running = sum(1 for t in app.state.orch.tasks.values() if t.status == "running")
                peak = max(peak, running)
                await asyncio.sleep(0.1)
            assert peak <= 5
            await wait_done(c, ids)

            # identical goal again => LLM answered from cache
            r = await c.post("/tasks", json={"goal": "goal 0", "agent": "researcher"})
            (res,) = await wait_done(c, [r.json()["id"]])
            assert res["status"] == "done"
            m = (await c.get("/metrics")).json()
            assert m["llm_cache"]["hits"] >= 2
            print(m)
