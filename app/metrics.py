"""Lightweight latency tracking so performance numbers are measured, not guessed."""
import time
from collections import defaultdict
from contextlib import contextmanager
from statistics import mean


class Metrics:
    def __init__(self):
        self.tool_ms: dict[str, list[float]] = defaultdict(list)
        self.llm_hit_ms: list[float] = []
        self.llm_miss_ms: list[float] = []

    @contextmanager
    def time_tool(self, name: str):
        t = time.perf_counter()
        try:
            yield
        finally:
            self.tool_ms[name].append((time.perf_counter() - t) * 1000)

    def record_llm(self, hit: bool, ms: float):
        (self.llm_hit_ms if hit else self.llm_miss_ms).append(ms)

    @staticmethod
    def _p95(xs):
        s = sorted(xs)
        return round(s[int(0.95 * (len(s) - 1))], 1) if s else None

    def snapshot(self) -> dict:
        tools = {
            n: {"calls": len(v), "avg_ms": round(mean(v), 1), "p95_ms": self._p95(v)}
            for n, v in self.tool_ms.items()
        }
        all_tool = [x for v in self.tool_ms.values() for x in v]
        return {
            "tools": tools,
            "tool_avg_ms_overall": round(mean(all_tool), 1) if all_tool else None,
            "llm_cache": {
                "hits": len(self.llm_hit_ms),
                "misses": len(self.llm_miss_ms),
                "avg_hit_ms": round(mean(self.llm_hit_ms), 1) if self.llm_hit_ms else None,
                "avg_miss_ms": round(mean(self.llm_miss_ms), 1) if self.llm_miss_ms else None,
            },
        }


metrics = Metrics()
