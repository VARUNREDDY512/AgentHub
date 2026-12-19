"""Agent profiles and the tool-calling loop."""
import time
from dataclasses import dataclass, field

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

from .config import settings
from .llm import CachedLLM


@dataclass(frozen=True)
class AgentProfile:
    name: str
    system_prompt: str
    tool_names: tuple[str, ...]


PROFILES: dict[str, AgentProfile] = {
    "researcher": AgentProfile(
        "researcher",
        "You are a research agent. Use tools to gather facts, then give a concise, sourced answer.",
        ("web_search", "wikipedia_summary"),
    ),
    "github": AgentProfile(
        "github",
        "You are a GitHub analyst. Use GitHub search to find and compare repositories.",
        ("github_search_repos", "web_search"),
    ),
    "general": AgentProfile(
        "general",
        "You are a general-purpose assistant. Use whichever tools help.",
        ("web_search", "wikipedia_summary", "github_search_repos", "get_weather"),
    ),
}


@dataclass
class AgentResult:
    answer: str
    steps: list[dict] = field(default_factory=list)


def _extract_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            p.get("text", "") if isinstance(p, dict) else str(p)
            for p in content
            if not (isinstance(p, dict) and p.get("type") == "thinking")
        ]
        return "\n".join(x for x in parts if x).strip()
    return str(content)


async def run_agent(profile: AgentProfile, goal: str, llm_factory, tools: dict) -> AgentResult:
    my_tools = [tools[n] for n in profile.tool_names]
    llm: CachedLLM = llm_factory(my_tools)
    messages = [SystemMessage(content=profile.system_prompt), HumanMessage(content=goal)]
    steps: list[dict] = []

    for _ in range(settings.max_agent_steps):
        ai = await llm.ainvoke(messages)
        messages.append(ai)
        if not ai.tool_calls:
            return AgentResult(answer=_extract_text(ai.content), steps=steps)
        for call in ai.tool_calls:
            t = time.perf_counter()
            tool = tools.get(call["name"])
            out = await tool.ainvoke(call["args"]) if tool else f"Unknown tool {call['name']}"
            steps.append(
                {
                    "tool": call["name"],
                    "args": call["args"],
                    "latency_ms": round((time.perf_counter() - t) * 1000, 1),
                    "output_preview": str(out)[:200],
                }
            )
            messages.append(
                ToolMessage(content=str(out), tool_call_id=call["id"], name=call["name"])
            )
    return AgentResult(answer="Stopped: max steps reached.", steps=steps)
