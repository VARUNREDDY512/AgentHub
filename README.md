# AgentHub – Autonomous AI Agent Orchestration Platform

Python · FastAPI · LangChain · Docker · Redis

## Features
1. **Orchestration layer** – `app/orchestrator.py` runs up to 5 agents concurrently (`MAX_CONCURRENT_AGENTS`); extra tasks queue. One agent failing never affects others.
2. **4 external APIs as tools** – GitHub, web search (Tavily / DuckDuckGo), Wikipedia, Open-Meteo. Every call is timed, timeout-bounded and error-contained. Short-TTL Redis caching on tool results.
3. **Redis LLM cache** – `app/llm.py` hashes (model + full message history) and replays identical queries (~2 s → <5 ms with the fake model; real-model savings depend on provider latency).
4. `GET /metrics` reports measured avg/p95 tool latency and LLM cache hit/miss times, so resume numbers can be backed by data.

## Run
```bash
docker compose up --build        # API on :8000, Redis on :6379
# or locally: pip install -r requirements.txt && uvicorn app.main:app --reload
```
Set `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` in `.env` for real models (default `fake` works offline).

## API
| Method | Path | Purpose |
|---|---|---|
| POST | `/tasks` | `{"goal": "...", "agent": "researcher\|github\|general"}` |
| POST | `/tasks/batch` | submit many tasks at once |
| GET | `/tasks/{id}` | status, answer, tool steps with latency |
| GET | `/agents`, `/health`, `/metrics` | introspection |

## Test
`pytest -s tests` – verifies the 5-agent concurrency cap and LLM cache hits.
