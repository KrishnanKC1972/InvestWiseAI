# 02 — High-Level Architecture

## 1. System context

InvestWise AI is a research-first financial planning and portfolio intelligence application for Indian investors. Users authenticate, record holdings and financial data, import broker statements, upload or sync annual reports, ask grounded advisory questions, and view financial-health, retirement, mutual-fund, insurance, property, and asset analytics.

```mermaid
flowchart LR
  U[Investor / Browser] -->|HTTPS / REST JSON or SPA static assets| FE[React 19 + Vite SPA]
  FE -->|Bearer JWT /api/*| API[FastAPI application]
  API --> AUTH[Auth & profile services]
  API --> DOM[Deterministic domain services]
  API --> AGENT[LangGraph advisory agent]
  API --> RAG[AgenticRAG pipeline]
  API --> REPORT[Report & wealth report services]
  API --> DB[(SQLite app.db)]
  API --> FS[(Local file stores<br/>reports, statements, caches)]
  RAG --> VDB[(ChromaDB local vector index)]
  AGENT --> LLM[LLM provider chain<br/>Gemini / Groq / OpenRouter / OpenAI-compatible]
  RAG --> LLM
  DOM --> LLM
  DOM --> EXT[External market, MF, news, fundamentals, gold/forex, report hosts]
  API --> EXT
  API --> VDB
```

## 2. High-level architecture diagram

```mermaid
flowchart TB
  subgraph Client["Presentation Layer"]
    SPA["React SPA<br/>frontend/src"]
    Pages["Pages: Dashboard, Wealth, Portfolio, Broker Import, Mutual Funds,<br/>Properties, Other Assets, Loans, Retirement, Architecture, Chat, etc."]
    APIClient["api.ts fetch wrapper<br/>Bearer token + typed errors"]
    SPA --> Pages --> APIClient
  end

  subgraph API["API Boundary — backend/app/main.py"]
    Routers["20 FastAPI routers<br/>/api/auth, /portfolio, /analysis, /chat, /reports, /wealth, ..."]
    Middleware["CORS, security headers,<br/>request ID, rate limiting"]
    Static["SPAStaticFiles<br/>serves frontend/dist if present"]
  end

  subgraph Domain["Deterministic Domain Services"]
    Portfolio["portfolio / market_data / fundamentals / news"]
    Risk["risk / analysis / schemes"]
    Planning["wealth / retirement / insurance / assets / properties / loans"]
    Broker["broker_portfolio / broker_parsers / mutual_funds"]
    RagReport["reports / vector_store / agentic_rag"]
  end

  subgraph AI["LLM & Agentic Layer"]
    Advisory["LangGraph advisory agent<br/>guard → plan → tools → compose"]
    LLM["llm.py provider chain<br/>retries, cooldown, fallback"]
    Alloc["wealth.py allocation analyst<br/>(LLM JSON refinement, cached)"]
    Gold["gold_rate.py LLM extractor<br/>+ live quote fallback"]
  end

  subgraph Data["State & Evidence"]
    SQLite[("SQLite app.db")]
    Chroma[("ChromaDB annual_report_chunks")]
    Files[("data/users, statements, cache")]
    Mem["In-memory caches /<br/>LangGraph MemorySaver"]
  end

  Client --> Middleware --> Routers
  Routers --> Domain
  Routers --> Advisory
  Routers --> RagReport
  Portfolio --> EXT["External APIs / yfinance / MFAPI / news / gold"]
  RagReport --> Chroma
  Advisory --> LLM
  RagReport --> LLM
  Alloc --> LLM
  Gold --> LLM
  Domain --> SQLite
  Domain --> Files
  Advisory --> SQLite
  Advisory --> Mem
  Alloc --> Mem
```

## 3. Logical architecture

| Logical layer | Responsibilities | Primary files |
|---|---|---|
| Presentation | Route protection, auth session, dashboard/charts/forms/chat, formatting, architecture reference | `frontend/src/App.tsx`, `pages/*`, `components/*`, `api.ts`, `auth.tsx`, `types.ts`, `styles.css` |
| API boundary | REST endpoints, validation, dependency injection, rate limit/security headers, SPA hosting | `backend/app/main.py`, `routers/*.py`, `schemas.py`, `deps.py` |
| Identity/security | PBKDF2 password hashing, HS256 JWT issue/verify, bearer auth, audit logging | `security.py`, `deps.py`, `routers/auth.py` |
| Deterministic domain | Market quotes, holdings valuation, allocation/HHI, fundamentals/ratios, risk, recommendations, schemes, mutual funds, broker imports, wealth/retirement/insurance/assets/properties/loans | `services/*.py` |
| LLM/agentic | LangGraph advisory state machine, tool dispatch, AgenticRAG planning/retrieval/synthesis, LLM refinement/extraction, provider fallback | `agents/advisory.py`, `agents/llm.py`, `services/agentic_rag.py`, `services/vector_store.py`, `services/gold_rate.py`, `services/wealth.py` |
| Evidence/storage | SQLite tables, ChromaDB collection, report/cache/statement files | `db.py`, `data/` |

