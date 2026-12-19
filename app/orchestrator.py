"""Orchestration layer: bounded concurrency (default 5 agents), task registry, failure isolation."""
import asyncio
import time
import uuid
from dataclasses import asdict, dataclass, field

from .agents import PROFILES, run_agent


@dataclass
class TaskRecord:
    id: str
    agent: str
    goal: str
    status: str = "queued"  # queued | running | done | failed
    answer: str | None = None
    error: str | None = None
    steps: list = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    duration_ms: float | None = None


class Orchestrator:
    def __init__(self, llm_factory, tools: dict, max_concurrent: int):
        self.llm_factory, self.tools = llm_factory, tools
        self.sem = asyncio.Semaphore(max_concurrent)
        self.max_concurrent = max_concurrent
        self.tasks: dict[str, TaskRecord] = {}
        self._running: set[asyncio.Task] = set()

    def submit(self, agent: str, goal: str) -> TaskRecord:
        if agent not in PROFILES:
            raise KeyError(agent)
        rec = TaskRecord(id=uuid.uuid4().hex[:12], agent=agent, goal=goal)
        self.tasks[rec.id] = rec
        t = asyncio.create_task(self._execute(rec))
        self._running.add(t)
        t.add_done_callback(self._running.discard)
        return rec

    async def _execute(self, rec: TaskRecord) -> None:
        async with self.sem:  # at most N agents run at once; the rest wait as "queued"
            rec.status = "running"
            start = time.perf_counter()
            try:
                res = await run_agent(PROFILES[rec.agent], rec.goal, self.llm_factory, self.tools)
                rec.answer, rec.steps, rec.status = res.answer, res.steps, "done"
            except Exception as exc:  # one agent failing never affects the others
                rec.error, rec.status = f"{type(exc).__name__}: {exc}", "failed"
            rec.duration_ms = round((time.perf_counter() - start) * 1000, 1)

    def stats(self) -> dict:
        by = {}
        for t in self.tasks.values():
            by[t.status] = by.get(t.status, 0) + 1
        return {"max_concurrent": self.max_concurrent, "tasks_by_status": by}

    @staticmethod
    def to_dict(rec: TaskRecord) -> dict:
        return asdict(rec)
