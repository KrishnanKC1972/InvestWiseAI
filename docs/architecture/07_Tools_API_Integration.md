# 07 — Tools, APIs and External Integrations

## 1. Tool and framework classification

| Category | Implemented items |
|---|---|
| Frontend framework/runtime | React 19, React Router 7, Vite 8, TypeScript, Recharts, Lucide React, react-markdown |
| Backend framework | FastAPI, Uvicorn, Pydantic, python-multipart |
| Agent framework | LangGraph 1.2, langchain-core (MemorySaver/StateGraph); sequential fallback if LangGraph unavailable |
| LLM providers | Gemini, Groq, OpenRouter, OpenAI-compatible HTTP APIs via `httpx` |
| Agent tools | 19 user-scoped closures in `agents/tool_runtime.py` exposed through LangGraph and MCP |
| Vector store | ChromaDB persistent local collection `annual_report_chunks` with deterministic hashed embeddings; optional dependency |
| Operational database | SQLite via Python `sqlite3` (`backend/data/app.db`), WAL mode, foreign keys enabled |
| Document parsing | pypdf for PDF text extraction/metadata; pandas + openpyxl + xlrd for CSV/Excel statements |
| Report generation | openpyxl for `.xlsx`; reportlab for PDF |
| Market/fundamental/news data | yfinance; optional Alpha Vantage; demo/seed providers |
| Mutual fund data | MFAPI/AMFI (`https://api.mfapi.in/mf`) via `httpx` |
| Gold/forex data | `api.gold-api.com/price/XAU` and `open.er-api.com/v6/latest/USD` via `httpx` |
| Security/auth libs | PyJWT (HS256), stdlib PBKDF2-HMAC-SHA256 |
| External report download | `httpx` downloads from allowlisted official hosts when enabled |
| Testing | pytest |

## 2. Agent tool catalogue

All advisory tools are closures created per request inside `build_graph(conn, user_id)` and bound to authenticated `user_id`/`conn`; `_run_with_retry` retries once on transient errors.

| Tool | Category | Purpose | Source location | Invoked by | Input | Output | Auth/connectivity | Error handling |
|---|---|---|---|---|---|---|---|
| `get_investor_profile` | Agent tool/domain | Profile + risk assessment summary | `agents/advisory.py::tool_get_investor_profile` | Advisory `run_tools` (always selected) | none | profile/assessment/risk category | Local SQLite closure | Exceptions caught per tool; retry wrapper |
| `get_portfolio_holdings` | Agent tool/domain | Holdings valuation, allocation, concentration | `tool_get_portfolio_holdings` | Advisory `run_tools` when holdings/intents need portfolio | none | valuation summary/items/allocation/concentration | Local SQLite + market_data | Tool error caught/skipped |
| `get_portfolio_performance` | Agent tool/domain | Portfolio return/benchmark context | `tool_get_portfolio_performance` | Advisory `run_tools` with holdings intents | none | benchmark/performance/realized fields | Local + market provider | Caught per tool |
| `get_current_stock_price` | Agent tool/market | Labelled quote | `tool_get_current_stock_price` | Advisory stock intent | `symbol` | quote dict/source/labels/citation | yfinance/demo via market_data cache | Provider fallback; tool error caught |
| `get_company_financial_metrics` | Agent tool/fundamentals | Deterministic fundamentals/ratios | `tool_get_company_financial_metrics` | Advisory stock intent | `symbol` | fundamentals/period/source/values | yfinance/Alpha Vantage/seed | Missing data null; tool error caught |
| `retrieve_annual_report` | Agent tool/RAG | Annual report passage search/AgenticRAG | `tool_retrieve_annual_report` | Advisory reports intent | `symbol` | search results/citations/availability | SQLite/Chroma/local report files | Keyword fallback; tool error caught |
| `retrieve_company_news` | Agent tool/news | Classified headlines | `tool_retrieve_company_news` | Advisory news intent | optional `symbol` | news items/classification | yfinance/news provider or demo | Tool error caught |
| `analyze_stock_risk` | Agent tool/risk | Rule-based risk score/categories | `tool_analyze_stock_risk` | Advisory stock/risk intent | `symbol` | risk dict | Local deterministic analysis of quote/fundamentals/news | Tool error caught |
| `generate_stock_recommendation` | Agent tool/decision | Research classification/suitability/evidence | `tool_generate_stock_recommendation` | Advisory stock intent | `symbol` | recommendation dict | Deterministic service | Tool error caught |
| `compare_investment_schemes` | Agent tool/schemes | Suitability-based scheme comparison | `tool_compare_investment_schemes` | Advisory schemes intent | none | scheme list/methodology/suitability | `services/schemes.py` illustrative reference data | Tool error caught |
| `market_indices` | Agent tool/market | Market index context | `tool_market_indices` | Advisory general intent | none | indices list | market_data/demo provider | Tool error caught |

