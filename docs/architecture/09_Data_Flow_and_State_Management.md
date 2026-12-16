# 09 — Data Flow and State Management

## 1. Data flow diagram

```mermaid
flowchart TB
  User["User / Browser"] -->|HTTP request + JWT| API["FastAPI routers"]
  API --> Auth["get_current_user / deps / security"]
  Auth --> UserDB[("users")]
  API --> Services["Domain services / agents"]
  Services --> Transform["Validation + parsing + deterministic calculation + provider enrichment"]
  Transform --> SQLite[("SQLite app.db<br/>profiles, holdings, mutual_funds, assets, insurance, properties, loans,<br/>retirement, imports, reports, chat, snapshots, audit")]
  Transform --> Files[("Local files<br/>reports, statements, caches")]
  Transform --> Chroma[("ChromaDB report vectors")]
  Transform --> External["Market / MF / news / gold / report / LLM providers"]
  SQLite --> Response["Response payloads"]
  Files --> Response
  Chroma --> Response
  External --> Response
  Response -->|JSON / files / reports| User
```

## 2. How data enters, transforms, stores, and is reused

| Flow | Entry | Transformation | Storage / reuse |
|---|---|---|---|
| Registration/login | `/api/auth/register`, `/api/auth/login` | Email normalization, PBKDF2 password hash, JWT issue, audit event | `users`, `audit_logs`; JWT client localStorage |
| Risk profile | `PUT /api/profile` | Pydantic validation, `risk.assess` tolerance/capacity/category, assessment versioning | `profiles`, `profile_assessments`, audit |
| Holdings/CSV | `/api/portfolio/holdings`, `/api/portfolio/import` | Symbol/exchange cleanup, statement/CSV parsing, quote valuation, allocation/HHI/benchmark, sale realized gains | `holdings`, `realized_gains`, audit |
| Broker statements | `/api/broker-imports/preview` then `/commit` | Broker parser, pending statement storage, duplicate check by file hash/account/type, draft reconciliation, duplicate-file override control, transactions/closed positions | Pending/promoted statement files, `broker_accounts`, `portfolio_imports`, `portfolio_transactions`, holdings/MF, audit |
| Mutual funds | `/api/mutual-funds` CRUD/import/refresh | Upload CSV/Excel/PDF parsing, dedupe key, MFAPI ISIN/name+NAV matching, NAV metrics/XIRR/overlap/suitability | `mutual_funds`, MFAPI disk/memory caches |
| Other assets/insurance/properties/loans/retirement | respective routers | Type-specific normalization, derived values (gold rate × weight, unlisted share price × qty), analytics, linked loans/valuations, retirement projection math | Respective SQL tables; property valuations; audit |
| Financial health | `/api/wealth/health` | Aggregates holdings/MF/assets/insurance/properties/loans/retirement, computes ratios, allocation bullets, dividend estimate, optional LLM refinement, executive brief | Read model computed per request; no persistent health row; snapshots saved via `/snapshots`; `audit_logs` |
| Reports/AgenticRAG | `/api/reports/*` | Host/size/%PDF/hash validation, pypdf page extraction, 1200-char overlap-180 chunks, section tags, deterministic embeddings, Chroma upsert/search, keyword fallback, citations | `reports`, `report_chunks`, local PDF files, Chroma collection, cache |
| Chat/advisory | `POST /api/chat` | Loads last 8 SQLite messages, stores user message, runs LangGraph graph with bound user tools, obtains citations, validates response, stores assistant message/citations | `chat_messages`, `audit_logs` (auth-controlled), LangGraph in-memory checkpointer |

## 3. State locations

| State | Where maintained | Persistence / scope | Notes |
|---|---|---|---|
| Identity/session | Client localStorage token/user; server stateless JWT | Client persists; server validates each request | No server session table or refresh tokens |
| Operational domain data | SQLite `backend/data/app.db` | Persistent, per user | WAL mode, FK on; service methods commit |
| Dialogs | SQLite `chat_messages` + LangGraph `MemorySaver` | SQLite durable; MemorySaver process-memory | History capped at 8 rows loaded by router; checkpointer keyed per user/conversation |
| Agent state | `AdvisoryState` TypedDict fields (`intents`, `symbols`, `selected_tools`, `context`, `citations`, `tools_used`, `errors`, `answer`, response checks) | Per invocation + MemorySaver | Intermediate context compressed before compose; not all raw tool output sent to LLM |
| Provider caches | In-process memory dicts + disk JSON files under `backend/data/cache` | TTL configured; disk can persist across restarts | Market, fundamentals, news, MFAPI, Alpha Vantage usage, long-term, gold base, allocation LLM cache (in-memory 1h) |
| Report/statement files | Local filesystem per user ID | Persistent; ownership checked | Account deletion removes user report/statement directories and vectors |
| Vector knowledge | Chroma persistent client `data/chroma` | Persistent per host | Metadata `user_id`, report id, symbol, FY, page, section, source_url; optional dependency |
| In-memory guards/limits | `RATE_BUCKETS`, LLM `_COOLDOWN`, service `_MEMORY`/locks | Process-local | Single-worker assumption |

## 4. Intermediate results and data sharing

- Advisory tools share `context` dict within `run_tools`; per-stock bundles assembled once from `bundles` cache; citations deduped; final compose gets truncated JSON context + recent conversation.
- AgenticRAG returns structured `passages`, `queries`, `trace`, `latest_by_symbol`, `backend`, `llm` metadata; citations built from passage metadata.
- Financial health computes combined totals from each domain summary and may call LLM with structured context; LLM refinement cannot alter numeric allocation fields because merge preserves computed numeric bullet fields and only adopts commentary/opinion text from validated JSON.
- Report ingestion stores chunks in SQLite and vectors in Chroma; reindex rebuilds Chroma from SQLite chunks.

## 5. Duplication, consistency, and retention observations

- **Cross-module overlap:** user can potentially record same asset/policy in multiple modules (e.g., ULIP in Other Assets and Insurance investment, or duplicate holdings via manual/broker import). Software has dedupe within modules/imports and warnings/notes, but not universal cross-module enforcement. Premium/policy values are counted/displayed with explicit notes.
- **Cache duplication/consistency:** multiple cache layers (memory + disk per service) and per-service TTLs; stale/missing provider handling differs by service. No centralized cache invalidation.
- **SQLite/Chroma consistency:** if Chroma indexing fails after SQLite chunk storage, keyword fallback operates; vectors may lag until reindex. Deleting report must delete both SQLite rows and vectors.
- **Agent memory duplication:** chat state exists in both SQLite history and MemorySaver; only SQLite survives restart/multi-process.
- **Data privacy/retention:** account deletion cascades user SQL rows, removes report/statement directories and vector chunks, deletes user's audit rows; shared symbol-level provider caches remain. No automated retention policy beyond manual delete/account deletion was found.
- **Potential overstatement risk:** financial health combines user-entered values; duplicate entry across modules can inflate net worth/total assets. Documentation and UI notes explain several cases, but no comprehensive duplicate detector exists.
