# 12 — Performance, Scalability and Reliability

## 1. Current performance characteristics

| Area | Implemented behavior | Evidence |
|---|---|---|
| API framework | FastAPI with synchronous route handlers for most endpoints; async only used for reading upload bytes in a few handlers | `routers/*.py` |
| Market/fundamental/news caching | In-memory dicts + disk cache with TTL settings (`MARKET_CACHE_SECONDS`, `NEWS_CACHE_SECONDS`, `FUNDAMENTALS_CACHE_SECONDS`, `MF_CACHE_SECONDS`, etc.) | `services/market_data.py`, `fundamentals.py`, `news.py`, `mutual_funds.py` |
| Parallel deterministic analysis | `ThreadPoolExecutor(max_workers=min(4,len(holdings)))` in dashboard/portfolio analysis; long-term screen worker pool `LONG_TERM_MAX_WORKERS` default 4 | `dashboard.py`, `routers/analysis.py`, `long_term.py` |
| LLM latency | Synchronous `httpx.post(..., timeout=45)` per provider; retries/backoff and provider fallback can make worst-case request latency long | `agents/llm.py` |
| LLM cost/token controls | No token accounting/cost model; context truncated by characters (e.g., advisory 14,000 chars, AgenticRAG passage truncation 1400 chars each, wealth context ~9,000 chars); `maxOutputTokens/max_tokens=1600` | `advisory.py`, `agentic_rag.py`, `llm.py`, `wealth.py` |
| Prompt caching | Allocation LLM analysis in-memory cache keyed by context hash with TTL 3600s; gold base rate cache TTL 21600s; no general semantic prompt/response cache | `wealth.py`, `gold_rate.py` |
| Database | SQLite local file, WAL mode, foreign keys ON, `timeout=30`; synchronous queries | `db.py` |
| Vector retrieval | Persistent Chroma client with in-process lock; candidate multiplier 3; small 384-dim offline vectors; keyword fallback SQL scans `report_chunks` and counts terms | `vector_store.py`, `agentic_rag.py` |
| External timeouts | Market fundamentals/news via yfinance library defaults; MFAPI `httpx` timeout 20s; gold/FX 8s each; LLM 45s | services |
| Retries/circuit breaking | LLM retry/backoff + per-provider quota cooldown; broker/report download retry controls; no full circuit breaker library; rate limiter only in-memory | `llm.py`, `reports.py`, `main.py` |
| Background processing | No task queue/worker service; report sync/fetch, LLM calls, and long-term screen run within request or cache build flows | repository inspection |
| Streaming | No streaming responses; all endpoint results returned as complete JSON/files | `main.py`/routers |

## 2. Potential bottlenecks

1. **LLM/chat latency:** synchronous provider calls with up to 45s timeout, retries, and fallback providers can block a worker for a long time; no streaming.
2. **Financial health aggregation:** `/api/wealth/health` calls many services (market quotes/fundamentals/LLM allocation, MF summary, properties, retirement, insurance, assets, loans) and can trigger provider calls + optional LLM in one request.
3. **Report sync/download:** multiple sequential PDF downloads/extraction/indexing in one request; large PDFs can consume CPU/memory.
4. **SQLite write concurrency:** single-file SQLite + WAL is workable locally but constrained under multiple concurrent writers/workers; no connection pool/read replicas.
5. **Keyword fallback scan:** `_keyword_passages` loads all matching user report chunks into memory and does Python counting; scales poorly with many large reports.
6. **Local Chroma lock:** single process lock serializes index/search operations.
7. **Multiple provider caches:** duplicate memory/disk cache paths with inconsistent TTL/eviction; no central observability of hit/miss rates.
8. **Sequential tool loop:** `run_tools` executes selected tools sequentially; some stock tools bundle/caches evidence but repeated symbol calls still loop; no parallel tool execution.
9. **Rate limiter memory:** unbounded `RATE_BUCKETS` dictionary per client IP in-process can grow; not shared across workers.
10. **Prompt/context truncation by characters:** can drop key context or send inefficient token counts; no token-aware budgeting.

## 3. Scalability limitations

- **Single-process assumptions:** in-memory rate limiter, LLM cooldown, provider caches, gold/allocation caches, and LangGraph `MemorySaver` checkpointer do not coordinate across multiple workers.
- **Local state:** SQLite/Chroma/local file directories bind the app to a host filesystem; no object storage, managed vector DB, or shared cache.
- **No background job infrastructure:** long provider/document tasks are coupled to HTTP request lifecycle; no job status/progress API.
- **No formal horizontal scaling or load-balancing configuration, no container/IaC manifests, no health/readiness/liveness separation beyond `/api/health`.**
- **No provider circuit breaker/metrics:** fallbacks exist but failure rates/latency/cost are not centrally observed.

## 4. Reliability observations

- Deterministic fallback behavior is strong: missing provider data is labelled, LLM failures fallback, Chroma failures use keyword retrieval, gold rate uses live/default fallback, broker/report duplicate checks return explicit errors.
- Error handling is consistent for user errors in many routers but some raw exception text is surfaced truncated; no global exception-to-sanitized-response policy beyond middleware logging.
- Duplicate prevention is implemented for broker import statements, MF dedupe keys, report hash dedupe, etc., but user-reviewed override paths (`allow_duplicate`) require careful operational policy.
- No backup/restore automation for SQLite/Chroma/local files, no disaster recovery, no automated data integrity checks beyond report file hash validation and cache validity checks.

## 5. Recommended improvements

| Improvement | Why | Priority | Practical approach |
|---|---|---|---|
| Background job queue + progress endpoints | Long LLM/report/download/import tasks block requests and complicate retries | High | Add lightweight worker (e.g., Redis/RQ or existing platform queue) for report sync, LLM commentary, long-term rebuild; keep API read fast |
| Shared cache/rate limiter/state | In-memory caches/limiters/checkpointer break across workers | High | Redis for rate limits/caches/provider cooldown/session checkpointer; keep local fallback for dev |
| Token-aware budgets + observability | Character truncation and long provider timeouts/cost risk | Medium | Use tokenizer estimates, per-request budgets, per-provider metrics, timeout caps, retry caps, cost logs |
| Postgres + managed vector DB/object storage | SQLite/Chroma/local files limit concurrency/HA | High | Migrate SQLite to PostgreSQL (Alembic migrations), Chroma to managed/persistent service or pgvector, reports to object storage with lifecycle policies |
| Streaming/async LLM path | Improve perceived latency and timeout control | Medium | Async streaming endpoint for chat/AgenticRAG; keep JSON fallback |
| Parallel tool execution with shared caches | Reduce advisory latency for multi-symbol questions | Medium | Execute independent read-only tools in bounded thread/task pool with per-request dedupe/cancellation |
| Circuit breakers and provider SLOs | Retries/fallback alone can amplify failures | Medium | Per-provider circuit breaker, health metrics, active probes, configurable fallback budget |
| SQLite/vector query monitoring | Identify slow queries/scan sizes/cache misses | Medium | Query timing logs, slow-query thresholds, metrics/OpenTelemetry spans |
| Load/resilience testing | No performance evidence in repo | Medium | Add benchmark suite for wealth/chat/report sync, chaos tests for provider/Chroma outage, backup restore tests |

## 6. Reliability/SLO recommendation

Define target SLOs for read-only financial endpoints (e.g., p95 < 1–2s independent of external providers using cached/deterministic data) and separate async SLOs for LLM/report sync. Add health checks for SQLite connectivity/writeability, Chroma availability, provider configuration, and queue status.
