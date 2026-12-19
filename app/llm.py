"""LLM access layer with Redis caching of repeated queries."""
import hashlib
import json
import time

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from .cache import Cache
from .config import settings
from .metrics import metrics


class FakeChatModel:
    """Deterministic offline model: calls one tool, then answers. For tests/demos."""

    def __init__(self, delay: float = 0.0):
        self.delay = delay

    def bind_tools(self, tools):
        return self

    async def ainvoke(self, messages):
        import asyncio

        await asyncio.sleep(self.delay)  # simulate model latency
        if not any(isinstance(m, ToolMessage) for m in messages):
            return AIMessage(
                content="",
                tool_calls=[{"name": "wikipedia_summary", "args": {"title": "Redis"}, "id": "call_1"}],
            )
        return AIMessage(content="Final answer synthesised from tool results (fake model).")


def build_model(tools):
    if settings.llm_provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(model=settings.llm_model, temperature=0, max_tokens=1024).bind_tools(tools)
    if settings.llm_provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=settings.llm_model, temperature=0, max_output_tokens=1024
        ).bind_tools(tools)
    return FakeChatModel(delay=2.0).bind_tools(tools)


def _key(model_id: str, messages: list[BaseMessage]) -> str:
    payload = [
        {"t": m.type, "c": m.content, "tc": getattr(m, "tool_calls", None)} for m in messages
    ]
    blob = json.dumps([model_id, payload], sort_keys=True, default=str)
    return "llm:" + hashlib.sha256(blob.encode()).hexdigest()


class CachedLLM:
    """Wraps a chat model; identical message histories are served from cache."""

    def __init__(self, model, cache: Cache, model_id: str):
        self.model, self.cache, self.model_id = model, cache, model_id

    async def ainvoke(self, messages: list[BaseMessage]) -> AIMessage:
        t = time.perf_counter()
        key = _key(self.model_id, messages)
        cached = await self.cache.get(key)
        if cached:
            msg = AIMessage(
                content=cached["content"],
                tool_calls=cached["tool_calls"],
                additional_kwargs=cached.get("additional_kwargs", {}),
                response_metadata=cached.get("response_metadata", {}),
            )
            metrics.record_llm(True, (time.perf_counter() - t) * 1000)
            return msg
        msg = await self.model.ainvoke(messages)
        await self.cache.set(
            key,
            {
                "content": msg.content,
                "tool_calls": msg.tool_calls,
                "additional_kwargs": msg.additional_kwargs,
                "response_metadata": msg.response_metadata,
            },
            settings.llm_cache_ttl,
        )
        metrics.record_llm(False, (time.perf_counter() - t) * 1000)
        return msg
