"""Four external APIs exposed as LangChain tools: GitHub, web search, Wikipedia, Open-Meteo."""
import hashlib
import json

import httpx
from langchain_core.tools import StructuredTool

from ..cache import Cache
from ..config import settings
from ..metrics import metrics

HEADERS = {"User-Agent": "AgentHub/1.0"}


def build_tools(cache: Cache, client: httpx.AsyncClient) -> dict[str, StructuredTool]:
    def wrap(name: str, fn):
        """Adds timing, short-TTL caching, timeout and error containment to every tool."""

        async def runner(**kwargs) -> str:
            key = "tool:" + hashlib.sha256(f"{name}{json.dumps(kwargs, sort_keys=True)}".encode()).hexdigest()
            with metrics.time_tool(name):
                hit = await cache.get(key)
                if hit is not None:
                    return hit
                try:
                    result = await fn(**kwargs)
                except Exception as exc:  # never crash the agent loop
                    return f"TOOL_ERROR({name}): {type(exc).__name__}: {exc}"
                await cache.set(key, result, settings.tool_cache_ttl)
                return result

        return runner

    # ---- 1. GitHub -------------------------------------------------------
    async def github_search_repos(query: str, limit: int = 5) -> str:
        h = dict(HEADERS, Accept="application/vnd.github+json")
        if settings.github_token:
            h["Authorization"] = f"Bearer {settings.github_token}"
        r = await client.get(
            "https://api.github.com/search/repositories",
            params={"q": query, "per_page": limit, "sort": "stars"},
            headers=h,
        )
        r.raise_for_status()
        items = r.json().get("items", [])
        return "\n".join(
            f"{i['full_name']} ★{i['stargazers_count']} - {i.get('description') or ''} ({i['html_url']})"
            for i in items
        ) or "No repositories found."

    # ---- 2. Web search (Tavily if key set, else DuckDuckGo instant answers) --
    async def web_search(query: str) -> str:
        if settings.tavily_api_key:
            r = await client.post(
                "https://api.tavily.com/search",
                json={"api_key": settings.tavily_api_key, "query": query, "max_results": 5},
            )
            r.raise_for_status()
            return "\n".join(f"{x['title']}: {x['content'][:300]} ({x['url']})" for x in r.json()["results"])
        r = await client.get(
            "https://api.duckduckgo.com/",
            params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1},
            headers=HEADERS,
        )
        r.raise_for_status()
        d = r.json()
        out = [d.get("AbstractText", "")] + [t.get("Text", "") for t in d.get("RelatedTopics", [])[:5] if "Text" in t]
        return "\n".join(x for x in out if x) or "No results."

    # ---- 3. Wikipedia ----------------------------------------------------
    async def wikipedia_summary(title: str) -> str:
        r = await client.get(
            f"https://en.wikipedia.org/api/rest_v1/page/summary/{title.replace(' ', '_')}",
            headers=HEADERS,
        )
        r.raise_for_status()
        return r.json().get("extract", "No summary.")

    # ---- 4. Weather (Open-Meteo, no key) ---------------------------------
    async def get_weather(city: str) -> str:
        g = await client.get(
            "https://geocoding-api.open-meteo.com/v1/search", params={"name": city, "count": 1}
        )
        g.raise_for_status()
        res = g.json().get("results")
        if not res:
            return f"City '{city}' not found."
        loc = res[0]
        w = await client.get(
            "https://api.open-meteo.com/v1/forecast",
            params={"latitude": loc["latitude"], "longitude": loc["longitude"], "current_weather": True},
        )
        w.raise_for_status()
        c = w.json()["current_weather"]
        return f"{loc['name']}: {c['temperature']}°C, wind {c['windspeed']} km/h"

    specs = [
        ("github_search_repos", github_search_repos, "Search GitHub repositories by keyword."),
        ("web_search", web_search, "Search the web for current information."),
        ("wikipedia_summary", wikipedia_summary, "Get the Wikipedia summary of a topic title."),
        ("get_weather", get_weather, "Get current weather for a city name."),
    ]
    tools = {}
    for name, fn, desc in specs:
        tools[name] = StructuredTool.from_function(
            coroutine=wrap(name, fn), name=name, description=desc, args_schema=_schema(fn)
        )
    return tools


def _schema(fn):
    """Build a pydantic schema from the function signature."""
    import inspect

    from pydantic import create_model

    fields = {}
    for p in inspect.signature(fn).parameters.values():
        default = ... if p.default is inspect.Parameter.empty else p.default
        fields[p.name] = (p.annotation, default)
    return create_model(f"{fn.__name__}_args", **fields)
