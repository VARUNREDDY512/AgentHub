import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    llm_provider: str = os.getenv("LLM_PROVIDER", "fake")  # anthropic | fake
    llm_model: str = os.getenv("LLM_MODEL", "claude-sonnet-4-5")
    max_concurrent_agents: int = int(os.getenv("MAX_CONCURRENT_AGENTS", "5"))
    max_agent_steps: int = int(os.getenv("MAX_AGENT_STEPS", "6"))
    llm_cache_ttl: int = int(os.getenv("LLM_CACHE_TTL", "3600"))
    tool_cache_ttl: int = int(os.getenv("TOOL_CACHE_TTL", "300"))
    tool_timeout: float = float(os.getenv("TOOL_TIMEOUT", "8"))
    github_token: str = os.getenv("GITHUB_TOKEN", "")
    tavily_api_key: str = os.getenv("TAVILY_API_KEY", "")


settings = Settings()
