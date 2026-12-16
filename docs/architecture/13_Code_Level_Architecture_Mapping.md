# 13 — Code-Level Architecture Mapping

## 1. Module map

| File / folder | Main classes / functions | Responsibility | Key dependencies | Incoming callers | Outgoing calls / related agents-tools |
|---|---|---|---|---|---|
| `backend/app/main.py` | `lifespan`, async middleware `security_rate_limit_and_trace`, `health`, `meta`, `SPAStaticFiles` | App startup (`init_db`, `seed_demo`), middleware, router registration, static SPA mount | `config`, `db`, `seed`, `runtime`, all routers | Uvicorn | All routers; middleware wraps all requests |
| `backend/app/config.py` | `Settings`, helper loaders, `settings` singleton | Environment settings, paths, provider keys/models, TTLs, disclaimers | `dotenv`, filesystem | Services, agents, main | None |
| `backend/app/db.py` | `SCHEMA`, `connect`, `get_db`, `db_dependency`, `init_db`, `_migrate_*`, `_migrate_legacy_properties`, `_seed_brokers` | SQLite schema, additive migrations, connection dependency | `config`, `sqlite3` | Routers/middleware/lifespan/services receiving conn | SQLite |
| `backend/app/security.py` | `hash_password`, `verify_password`, `create_access_token`, `decode_access_token` | PBKDF2 hashing, HS256 JWT | `PyJWT`, `config` | `routers/auth.py`, `deps.py` | stdlib hashlib/hmac/base64 |
| `backend/app/deps.py` | `get_current_user`, `audit` | Bearer auth dependency and audit writer | `security`, `db`, `schemas?` | Routers | SQLite `users`/`audit_logs` |
| `backend/app/schemas.py` | Pydantic models: `RegisterRequest`, `ProfileInput`, `HoldingInput`, `MutualFundInput`, `InsurancePolicyInput`, `RetirementProfileInput`, `OtherAssetInput`, `BrokerImportCommit`, etc. | API contracts | Pydantic | Routers | None |
| `backend/app/routers/auth.py` | `register`, `login`, `me`, `delete_account` | Identity/session APIs, password-confirmed deletion | `security`, `schemas`, `deps`, `vector_store` | SPA | SQLite, file dirs, vector delete |
| `backend/app/routers/profile.py` | `questionnaire`, `get_profile`, `assessment_history`, `save_profile` | Risk profile APIs + assessment versioning | `services/risk`, `schemas` | SPA | `risk.assess`, SQLite |
| `backend/app/routers/portfolio.py` | `portfolio`, `add_holding`, `update_holding`, `bulk_delete_holdings`, `delete_holding`, `record_sale`, `realized_gains`, `import_holdings` | Holdings CRUD, sales/realized gains, CSV/Zerodha import | `services/portfolio`, `market_data`, `schemas` | SPA | `value_holdings`, `parse_holdings_file`, SQLite |
| `backend/app/routers/market.py` | `quote`, `history`, `corporate_actions`, `indices`, `benchmark`, `status` | Market endpoints | `market_data` | SPA, tools via service | yfinance/demo provider |
| `backend/app/routers/analysis.py` | `metrics`, `analyse_portfolio`, `stock_analysis`, `fundamentals`, `quote`, `recommendation`, `risk` | Stock/portfolio analysis endpoints | `services/analysis`, `fundamentals`, `market_data`, `portfolio` | SPA, advisory service calls | `build_stock_analysis`, etc. |
| `backend/app/routers/news.py` | `portfolio_news`, `symbol_news` | Portfolio/symbol news endpoints | `services/news` | SPA | News provider/demo |
| `backend/app/routers/reports.py` | `all_reports`, `search`, `ask_reports`, manifest endpoints, `download`, `upload_report`, `fetch_report`, `sync_reports`, `reindex_reports`, `remove_report` | Report management + AgenticRAG ask | `services/reports`, `agentic_rag` | SPA, advisory tool via service | Files, SQLite, Chroma, external download |
| `backend/app/routers/schemes.py` | `schemes`, `compare` | Scheme comparison based on profile suitability | `services/schemes` | SPA | `list_schemes` |
| `backend/app/routers/dashboard.py` | `dashboard` | Dashboard read model | `services/dashboard` | SPA | `build_dashboard` |
| `backend/app/routers/chat.py` | `conversations`, `history`, `chat` | Conversation persistence + invoke advisory workflow | `agents/advisory`, `schemas` | SPA Chat/FloatingAdvisor | `answer_question`, SQLite chat/audit |
| `backend/app/routers/system.py` | `status`, `audit_log` | Status/feature/LLM/tool catalog and audit read | `advisory.tool_catalog`, `llm.available_providers`, `runtime`, `market_data` | SPA Architecture page | Providers/SQLite |
| `backend/app/routers/long_term.py` | `long_term_screen`, `refresh_long_term` | Top-30 fundamental screen and refresh | `services/long_term` | SPA | Provider data + disk cache |
| `backend/app/routers/mutual_funds.py` | summary/holdings/search/import preview/commit/refresh/CRUD/bulk-delete | Mutual fund endpoints | `services/mutual_funds`, `schemas` | SPA | MFAPI, SQLite, cache |
| `backend/app/routers/assets.py` | `gold_rate`, `assets_summary`, `create_asset`, `update_asset`, `delete_asset` | Other assets APIs + gold-rate endpoint | `services/assets`, `gold_rate` | SPA | SQLite, gold/LLM service |
| `backend/app/routers/insurance.py` | summary/create/update/delete policy | Insurance APIs | `services/insurance`, `schemas` | SPA | SQLite |
| `backend/app/routers/loans.py` | `_income_context`, `loans_summary`, CRUD | Loan APIs | `services/loans`, `retirement` profile read | SPA | SQLite |
| `backend/app/routers/retirement.py` | `retirement_plan`, `save_profile`, `calculate`, pension CRUD | Retirement APIs | `services/retirement`, `schemas` | SPA | SQLite, deterministic projections |
| `backend/app/routers/wealth.py` | `financial_health`, `snapshots`, `create_snapshot`, `ai_plan`, `excel_report`, `pdf_report` | Financial health, snapshots, AI plan, reports | `services/wealth`, `wealth_reports` | SPA | `build_financial_health`, LLM service, reportlab/openpyxl |
| `backend/app/routers/properties.py` | property summary/detail/CRUD/valuations | Property APIs | `services/properties`, `schemas` | SPA | SQLite |
| `backend/app/routers/broker_portfolio.py` | brokers/accounts/preview/commit/history/transactions/original/detail/consolidated | Multi-broker import + consolidated portfolio | `services/broker_portfolio`, `broker_parsers` | SPA | Parsers, pending/original files, SQLite |
| `backend/app/agents/advisory.py` | `TOOL_DEFINITIONS`, `AdvisoryState`, `_SequentialGraph`, `build_graph`, `answer_question`, `tool_catalog`, `deterministic_answer`, `_validate_and_finalise`, node functions | LangGraph advisory workflow + tools/memory/citations | `langgraph`, `llm`, `services`, `db conn` | `routers/chat.py`, `routers/system.py`, `routers/reports?` via tool | SQLite, services, `retrieve_annual_report` → AgenticRAG, `llm.generate` |
| `backend/app/agents/llm.py` | `LLMResult`, `ProviderError`, `_gemini_call`, `_openai_compatible_call`, `_call_provider`, `available_providers`, `generate` | Provider adapters/retry/cooldown/fallback | `httpx`, `config` | Advisory, AgenticRAG, wealth, gold_rate, system status | Gemini/Groq/OpenRouter/OpenAI HTTP APIs |
| `backend/app/services/agentic_rag.py` | `REPORT_SYSTEM_PROMPT`, `EXPANSION_RULES`, `_plan_queries`, `retrieve`, `_keyword_passages`, `_merge_passages`, `_citations`, `_synthesise`, `ask`, `section_for_text`, `fy_sort_key` | AgenticRAG workflow | `vector_store`, `llm`, `config`, SQLite conn | `routers/reports.py`, advisory `retrieve_annual_report` | Chroma search, SQLite chunks, LLM |
| `backend/app/services/vector_store.py` | `embed`, `_get_collection`, `index_chunks`, `delete_chunks`, `search`, `stats`, `available` | ChromaDB collection + deterministic hashed embeddings | `chromadb` optional, `config` | `reports`, `agentic_rag`, auth delete | Local Chroma path |
| `backend/app/services/reports.py` | constants, `_extract_pdf`, `_chunks`, `save_report`, `list_reports`, `search_reports`, `download_report`, `delete_report`, `load_manifest`, `manifest_status`, `sync_symbol_reports`, `reindex_symbol` | PDF ingestion/cache/validation/indexing/citations search | `pypdf`, `httpx`, `vector_store`, `agentic_rag`, `config` | Report router, advisory tool? | Files, SQLite, Chroma, external hosts |
| `backend/app/services/wealth.py` | targets/ratios helpers, `_estimate_stock_dividend_income`, `_build_allocation_analysis`, `_refine_allocation_with_llm`, `_build_executive_summary`, `build_financial_health`, `build_ai_plan`, snapshots | Consolidated financial health + LLM allocation/AI commentary + reports input | `assets`, `insurance`, `properties`, `loans`, `retirement`, `portfolio`, `mutual_funds`, `fundamentals.cached_dividend_yield`, `llm` | Wealth router, wealth reports, snapshot | All domain summaries, LLM |
| `backend/app/services/gold_rate.py` | `_fetch_live_24k_rate`, `_parse_llm_json`, `_resolve_base_rate`, `get_gold_rate` | Current gold rate lookup with LLM/live/fallback | `httpx`, `llm`, `config` | `routers/assets.py` gold-rate | gold-api.com/open.er-api.com/LLM |
| Other domain services | `market_data.py`, `fundamentals.py`, `news.py`, `portfolio.py`, `risk.py`, `analysis.py`, `schemes.py`, `mutual_funds.py`, `broker_portfolio.py`, `broker_parsers.py`, `assets.py`, `insurance.py`, `properties.py`, `loans.py`, `retirement.py`, `dashboard.py`, `long_term.py`, `finance_math.py` | Deterministic financial calculations, parsers, provider adapters/caches, summaries | `config`, stdlib/third-party libs, SQLite/files | Routers/agents/services | External providers/SQLite/files |

