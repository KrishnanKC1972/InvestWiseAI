# 03 — Detailed Component Architecture

## 1. Frontend architecture

**Technology:** React 19.3, React Router 7, Vite 8, TypeScript 5.9, Recharts, Lucide icons, react-markdown (`frontend/package.json`).

```mermaid
flowchart TB
  main[main.tsx] --> App[App.tsx]
  App --> Auth[auth.tsx]
  App --> Layout[Layout.tsx]
  Layout --> Pages[Lazy pages]
  Pages --> APIClient[api.ts]
  Pages --> Components[ui.tsx / forms.tsx]
  Components --> Styles[styles.css]
  APIClient --> Backend[FastAPI /api/*]
```

| Concern | Implementation | Files |
|---|---|---|
| Entry point/root | React root, StrictMode, BrowserRouter, AuthProvider | `frontend/src/main.tsx` |
| Routing | Lazy page imports + protected route wrapper | `frontend/src/App.tsx` |
| Auth/session | Token/user stored in localStorage keys `investwise_token`, `investwise_user`; unauthorized event handling | `auth.tsx`, `api.ts` |
| API client | `api()` builds Authorization header, sets JSON content type, parses JSON/text, formats FastAPI validation errors | `api.ts` |
| Feature pages | Dashboard, Portfolio, Broker Import, Consolidated Portfolio, Mutual Funds, Properties, Other Assets, Loans, Retirement, Wealth/Financial Health, Long-Term 30, Stock Detail, Schemes, Chat, Profile, Architecture | `pages/*.tsx` |
| Shared UI | `Loading`, `ErrorBanner`, `Notice`, `EmptyState`, `Badge`, `MetricGrid`, `FormGrid`, `FormField` | `components/ui.tsx`, `components/forms.tsx` |
| Floating advisor | Bottom-right context-aware quick chat linked into chat API | `components/FloatingAdvisor.tsx` |
| Styling | Single design-system stylesheet with responsive layouts, diagram/print styles | `styles.css` |

## 2. Backend architecture

**Technology:** FastAPI 0.165, Uvicorn, Pydantic 2.14, SQLite via `sqlite3`, PyJWT, pandas/openpyxl/xlrd, pypdf, reportlab, httpx, yfinance, LangGraph 1.2, langchain-core, optional ChromaDB (`backend/requirements.txt`).

### 2.1 Entry points and middleware

- `backend/app/main.py` defines the FastAPI app with lifespan `init_db()` + `seed_demo(conn)`.
- Middleware performs request ID creation, in-memory per-IP rate limiting (`RATE_LIMIT_PER_MINUTE`, default 180/min), security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Cache-Control`), request timing/status logging, and CORS.
- Router registration covers auth, profile, portfolio, market, analysis, news, reports, schemes, dashboard, chat, system, long-term, mutual-funds, assets, insurance, loans, retirement, wealth, properties, and broker-portfolio.
- `/api/health`, `/api/meta`, `/docs` (OpenAPI), and SPA mount are provided.

### 2.2 API routers

| Router | Endpoint prefix | Main responsibilities |
|---|---|---|
| `auth.py` | `/api/auth` | register, login, me, password-confirmed account deletion |
| `profile.py` | `/api/profile` | questionnaire, profile get/save, assessment history |
| `portfolio.py` | `/api/portfolio` | holdings CRUD/bulk delete, sale recording, realized gains, CSV/Zerodha import |
| `market.py` | `/api/market` | quote, history, corporate actions, indices, benchmark, provider status |
| `analysis.py` | `/api/analysis` | metrics, portfolio analysis, stock analysis/risk/recommendation/fundamentals/quote |
| `news.py` | `/api/news` | portfolio and per-symbol news |
| `reports.py` | `/api/reports` | list/search/ask/manifest/download/upload/fetch/sync/reindex/delete reports |
| `schemes.py` | `/api/schemes` | scheme list/compare based on profile suitability |
| `dashboard.py` | `/api/dashboard` | aggregated dashboard read model |
| `chat.py` | `/api/chat` | conversations, history, advisory question/answer + persistence |
| `system.py` | `/api/system` | status/provider/LLM/tool catalog, user audit trail |
| `long_term.py` | `/api/long-term` | long-term fundamental screen and refresh |
| `mutual_funds.py` | `/api/mutual-funds` | summary/holdings/search/import preview-commit/NAV refresh/bulk-delete/CRUD |
| `assets.py` | `/api/assets` + `/gold-rate` | other assets CRUD/summary, gold rate lookup |
| `insurance.py` | `/api/insurance` | insurance policy CRUD/summary |
| `loans.py` | `/api/loans` | loan CRUD/summary |
| `retirement.py` | `/api/retirement` | profile, what-if calculation, pension CRUD |
| `wealth.py` | `/api/wealth` | financial health, snapshots, AI plan, Excel/PDF reports |
| `properties.py` | `/api/properties` | property CRUD, valuations, summary |
| `broker_portfolio.py` | `/api/brokers`, `/api/broker-accounts`, `/api/broker-imports`, `/api/broker-portfolio` | broker metadata, preview/commit imports, history, original statement download, consolidated portfolio |

### 2.3 Service layer map

```mermaid
flowchart LR
  R[Routers] --> AuthS[auth/profile services<br/>risk.py]
  R --> MarketS[market_data.py / fundamentals.py / news.py]
  R --> PortfolioS[portfolio.py / mutual_funds.py / broker_portfolio.py / broker_parsers.py]
  R --> WealthS[wealth.py / assets.py / insurance.py / properties.py / loans.py / retirement.py]
  R --> RagS[reports.py / agentic_rag.py / vector_store.py]
  R --> AdS[agents/advisory.py / agents/llm.py]
  MarketS --> Cache[(cache files + in-memory caches)]
  PortfolioS --> SQL[(SQLite)]
  WealthS --> SQL
  WealthS --> Cache
  RagS --> SQL
  RagS --> Chroma[(ChromaDB)]
  RagS --> ReportFiles[(report files)]
  AdS --> SQL
  AdS --> LLM[llm.py]
