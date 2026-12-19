from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .agents import PROFILES
from .cache import Cache
from .config import settings
from .llm import CachedLLM, build_model
from .metrics import metrics
from .orchestrator import Orchestrator
from .tools.registry import build_tools


class TaskIn(BaseModel):
    goal: str = Field(min_length=3)
    agent: str = "general"


class BatchIn(BaseModel):
    tasks: list[TaskIn] = Field(min_length=1, max_length=50)


@asynccontextmanager
async def lifespan(app: FastAPI):
    cache = Cache(settings.redis_url)
    await cache.connect()
    client = httpx.AsyncClient(timeout=settings.tool_timeout, limits=httpx.Limits(max_connections=50))
    tools = build_tools(cache, client)
    model_id = f"{settings.llm_provider}:{settings.llm_model}"

    def llm_factory(agent_tools):
        return CachedLLM(build_model(agent_tools), cache, model_id)

    app.state.cache = cache
    app.state.orch = Orchestrator(llm_factory, tools, settings.max_concurrent_agents)
    yield
    await client.aclose()
    await cache.close()


app = FastAPI(title="AgentHub", version="1.0.0", lifespan=lifespan)


@app.get("/health")
async def health():
    return {"status": "ok", "cache_backend": app.state.cache.backend, "llm": settings.llm_provider}


@app.get("/agents")
async def agents():
    return {k: {"tools": v.tool_names} for k, v in PROFILES.items()}


@app.post("/tasks", status_code=202)
async def create_task(body: TaskIn):
    try:
        rec = app.state.orch.submit(body.agent, body.goal)
    except KeyError:
        raise HTTPException(400, f"Unknown agent '{body.agent}'. Options: {list(PROFILES)}")
    return {"id": rec.id, "status": rec.status}


@app.post("/tasks/batch", status_code=202)
async def create_batch(body: BatchIn):
    out = []
    for t in body.tasks:
        try:
            rec = app.state.orch.submit(t.agent, t.goal)
            out.append({"id": rec.id, "status": rec.status})
        except KeyError:
            out.append({"error": f"unknown agent '{t.agent}'"})
    return {"tasks": out}


@app.get("/tasks")
async def list_tasks():
    return [app.state.orch.to_dict(t) for t in app.state.orch.tasks.values()]


@app.get("/tasks/{task_id}")
async def get_task(task_id: str):
    rec = app.state.orch.tasks.get(task_id)
    if not rec:
        raise HTTPException(404, "Task not found")
    return app.state.orch.to_dict(rec)


@app.get("/metrics")
async def get_metrics():
    return {**metrics.snapshot(), "orchestrator": app.state.orch.stats()}