## 2. Dependency map

```mermaid
flowchart TB
  Front["frontend/src (React pages/api)"] --> Routers
  Routers --> Deps["deps.py + security.py"]
  Routers --> Schemas["schemas.py"]
  Routers --> Domain["services/*"]
  Routers --> Advisory["agents/advisory.py"]
  Routers --> AgenticRAG["services/agentic_rag.py"]
  Routers --> Vector["services/vector_store.py"]
  Deps --> DB["db.py"]
  Domain --> Config["config.py"]
  Domain --> Finance["finance_math.py"]
  Domain --> Providers["market_data / fundamentals / news / MFAPI"]
  Domain --> Files["local files/caches"]
  Domain --> DB
  Domain --> Wealth["wealth.py"]
  Advisory --> Tools["tool closures (11)"]
  Tools --> Domain
  Tools --> AgenticRAG
  Advisory --> LLM["agents/llm.py"]
  AgenticRAG --> Vector
  AgenticRAG --> LLM
  Wealth --> LLM
  Gold["gold_rate.py"] --> LLM
  Vector --> Chroma["ChromaDB"]
  DB --> SQL[(SQLite)]
```

## 3. Traced user request: POST /api/chat

1. **Browser:** `frontend/src/pages/ChatPage.tsx`/`FloatingAdvisor.tsx` calls `http.post("/api/chat", …)` via `frontend/src/api.ts`; `api()` reads bearer token and sends JSON body `{message, conversation_id?}` matching `ChatRequest` (`schemas.py`).
2. **Middleware:** `main.py::security_rate_limit_and_trace` creates request ID, applies IP rate limit, logs request, wraps response with security headers.
3. **Router auth:** `routers/chat.py::chat` declares `conn=Depends(db_dependency)` and `user=Depends(get_current_user)`. `deps.get_current_user` uses `HTTPBearer`, calls `security.decode_access_token`, fetches user row from SQLite.
4. **Validation/conversation:** Pydantic validates `ChatRequest`. Router determines conversation id (new uuid or existing); if supplied conversation id not found for user → 404. Loads last 8 messages ordered by id from `chat_messages`; inserts user message and commits.
5. **Agent invocation:** Router calls `agents.advisory.answer_question(conn, user_id, message, history, conversation_id)` inside try/except (errors → HTTP 502).
6. **Graph build/invoke:** `answer_question` loads/creates `build_graph(conn, user_id)` and invokes `graph.invoke(initial, config)` with thread config `user_id:conversation_id` when checkpointer available; graph contains `guard`, `plan`, `run_tools`, `compose`.
7. **Guard:** `guard` checks `_is_trade_request`; blocked → refusal+disclaimer → END.
8. **Plan:** `plan` detects known holding symbols via user-scoped SQL, keyword intents (`stock`, `portfolio`, `risk`, `news`, `reports`, `schemes`), expands short follow-ups using history, builds `selected_tools` list with symbol args (always `get_investor_profile`; conditional portfolio/performance/stock/risk/news/report/scheme/indices). Conditional edge routes to `tools` if selected else `compose`.
9. **Tools:** `run_tools` iterates selected tools in `dispatch`, runs closures with `_run_with_retry(fn, retries=1)`. Tool closures call deterministic services with passed `conn`/`user_id`; e.g., `tool_retrieve_annual_report` calls report/AgenticRAG functions; stock tools lazily populate per-request `bundles` cache (`quote`, `fundamentals`, risk, news, recommendation). Citations collected/deduped; errors collected; context assembled/truncated.
10. **Compose:** builds prompt with question, recent conversation, compact tool context; calls `llm.generate(SYSTEM_PROMPT, user_prompt)`. If text returned, `_validate_and_finalise` checks citations/disclaimer; otherwise `deterministic_answer(state)` composes grounded response. Returns answer, citations, tool/provider metadata, response checks.
11. **Persistence/response:** chat router inserts assistant message with citations JSON, commits, returns result augmented with `conversation_id` and `disclaimer`. Frontend renders markdown, citations and tool metadata.

## 4. Traced request: GET /api/reports/ask

`main.py` middleware → `routers/reports.py::ask_reports` validates query `q`/optional `symbol`/`limit` → `agentic_rag.ask(conn,user_id,q,symbol,limit,use_llm)` → `retrieve` → `_plan_queries`/`_latest_by_symbol` → `vector_store.search` per query (Chroma user filter) → `_merge_passages` or `_keyword_passages` fallback → `_citations` → `_synthesise` (`llm.generate` with `REPORT_SYSTEM_PROMPT`) or `_deterministic_answer` → response with passages/citations/trace/backend/disclaimer.