```

| Service | Responsibility | Key notes |
|---|---|---|
| `market_data.py` | yfinance/demo quote/history/actions/indices/benchmark, provider status, disk+memory caches | Labels simulated/delayed/stale/unavailable; never labels demo as live |
| `fundamentals.py` | yfinance/Alpha Vantage/seed fundamentals, ratio calculation, cache, `cached_dividend_yield` | Provider-aware disk path; missing values stay null |
| `news.py` | news provider/demo headlines, dedupe, keyword sentiment/severity classification | Classification is not fact verification |
| `portfolio.py` | CSV/Zerodha holdings parsing, valuation, allocation, concentration/HHI, benchmark, sale/realised helpers | Values use labelled quotes or statement values |
| `risk.py` | seven-question tolerance + objective capacity scoring, category rationale | Deterministic |
| `analysis.py` | stock risk dimensions, evidence, suitability, research classification | Rule-based scoring, not LLM |
| `schemes.py` | instrument comparison and suitability scoring | Reference/illustrative data |
| `mutual_funds.py` | fund CRUD, upload parsing, MFAPI search/fetch, ISIN/NAV matching, NAV metrics/XIRR, overlap/suitability, NAV refresh | Uses MFAPI and disk cache |
| `broker_portfolio.py` + `broker_parsers.py` | multi-broker statement parsing (ICICI/Zerodha/Groww/Angel One/Upstox/HDFC Securities/Other), preview/commit reconciliation, duplicate protection, import history, consolidated views | Preview-before-commit; stores pending/original statements privately |
| `assets.py` | Other asset types: FD/savings/EPF/PPF/VPF/ULIP/gold/unlisted shares/hospital/commercial/other; derived gold value; analytics | Excludes real estate (Properties module) and legacy migrated real estate |
| `insurance.py` | health/life/ULIP/endowment/money-back/annuity policies, premium/cover/investment values, analysis, summary | Protection-only policies excluded from net worth; investment current value included |
| `properties.py` | property CRUD, ownership analytics, linked/manual loans, valuation history; legacy migration handling | Prefers maintained properties over auto-migrated legacy rows |
| `loans.py` | loan CRUD, EMI/amortization/ratio analysis, recommendations | Uses income context from retirement/profile |
| `retirement.py` | profile, pensions, deterministic accumulation/depletion scenarios, spouse income duration, sensitivities | Educational projections with assumptions |
| `wealth.py` | consolidated financial health, allocation analysis/LLM refinement, executive summary, snapshots, AI plan, dividend estimate, PDF/Excel report generation orchestration | Central aggregation and heavy computation module |
| `reports.py` | PDF hash/extract/chunk/index/save/search/download/delete, manifest sync, reindex | `CHUNK_SIZE=1200`, `CHUNK_OVERLAP=180` |
| `agentic_rag.py` | query planning, retrieval merge/verify/latest-FY boost, synthesis, citations | Deterministic planner + optional LLM synthesis |
| `vector_store.py` | Chroma client/collection, deterministic 384-dim hashed embedding, index/delete/search/stats | Optional dependency; keyword fallback when unavailable |
| `gold_rate.py` | live XAU/USD + USD/INR quote, LLM JSON extraction, 6h cache, fallback reference rate | External APIs plus LLM call site |
| `finance_math.py` | dates, masking/hashing, CAGR/XIRR, future value/SIP, EMI/amortization helpers | Shared deterministic helpers |
| `dashboard.py` | parallel stock analysis aggregation, risk distribution, review queue, news, schemes, indicators | Uses `ThreadPoolExecutor` max 4 |
| `long_term.py` | scored long-term screen with provider data and disk cache | Uses worker pool; cache TTL configurable |

## 3. Agents and LLM call sites

| Component | Type | Source | Purpose |
|---|---|---|---|
| Advisory agent | LangGraph StateGraph | `agents/advisory.py` | Orchestrate guard → plan → tool dispatch → compose with citations/memory |
| AgenticRAG | Retrieval/synthesis pipeline | `services/agentic_rag.py` | Plan/retrieve/verify/cite over user annual reports |
| Prompt/provider layer | Shared LLM adapter | `agents/llm.py` | Provider chain, retries, cooldown, fallback |
| Allocation analyst | LLM call site | `services/wealth.py` `_build_allocation_analysis` | Refine computed allocation bullets/opinion as JSON, cached 1h |
| AI financial-plan commentary | LLM call site | `services/wealth.py` `build_ai_plan` | Optional plain-language health commentary |
| Gold rate extractor | LLM call site | `services/gold_rate.py` | Extract/format 24K rate using live quote context |

## 4. Storage and integration components

| Store/integration | Technology | Scope |
|---|---|---|
| Operational DB | SQLite (`backend/data/app.db`), WAL mode, foreign keys enabled | Users, profiles, holdings, MF, assets, insurance, properties, loans, pensions, retirement, broker accounts/imports/transactions, reports/chunks, chat, wealth snapshots, audit logs |
| Vector DB | ChromaDB persistent client (`backend/data/chroma`), collection `annual_report_chunks` | Report chunks with user/report/symbol/FY/section/page/source metadata; cosine space |
| Report files | Local filesystem | `data/users/<user_id>/portfolios/reports/<SYMBOL>/<FY>/` |
| Broker statements | Local filesystem | `data/statements/<user_id>/` with pending/promoted files and ownership checks |
| Provider caches | Local disk + memory | `data/cache/{market,fundamentals,news,mfapi}`, plus long-term/gold/Alpha Vantage usage caches |
| External market/data | yfinance, optional Alpha Vantage, MFAPI, news provider | Quotes, history, actions, fundamentals, NAV/scheme data, headlines |
| External AI | Gemini/Groq/OpenRouter/OpenAI-compatible via httpx | Grounded text synthesis/extraction where configured |
| Document download | httpx with allowlist, retries, `%PDF`/hash checks | Only when `ALLOW_REPORT_DOWNLOAD=true` and host allowed |

## 5. Component dependency diagram

See `02_High_Level_Architecture.md` for the repository-wide dependency diagram. Key dependency rules verified in code:

- Routers depend on `db_dependency`, `get_current_user`, schemas, and services; no router imports another router directly (exception: schemes compare delegates to local endpoint function).
- Services depend on `config`, `finance_math`, provider adapters, DB connection passed as argument, and filesystem paths. Most services do not own a DB connection; routers provide `conn`.
- Agents receive `conn` and `user_id` from `chat.py` and build per-request tool closures; they do not accept arbitrary user IDs from request bodies.
- `agentic_rag` depends on `vector_store` and `llm.generate`; `reports` depends on `agentic_rag` and `vector_store`.
- `wealth` depends on many domain service summaries and `llm.generate` for optional LLM refinement/commentary.
