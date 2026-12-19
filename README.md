# AgentHub

![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![LangChain](https://img.shields.io/badge/LangChain-1.x-1C3C3C?style=for-the-badge&logo=langchain&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-7%20Alpine-DC382D?style=for-the-badge&logo=redis&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=for-the-badge&logo=docker&logoColor=white)
![Concurrency](https://img.shields.io/badge/Max%20Agents-5%20Concurrent-8250df?style=for-the-badge)

A modular, **async multi-agent AI orchestration platform** engineered in **494 non-blank LOC across 11 Python files** (`FastAPI`, `LangChain`, `Redis`, `httpx`, and `Docker Compose`). Supports bounded concurrency, fault-isolated tool execution across **4 external APIs**, two-tier SHA-256 caching with automatic in-memory fallback, and live latency telemetry via `GET /metrics`.

---

## Quantitative Highlights & Benchmarks

> Measured locally on Windows / Docker Desktop (`python:3.12-slim`, `redis:7-alpine`, `LLM_PROVIDER=gemini`, `LLM_MODEL=gemini-3.5-flash-lite`, Tavily + GitHub token enabled).

| Dimension | Measured / Verified Metric | Engineering Context |
| :--- | :--- | :--- |
| **Bounded Agent Concurrency** | **5 concurrent agents** (`max_concurrent: 5`) | Enforced via `asyncio.Semaphore`; 6-task batch verified as `running: 5, queued: 1` |
| **LLM Cache Latency (Redis)** | **965.6 ms** miss avg → **0.5 ms** hit avg | Real Gemini `gemini-3.5-flash-lite` (`8` misses, `3` hits) · SHA-256 keyed · `3600 s` TTL |
| **Overall Tool-Call Latency** | **265.1 ms** avg overall | Mix of Redis-cached hits (`0.3–0.4 ms`) and live API calls (`337–506 ms`) |
| **External Tool Breakdown** | `get_weather`: **0.3 ms** · `wikipedia_summary`: **0.4 ms** · `github_search_repos`: **337.2 ms** · `web_search`: **505.9 ms** | Cold `get_weather` was `1,975.3 ms`; cold `wikipedia_summary` was `373.6 ms` (Redis TTL `300 s`) |
| **Offline Smoke Test (`pytest`)** | **1 / 1 passed** (`13.74 s`) | `LLM_PROVIDER=fake` (`2,014.0 ms` miss → `1.9 ms` hit, peak `<= 5` concurrent) |
| **Batch & Connection Limits** | **1–50** tasks/batch · **50** max HTTP connections | Pydantic-validated `POST /tasks/batch` + shared `httpx.AsyncClient` pool |
| **Safety & Resilience Bounds** | **6** max agent steps · **8 s** tool timeout · **1.5 s** Redis connect timeout | Automatic in-memory fallback when Redis is unavailable |
| **Codebase Footprint** | **494 LOC** across **11** Python files | `app/`: `460` LOC (`10` files) · `tests/`: `34` LOC (`1` file) |

---

## Architecture

```mermaid
flowchart TD
    Client["Client / Swagger UI (/docs)"]

    subgraph API["1. API Layer (app/main.py — FastAPI port 8000)"]
        Endpoints["REST Endpoints: /tasks, /tasks/batch, /tasks/{id}, /agents, /health, /metrics"]
        Pool["Shared httpx.AsyncClient (max_connections=50, timeout=8s)"]
    end

    subgraph Orch["2. Orchestration Layer (app/orchestrator.py)"]
        Sem["asyncio.Semaphore(MAX_CONCURRENT_AGENTS=5)"]
        Reg["In-Memory TaskRecord Registry (queued | running | done | failed)"]
        Iso["Per-Task Failure Isolation (try/except)"]
        Sem --> Iso
        Iso --> Reg
    end

    subgraph Agents["3. Agent Runtime (app/agents.py)"]
        P1["researcher: web_search, wikipedia_summary"]
        P2["github: github_search_repos, web_search"]
        P3["general: all 4 tools"]
        Loop["Bounded Tool-Calling Loop (MAX_AGENT_STEPS=6)"]
        P1 --> Loop
        P2 --> Loop
        P3 --> Loop
    end

    subgraph LLM["4. LLM & Caching Layer (app/llm.py, app/cache.py)"]
        Cached["CachedLLM (SHA-256 of model + full message history, TTL=3600s)"]
        Prov["Providers: gemini | anthropic | fake"]
        Redis[("Redis 7 (6379) — Automatic In-Memory Fallback (1.5s timeout)")]
        Cached --> Redis
        Cached --> Prov
    end

    subgraph Tools["5. External Tool Registry (app/tools/registry.py, TTL=300s)"]
        T1["github_search_repos (GitHub REST API)"]
        T2["web_search (Tavily API / DuckDuckGo fallback)"]
        T3["wikipedia_summary (Wikipedia REST v1)"]
        T4["get_weather (Open-Meteo Geocoding + Forecast)"]
    end

    Metrics["Metrics Collector (app/metrics.py): Tool avg/p95, LLM hit/miss"]

    Client --> Endpoints
    Endpoints --> Sem
    Iso --> Loop
    Loop --> Cached
    Loop --> Tools
    Tools --> Redis
    Tools --> Pool
    Cached --> Metrics
    Tools --> Metrics
```

---

## Domain Ontology

```text
AgentHub/
├── Orchestrator (max_concurrent: 5, sem: asyncio.Semaphore)
│   └── TaskRecord (id, agent, goal, status: queued|running|done|failed, answer, error, steps[], duration_ms)
│       ├── assigned to ──► AgentProfile (name, system_prompt, tool_names[])
│       │   ├── researcher (web_search, wikipedia_summary)
│       │   ├── github (github_search_repos, web_search)
│       │   └── general (web_search, wikipedia_summary, github_search_repos, get_weather)
│       ├── executes * ──► CachedLLM (model_id, messages[])
│       │   ├── keyed in ──► Cache [Redis / memory] ("llm:<sha256>", TTL 3600s, preserves thought signatures)
│       │   └── backed by ──► Provider (gemini | anthropic | fake)
│       └── calls * ──► StructuredTool (wrapped with timing, timeout=8s, error containment)
│           └── keyed in ──► Cache [Redis / memory] ("tool:<sha256>", TTL 300s)
│
└── Metrics (singleton)
    ├── tool_ms[tool_name] ──► avg_ms, p95_ms, calls
    ├── llm_hit_ms / llm_miss_ms ──► hits, misses, avg_hit_ms, avg_miss_ms
    └── orchestrator.stats() ──► max_concurrent, tasks_by_status
```

---

## Key Capabilities

### 1. Bounded Concurrency & Fault Isolation (`app/orchestrator.py`)
* **Controlled Parallelism:** Caps active agent executions with `asyncio.Semaphore(MAX_CONCURRENT_AGENTS)` (default `5`). Overflow submissions stay `queued` instead of overwhelming upstream APIs.
* **Batch Submission:** `POST /tasks/batch` accepts `1–50` tasks in a single request and returns immediately with `202 Accepted` and assigned task IDs.
* **Failure Containment:** Each task runs inside an isolated `try/except` block; an upstream 4xx/5xx or timeout records `error` on that `TaskRecord` without disrupting any other agent.

### 2. Multi-Provider LLM Access & Two-Tier Redis Caching (`app/llm.py`, `app/cache.py`)
* **Swappable Providers:** Switch between **Gemini** (`ChatGoogleGenerativeAI`), **Anthropic** (`ChatAnthropic`), or offline **`FakeChatModel`** via `LLM_PROVIDER` in `.env`.
* **Two Separate SHA-256 Caches:**
  * **LLM Cache (`llm:<sha256>`):** Hashes `(model_id, full message history)` with a `3600 s` TTL. Preserves `additional_kwargs` and `response_metadata` so Gemini multi-turn tool signatures replay cleanly.
  * **Tool Cache (`tool:<sha256>`):** Hashes `(tool_name, sorted args)` with a `300 s` TTL to avoid redundant external HTTP requests.
* **Graceful Degradation:** Connects to Redis with a `1.5 s` timeout; if Redis is unavailable, automatically falls back to an in-memory TTL store.

### 3. Standardized Tool Wrapping & Live Telemetry (`app/tools/registry.py`, `app/metrics.py`)
* **4 External APIs as LangChain `StructuredTool`s:** Auto-generates Pydantic argument schemas from Python function signatures.
* **Defensive Tool Execution:** Every tool shares a single pooled `httpx.AsyncClient` (`max_connections=50`, `8 s` timeout), caches results, and converts exceptions into safe `TOOL_ERROR(...)` strings so the agent loop never crashes.
* **Zero-Config Observability:** `GET /metrics` exposes live per-tool `avg_ms` / `p95_ms`, overall tool average, LLM cache hits/misses/latencies, and orchestrator queue counts.

---

## Quick Start

### 1. Configure `.env`
```powershell
Copy-Item .env.example .env
```
Leave `LLM_PROVIDER=fake` for offline testing, or set `LLM_PROVIDER=gemini` with a free key from [Google AI Studio](https://aistudio.google.com/apikey):

```env
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.5-flash-lite
GOOGLE_API_KEY=your_gemini_api_key
GITHUB_TOKEN=            # optional: raises GitHub rate limits (no scopes needed for public repos)
TAVILY_API_KEY=          # optional: better web search (falls back to DuckDuckGo)
MAX_CONCURRENT_AGENTS=5
```
*(No quotes around values in `.env`. After editing `.env`, apply changes with `docker compose up -d --force-recreate api`.)*

### 2. Run with Docker Compose (API + Redis)
```powershell
docker compose up -d --build
```

### 3. Try It Out
* **Interactive UI:** Open http://localhost:8000/docs
* **PowerShell:**
  ```powershell
  $body = @{ agent = "general"; goal = "What is the current weather in Bengaluru?" } | ConvertTo-Json
  $t = Invoke-RestMethod -Method Post http://localhost:8000/tasks -ContentType "application/json" -Body $body
  Start-Sleep -Seconds 3
  Invoke-RestMethod "http://localhost:8000/tasks/$($t.id)" | ConvertTo-Json -Depth 6
  Invoke-RestMethod http://localhost:8000/metrics | ConvertTo-Json -Depth 5
  ```

### 4. Run Tests Locally
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -s tests
```

### 5. Stop Containers
```powershell
docker compose down
```

---

## API Reference

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/health` | Service status, active `cache_backend` (`redis` \| `memory`), and `llm` provider |
| `GET` | `/agents` | Lists available agent profiles and their bound tools |
| `POST` | `/tasks` | Submits a single task (`{"agent": "...", "goal": "..."}`) → `202 Accepted` |
| `POST` | `/tasks/batch` | Submits `1–50` tasks in one call → `202 Accepted` |
| `GET` | `/tasks` | Lists all tracked `TaskRecord`s |
| `GET` | `/tasks/{task_id}` | Returns status, final answer, error (if any), and tool `steps` with latencies |
| `GET` | `/metrics` | Live avg/p95 tool latency, LLM cache hit/miss stats, and task status counts |

---

## Configuration Reference

| Variable | Default | Description |
| :--- | :--- | :--- |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection URL (overridden to `redis://redis:6379/0` in Docker Compose) |
| `LLM_PROVIDER` | `fake` | LLM backend: `fake`, `gemini`, or `anthropic` |
| `LLM_MODEL` | `claude-sonnet-4-5` | Model ID for the selected provider (e.g., `gemini-3.5-flash-lite`) |
| `GOOGLE_API_KEY` | *(empty)* | Required when `LLM_PROVIDER=gemini` |
| `ANTHROPIC_API_KEY` | *(empty)* | Required when `LLM_PROVIDER=anthropic` |
| `GITHUB_TOKEN` | *(empty)* | Optional; raises GitHub search rate limits (0 scopes needed for public search) |
| `TAVILY_API_KEY` | *(empty)* | Optional; enables Tavily search instead of DuckDuckGo fallback |
| `MAX_CONCURRENT_AGENTS` | `5` | Max agents executing simultaneously |
| `MAX_AGENT_STEPS` | `6` | Max reasoning/tool iterations per task |
| `LLM_CACHE_TTL` | `3600` | TTL (seconds) for cached LLM responses |
| `TOOL_CACHE_TTL` | `300` | TTL (seconds) for cached tool outputs |
| `TOOL_TIMEOUT` | `8` | HTTP timeout (seconds) for external tool requests |

---

## Project Structure

| Path | Responsibility |
| :--- | :--- |
| `app/main.py` | FastAPI app factory, lifespan (Redis + pooled `httpx.AsyncClient`), and 7 REST endpoints |
| `app/orchestrator.py` | `TaskRecord` dataclass, `asyncio.Semaphore` concurrency cap, task registry, failure isolation |
| `app/agents.py` | 3 agent profiles (`researcher`, `github`, `general`), bounded tool-calling loop, content-block text extraction |
| `app/llm.py` | `CachedLLM` SHA-256 wrapper (preserving metadata/thought signatures), Gemini / Anthropic / Fake model factory |
| `app/cache.py` | Async Redis cache with `1.5 s` connect timeout and automatic in-memory TTL fallback |
| `app/tools/registry.py` | 4 external APIs wrapped as LangChain `StructuredTool`s with caching, timing, timeout, and error containment |
| `app/metrics.py` | Lightweight in-process tracker for tool avg/p95 latency and LLM cache hit/miss metrics |
| `app/config.py` | Frozen `Settings` dataclass loaded from environment variables |
| `tests/test_hub.py` | Async pytest verifying the 5-agent concurrency cap and LLM cache hit behavior |
| `Dockerfile`, `docker-compose.yml` | Containerized API (`python:3.12-slim`) and Redis (`redis:7-alpine`) stack |