## 3. External integrations and attribute table

| Tool / Service Name | Category | Purpose | Source Code Location | Invoked By | Input | Output | Authentication | Connectivity | Error Handling |
|---|---|---|---|---|---|---|---|---|
| FastAPI / Uvicorn | Framework/server | HTTP API, dependency injection, validation, static SPA serving | `backend/app/main.py`, `routers/*` | Deployment process | HTTP requests | JSON/files | JWT bearer for protected routes; CORS config | Local TCP HTTP; OpenAPI docs | HTTPException statuses; middleware logs; exception handler |
| SQLite (`sqlite3`) | Database | Operational state | `backend/app/db.py` + service queries | Routers/services/agents | SQL + params | rows/cursor | Filesystem access; app-level user scoping | Local file `backend/data/app.db`, WAL | Exceptions propagate; `get_db` commits/rollbacks |
| ChromaDB | Vector database | Report chunk vectors + metadata filters | `services/vector_store.py` | `reports.py`, `agentic_rag.py` | Embeddings, docs, metadatas, queries | Similarity hits/count | None; local user_id metadata filter | Persistent local `backend/data/chroma`; optional import | Logs warning, returns false/empty, keyword fallback |
| yfinance | Market/fundamentals/news SDK | Quotes, history, actions, fundamentals, news | `services/market_data.py`, `fundamentals.py`, `news.py` | Deterministic services | Symbol/exchange/period | Raw market/fundamental/news structures | None (unofficial public provider) | External HTTPS through library | Timeout/exception handling; demo/unavailable labels; memory+disk cache |
| Alpha Vantage | External REST API | Optional BSE fundamentals/quotes/history | `services/alphavantage.py` | `market_data.py`/`fundamentals.py` when configured | Symbol, API params | Provider JSON parsed fields | `ALPHA_VANTAGE_API_KEY` env | HTTPS via httpx; usage limit file + lock | Error wrapper/usage accounting; falls back to configured provider/demo/unavailable |
| MFAPI / AMFI | External REST API | Mutual-fund scheme search and NAV history | `services/mutual_funds.py` | Mutual funds router/service | Query/code | Scheme search/NAV payloads | None | HTTPS via httpx; memory search cache + disk scheme cache | Catches errors, returns empty/cached; labels unavailable |
| gold-api.com | External REST API | Live XAU/USD spot quote | `services/gold_rate.py::_fetch_live_24k_rate` | Gold rate service | none | price/updatedAt JSON | None | HTTPS via httpx timeout 8s | Catches exception; falls back to config/LLM path |
| open.er-api.com | External REST API | USD/INR FX rate | `services/gold_rate.py::_fetch_live_24k_rate` | Gold rate service | none | rates JSON | None | HTTPS via httpx timeout 8s | Catches exception; fallback reference |
| LLM APIs (Gemini/Groq/OpenRouter/OpenAI-compatible) | LLM API | Grounded wording/synthesis/extraction | `agents/llm.py` | Advisory compose, AgenticRAG, wealth LLM, gold rate | System+user prompts | Text response | Provider API key env (`GOOGLE_API_KEY`/`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `OPENAI_API_KEY`) | HTTPS via httpx timeout 45s | Retry/backoff, quota cooldown, provider fallback, deterministic caller fallback |
| Report source hosts | External REST/file download | Annual report PDF download | `services/reports.py` | `download_report`, `sync_symbol_reports` | URL + headers | PDF bytes/stream | Optional no auth; host allowlist + `ALLOW_REPORT_DOWNLOAD` flag | HTTPS via httpx; redirect validation/retries | Host/size/%PDF/hash checks; failures recorded per sync item |
| pypdf | Document parser library | Extract PDF page text/metadata | `services/reports.py`, `services/mutual_funds.py` | Report save/upload, PDF MF parsing | PDF bytes | pages list/metadata | N/A | In-process | Catches per-page extraction errors; parser failures mapped to HTTP 400/502 |
| pandas / openpyxl / xlrd | Document/table parser | CSV/Excel broker and holdings/MF parsing, Excel reports | `services/portfolio.py`, `broker_parsers.py`, `mutual_funds.py`, `wealth_reports.py` | Portfolio/broker/MF import & reports | Uploaded bytes | DataFrames/workbooks | N/A | In-process | Validation errors/warnings; malformed files rejected |
| reportlab | Report library | Generate PDF wealth reports | `services/wealth_reports.py` | `/api/wealth/report/pdf` | Health JSON structure | PDF bytes | N/A | In-process | Exception propagates as request failure |
| LangGraph | Agent framework | StateGraph orchestration + MemorySaver checkpointer | `agents/advisory.py` | Chat workflow | AdvisoryState + config | Final state | N/A | In-process; MemorySaver memory | Sequential fallback if import unavailable; tool errors captured |
| PyJWT + PBKDF2 | Security libraries | Password hashing + token signing | `security.py`, `deps.py` | Auth endpoints/protected routers | Password/token | Hash/token/payload | `SECRET_KEY` env | In-process | Invalid credentials/tokens return 401/403 |
| httpx | HTTP client | All external calls (LLM, report download, MFAPI, gold/forex) | Multiple services | Services | URLs/headers/json/params | JSON/bytes/response | Provider-specific keys/headers where required | HTTPS client with explicit timeouts | Timeouts/errors caught in adapters/fallbacks |

## 4. Tool integration and connectivity diagram

```mermaid
flowchart LR
  subgraph App["InvestWise Application"]
    Routers[FastAPI Routers]
    Domain[Domain Services]
    Advisory[LangGraph Advisory Agent]
    RAG[AgenticRAG]
    Wealth[Wealth LLM analysis]
    Gold[Gold Rate Service]
  end

  subgraph Local["Local Infrastructure"]
    SQLite[(SQLite)]
    Chroma[(ChromaDB)]
    Files[(Local files/caches)]
  end

  subgraph External["External Services"]
    YF[yfinance]
    AV[Alpha Vantage optional]
    MFAPI[MFAPI / AMFI]
    GOLDAPI[gold-api.com]
    FX[open.er-api.com]
    REPORTHOST[Allowlisted report hosts]
    LLM[Gemini / Groq / OpenRouter / OpenAI-compatible]
  end

  Routers --> Domain
  Routers --> Advisory
  Routers --> RAG
  Domain --> SQLite
  Domain --> Files
  Advisory --> SQLite
  Advisory --> RAG
  RAG --> Chroma
  RAG --> SQLite
  Domain --> YF
  Domain --> AV
  Domain --> MFAPI
  Domain --> REPORTHOST
  Domain --> Files
  Gold --> GOLDAPI
  Gold --> FX
  Gold --> LLM
  Wealth --> LLM
  Advisory --> LLM
  RAG --> LLM
```

## 5. Distinctions confirmed from source

- **LLM models** are not hardcoded to a single provider; provider/model comes from env settings and all calls route through `agents/llm.py`.
- **AI agents** are the LangGraph advisory agent and AgenticRAG pipeline; orchestration is deterministic Python, not an autonomous multi-agent mesh.
- **Agent tools** are the 19 closures in `agents/tool_runtime.py` (shared by LangGraph and MCP); they wrap deterministic services/RAG and enforce authenticated user scope.
- **Frameworks** are FastAPI/React/Vite/LangGraph; **databases** are SQLite and ChromaDB; **external services** are market/fundamental/news/MFAPI/gold/forex/report-host/LLM APIs.
- **Unused/optional integrations:** Alpha Vantage is only active when configured/enabled; ChromaDB is optional and falls back to keyword retrieval; report downloads are disabled by default (`ALLOW_REPORT_DOWNLOAD=false`).

## MCP tool bridge

- Endpoint: `GET /api/mcp` (server info) and `POST /api/mcp` (JSON-RPC 2.0: initialize, ping, notifications/initialized, tools/list, tools/call).
- Authentication: same Bearer JWT as REST API; tools bind authenticated `user_id` through `ToolRuntime`, so MCP callers cannot pass or access another user's ID.
- Catalogue: all 19 tool definitions from `agents/advisory.py::TOOL_DEFINITIONS` with JSON input schemas; validation rejects unknown/missing/mistyped arguments.