## 4. Physical / deployment architecture (as implemented)

```mermaid
flowchart LR
  DevBrowser["Browser<br/>localhost:5173 or backend origin"] -->|Vite dev proxy /api -> 127.0.0.1:8000| Vite["Vite dev server :5173"]
  DevBrowser -->|production: HTTP :8000| FastAPI["Uvicorn + FastAPI process :8000"]
  Vite --> FastAPI
  FastAPI --> SQLiteFile[("backend/data/app.db")]
  FastAPI --> ReportFiles[("backend/data/users/<user_id>/portfolios/reports")]
  FastAPI --> StatementFiles[("backend/data/statements/<user_id>")]
  FastAPI --> CacheFiles[("backend/data/cache/{market,fundamentals,news,mfapi}")]
  FastAPI --> ChromaDir[("backend/data/chroma")]
  FastAPI --> Internet["External HTTPS providers<br/>Yahoo Finance / Alpha Vantage / MFAPI / report hosts / gold/forex / LLM APIs"]
```

**Deployment observations**

- `start.ps1` starts `uvicorn app.main:app --app-dir backend --reload --port 8000` using the project-root `.venv`.
- `frontend/vite.config.ts` proxies `/api` to `http://127.0.0.1:8000` for local dev.
- `main.py` mounts `frontend/dist` with SPA fallback when the build directory exists.
- No container, Helm, Kubernetes, Terraform, or CI deployment manifests were found in the repository.
- Runtime state is local to the backend host: SQLite, local files, and local Chroma directory.

## 5. Component dependency diagram

```mermaid
flowchart TB
  main[main.py] --> routers[Routers]
  main --> db[db.py]
  main --> seed[seed.py]
  routers --> deps[deps.py]
  routers --> schemas[schemas.py]
  routers --> services[Domain services]
  routers --> agents[Agents]
  deps --> security[security.py]
  deps --> db
  services --> config[config.py]
  services --> finance_math[finance_math.py]
  services --> market_data[market_data.py]
  services --> fundamentals[fundamentals.py]
  services --> news[news.py]
  services --> portfolio[portfolio.py]
  services --> analysis[analysis.py]
  services --> schemes[schemes.py]
  services --> mf[mutual_funds.py]
  services --> broker[broker_portfolio.py / broker_parsers.py]
  services --> wealth[wealth.py]
  services --> retirement[retirement.py]
  services --> insurance[insurance.py]
  services --> assets[assets.py]
  services --> properties[properties.py]
  services --> loans[loans.py]
  agents --> advisory[advisory.py]
  agents --> llm[llm.py]
  advisory --> llm
  advisory --> services
  services --> vector_store[vector_store.py]
  services --> agentic_rag[agentic_rag.py]
  services --> reports[reports.py]
  agentic_rag --> vector_store
  agentic_rag --> llm
  gold_rate[gold_rate.py] --> llm
  wealth --> llm
  services --> db
  services --> files[(Local cache/files)]
  db --> sqlite[(SQLite app.db)]
  vector_store --> chroma[(ChromaDB)]
```

## 6. Major component responsibilities

| Component | Responsibility | Key evidence |
|---|---|---|
| `frontend/src/App.tsx`, `components/Layout.tsx` | Lazy route map, protected shell, navigation, titles, floating advisor | `App.tsx`, `Layout.tsx` |
| `frontend/src/api.ts`, `auth.tsx` | Fetch wrapper, bearer token, typed API errors, login/session state | `api.ts`, `auth.tsx` |
| `backend/app/main.py` | App lifecycle, DB init/seed, CORS, middleware, router registration, health/meta, SPA mount | `main.py` |
| `backend/app/db.py` | SQLite schema creation, additive migrations, connection/dependency helpers | `db.py` |
| `backend/app/routers/*.py` | REST contracts, validation, auth dependencies, audit calls, service delegation | 20 router modules |
| `backend/app/services/*.py` | Deterministic business logic, data providers, parsers, reports, wealth/retirement/insurance, AgenticRAG/vector store | Service modules |
| `backend/app/agents/advisory.py` | LangGraph graph, state, tool closures, citations, deterministic answer, chat workflow | `advisory.py` |
| `backend/app/agents/llm.py` | Multi-provider LLM HTTP adapters, retry/backoff, cooldown, provider availability | `llm.py` |
| `backend/data/app.db` | User/profile/holdings/MF/assets/insurance/properties/loans/retirement/imports/reports/chat/audit state | `db.py` schema |
| `backend/data/chroma` | Persistent ChromaDB collection `annual_report_chunks` | `vector_store.py` |
