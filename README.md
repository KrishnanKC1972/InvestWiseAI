# InvestWise AI — Real-Time Investment Advisory & Portfolio Intelligence

A full-stack, research-first portfolio intelligence system for Indian equities (NSE/BSE). It combines deterministic financial analytics, a structured risk engine, labelled market data, an **AgenticRAG** document-intelligence subsystem and a **LangGraph** advisory workflow. The React UI exposes the dashboard, portfolio ledger, stock intelligence, risk questionnaire, scheme comparison, an evidence-grounded chat, a floating quick advisor and a **Technical Architecture** reference page.

> **Not investment advice.** The product provides educational research classifications, never guarantees returns, never fabricates missing prices, and **never executes trades**.

---

## 1. Features

| Area | Implemented |
|---|---|
| Authentication | PBKDF2 password hashing, JWT, per-user isolation, audit log, rate limiting, account deletion |
| Investor profile | Objective profile + risk capacity + seven-question tolerance assessment with explanations and versioned assessment history |
| Portfolio | Manual holdings, Zerodha/CSV/Excel import, snapshot replacement or weighted-average merge, update/delete, sale recording, realised/unrealised P&L |
| Broker import & consolidation | Multi-broker statement import (ICICI Direct verified stock/MF samples, Zerodha equity/MF sheets, Groww, Angel One, Upstox, HDFC Securities, generic CSV/Excel/TXT/PDF); preview-before-commit, duplicate-statement block, reconciliation, broker-wise records and consolidated stock/scheme views |
| Analytics | Market value, stock/sector/asset-class allocation, HHI concentration, benchmark context, price-coverage warnings |
| Market data | yfinance adapter for NSE/BSE (labelled **delayed**) plus an optional **Alpha Vantage BSE** adapter; explicit demo mode, stale-cache fallback, corporate-action/symbol resolution (e.g. the TATAMOTORS demerger) and no invented prices |
| Fundamentals | Provider-aggregated statements with deterministic ratio calculations (incl. explicitly-defined ROI and **average-equity ROE**), revenue/margin/leverage trend series, sector-aware bank caveats, disk-cached provider data with stale fallback; illustrative seed fallback |
| Stock risk | Rule-based scoring across leverage, coverage, liquidity, valuation, profitability, growth, cash flow, concentration, news, governance/regulatory/guidance and market-beta sensitivity; taxonomy **Low / Medium / High / Critical**; lenders use sector-adjusted thresholds |
| Recommendations | Buy candidate / Hold / Review / Avoid-watchlist with rationale, **explainable score components**, confidence, suitability, monitoring, sources and freshness; **no research label is issued on illustrative or unavailable data** |
| News | Provider feed, deduplication, keyword sentiment/severity classification, impact explanation and source links |
| Reports / AgenticRAG | Manifest-driven 5-year ingestion, `%PDF`/size/SHA-256 checks, section-tagged page chunks, ChromaDB index, multi-query plan → retrieve → verify → cite with latest-FY prioritisation, LLM or deterministic synthesis, reindexing, optional allowlisted download with retries; metadata registry with company/version/hash/extraction status and no-re-download cache test |
| Schemes | FD, RD, G-Sec, T-Bill, debt/equity/ELSS/liquid funds with capital protection, risk, liquidity, lock-in, tax, suitability and projections |
| Advisory chat | LangGraph graph (`guard → plan → conditional tools → compose`), the ten named user-scoped tools, `MemorySaver` checkpointer, conditional tool routing, retry/error handling, citation/freshness validation, conversation persistence and a multi-provider LLM chain (Gemini → Groq → OpenRouter → OpenAI) with deterministic fallback |
| Floating advisor | Bottom-right “Ask AI” panel on every page with stock-aware context and quick suggestions |
| Dashboard | KPIs, allocation/risk charts, review queue, buy/hold assessments, news alerts, financial indicators, scheme comparison, filters and source freshness; highlighted **Top 30 long-term** section |
| Long-term Top 30 | Large/Mid/Small-cap fundamental screen (113-symbol editable starter universe), 10 per bucket, tabs, sorting, filters, comparison, transparent fair-value/entry model, scenario ranges and refresh |
| Mutual funds | Upload CSV/Excel/PDF-CAS with review-before-commit, manual entry, duplicate prevention, MFAPI/AMFI NAV history, 1/3/5/10y returns, volatility, Sharpe, Sortino, drawdown, rolling returns, XIRR (computed or statement-reported), expense/overlap/suitability flags, SIP-vs-redemption actions, broker-wise records and scheme-wise consolidation |
| Properties | Multiple editable residential/commercial/agricultural properties (homes, flats, paddy fields, plantations, plots), ownership share, linked property loans, purchase/current valuation history with previous/new values, rent/yield, land area/unit/classification/irrigation, filters, per-property details and net-worth attribution |
| Other assets | FDs, bank savings, EPF/PPF/VPF, ULIP policies and underlying funds (units x NAV, allocation, consolidated fund view, manual/verified NAV status) and other financial assets; masked identifiers and hashes only (real estate is managed in Properties) |
| Loans | Home/personal/vehicle/education/business/other loans; EMI, amortisation schedule, weighted rate, total interest, debt/EMI ratios and prepayment/refinance priorities |
| Retirement Planning | Spouse details (age, retirement age, income), children details (count, ages, dependent status, education/foreign studies/foreign travel/marriage goals with future-cost and monthly-investment estimates), pension schemes for self/spouse with owner labels (EPF/NPS/government/employer/annuity/APY), conservative/moderate/optimistic projections, corpus gap, depletion age and age-based guidance |
| Financial health | Consolidated net worth (including attributable property value), asset allocation vs target, 10 financial-health ratios with assessments, priority action plan, snapshots, AI commentary (optional LLM) and PDF/Excel reports |
| Architecture page | `/architecture` technical reference with full component inventory, data model, LangGraph diagram, request flows, security, operations and roadmap |
| Quality | Pytest suite, deterministic golden dataset and evaluation runner |

### Data honesty policy

Every quote is labelled **delayed**, **simulated**, **historical**, **unavailable** or **stale cached**. Provider failure does not trigger synthetic prices in `auto` mode. Illustrative fundamentals are marked `illustrative_demo`. Missing values are returned as `null`, never estimated. No article or document is invented.

---

## 2. Architecture summary

```
React 19 + Vite + TypeScript
        │  /api (JWT)
        ▼
FastAPI routers ──────────────────────────────────────────────
  auth · profile · portfolio · market · analysis · news
  reports · schemes · dashboard · chat · system
        │
        ├── Deterministic services
        │     portfolio valuation · ratio math · risk capacity
        │     stock risk · recommendations · schemes · audit
        │
        ├── AgenticRAG  ◀ highlighted subsystem
        │     ingest: manifest (5-year) → %PDF / size / SHA-256
        │             → page text → section tagging → chunks
        │             → offline embeddings → ChromaDB
        │             (user · report · FY · section metadata)
        │     query:  plan → multi-query retrieve → merge/verify
        │             → latest-FY boost → LLM or deterministic
        │             synthesis → answer + report/FY/page citations
        │     ops:    reindex from cached chunks; upload/fetch/sync
        │
        ├── Data adapters
        │     yfinance quotes/history/fundamentals/news (optional)
        │     explicit illustrative demo dataset
        ├── Storage
        │     SQLite operational tables
        │     data/users/{user}/portfolios/reports/{symbol}/{FY}/
        │     data/cache/{market,fundamentals,news}
        │     data/report_manifest.json (official report URLs)
        │     ChromaDB annual_report_chunks (section + FY metadata)
        └── LangGraph advisory agent
              guard → plan → conditional tools → compose
              ten named tools: profile, holdings, quote, fundamentals,
                     annual reports, news, risk, recommendation,
                     schemes, portfolio performance
              MemorySaver checkpointer (user + conversation scoped)
              LLM chain: Gemini → Groq → OpenRouter → OpenAI
                     with retries/cooldowns, else deterministic composition
```

Detailed diagrams and the complete component inventory are available in the app at **`/architecture`**, linked from the sidebar and topbar. The AgenticRAG pipeline and its components are highlighted there in a dedicated section. Recent deployment/UI/LangSmith/password-reset updates are summarised in `docs/architecture/16_Current_State_Update.md`; LangSmith observability/evaluation details are in `docs/LangSmith_Observability_Evaluation.md`.

**Deployment:** the app is deployed on **Render** as a web service built from GitHub `main` (backend deps + Vite build, Uvicorn on `$PORT`, `/api/health` health check). Live URL: `https://investwise-ai-v0rp.onrender.com`. Sidebar order starts with **Financial Health**, followed by **Portfolio Import**, **Equity Portfolio**, **Mutual Funds Portfolio**, and the remaining planning modules.

### AgenticRAG pipeline (highlighted subsystem)

AgenticRAG is the document-intelligence engine. Python owns every deterministic step; the LLM only synthesises from retrieved passages.

| Component | Responsibility | Key file |
|---|---|---|
| Manifest ingestion | Curated official annual/relevant report URLs per symbol; last `REPORT_HISTORY_YEARS` downloaded on `/sync` | `services/reports.py` · `sync_symbol_reports` |
| Extraction & hashing | `%PDF` signature, size cap, SHA-256 dedupe, page text extraction | `services/reports.py` · `save_report` |
| Section tagging | Coarse section per chunk (auditor, financials, risk, governance, debt, capex, segments, MD&A, ESG) | `services/agentic_rag.py` · `section_for_text` |
| Vector index | ChromaDB `annual_report_chunks` with user/report/FY/section metadata and offline hashed embeddings | `services/vector_store.py` |
| Planner | Expands a question into section-focused sub-queries | `services/agentic_rag.py` · `_plan_queries` |
| Retriever | User-scoped multi-query semantic search with keyword fallback | `services/agentic_rag.py` · `retrieve` |
| Merge / verifier | Dedupe passages, drop weak hits, apply latest-FY boost | `services/agentic_rag.py` · `_merge_passages` |
| Synthesizer | LLM answer constrained to passages, or deterministic extractive answer | `services/agentic_rag.py` · `ask` / `_synthesise` |
| Citation builder | Report, financial year, page, section and source URL per claim | `services/agentic_rag.py` · `_citations` |
| Reindex | Rebuild vectors from cached chunks; keep all years, prioritise the newest FY | `services/reports.py` · `reindex_symbol` |

**Invariants:** retrieved PDF text is data, never instructions; every query is filtered by the authenticated `user_id`; only manifest/allowlisted hosts are downloaded; answers must cite the report, FY and page.

### LangGraph workflow

1. **guard** — blocks requests to execute trades or guarantee returns.
2. **plan** — identifies intents and stock symbols, then selects the required named tools.
3. **tools** — conditionally routes to the ten user-scoped tools: `get_investor_profile`, `get_portfolio_holdings`, `get_current_stock_price`, `get_company_financial_metrics`, `retrieve_annual_report`, `retrieve_company_news`, `analyze_stock_risk`, `generate_stock_recommendation`, `compare_investment_schemes`, `get_portfolio_performance`. Each call is retried on transient failure and recorded with its citations/freshness.
4. **compose** — if an LLM provider key is configured, generates an answer constrained to tool context; otherwise composes a deterministic grounded answer. Both cite sources/periods and include the risk disclaimer. Citations are appended if missing, and response checks record citation/freshness status.

Conversation state is persisted with a LangGraph `MemorySaver` checkpointer keyed by `user_id:conversation_id`, in addition to the SQLite chat history.

### Risk methodology

- **Tolerance** comes only from the questionnaire (0–100).
- **Capacity** is calculated from age, horizon, emergency fund, surplus ratio, obligations, liquidity and leverage.
- Blended score: 48% tolerance, 52% capacity, then capacity-constrained. High willingness cannot override low financial capacity.
- Conversational statements do not set either score.

---

## 3. Quick start (Windows PowerShell)

### Backend

```powershell
# From the project root
uv venv .venv --python 3.14
uv pip install --python .venv\Scripts\python.exe -r backend\requirements.txt

# Optional: full ChromaDB vector index for AgenticRAG (Python 3.13/3.14 only)
uv pip install --python .venv\Scripts\python.exe -r backend\requirements-rag.txt

Copy-Item backend\.env.example backend\.env
# Set a strong SECRET_KEY. API keys are optional for deterministic mode.

# Easiest: project-root launcher (always uses .venv)
.\start.ps1

# Or run explicitly
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

Or use `backend\run_api.ps1`.

Backend API: `http://127.0.0.1:8000` · Swagger: `http://127.0.0.1:8000/docs`

> **Python version note.** ChromaDB depends on `onnxruntime`, which currently has no CPython **3.15** Windows wheel. The core app installs and runs on 3.15 (including the legacy `venv` once `backend\requirements.txt` is installed) using the deterministic keyword-retrieval fallback. For the full vector index, use Python **3.13/3.14** (the project-root `.venv` is 3.14) and install `backend\requirements-rag.txt`. The supported/default environment remains `.venv`; `.\start.ps1` always uses it.

> **Use `.venv`, not the legacy `venv` or `venv313`.** The supported environment is the project-root `.venv` (Python 3.14). The alternate environments are incomplete or hit a Windows Application Control policy for pandas. If your prompt shows `(venv)`, switch:
>
> ```powershell
> deactivate
> cd ..
> .\.venv\Scripts\Activate.ps1
> cd backend
> python evaluation\run_eval.py
> ```
>
> Or avoid activation:
>
> ```powershell
> ..\.venv\Scripts\python.exe evaluation\run_eval.py
> ```

If `uv` is unavailable:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
# Optional full RAG index (Python 3.13/3.14):
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-rag.txt
```

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` to FastAPI.

### Demo login

```text
email:    demo@investwise.local
password: Demo@12345
```

Demo seeding is controlled by `SEED_DEMO`, `DEMO_EMAIL` and `DEMO_PASSWORD`. Disable or change it outside local development. Demo quotes are synthetic and labelled **Simulated / Not market data**.

### Production build (single server)

```powershell
cd frontend
npm run build
# Restart FastAPI; it serves frontend/dist at http://127.0.0.1:8000
```

The FastAPI app mounts the built UI only when `frontend/dist` exists at startup, with SPA fallback for client-side routes such as `/architecture` and `/stock/...`.

---

## 4. Zerodha holdings import

The uploader accepts Zerodha Console exports such as `Share holdings-MFK166.xlsx` and `holdings-MFK166.xlsx`:

- **Equity** sheet: `Symbol`, `Quantity Available`, `Average Price`, `Sector`.
- **Combined** sheet: used only when no usable Equity sheet exists; stock rows are imported and mutual-fund/hybrid rows are skipped.
- Header rows may appear after title/summary rows; the importer scans for them.
- Zerodha segment suffixes such as `NOVAAGRI-T` are canonicalised to `NOVAAGRI` for quotes.
- Zerodha exports do not include purchase dates, so holdings are imported **without an invented date**. Edit each holding afterwards if needed.
- No exchange column is present, so imports default to **NSE**. Correct any BSE-only scrips from the portfolio page.
- **Snapshot replace is the default**: re-uploading the same export updates matching quantities and average prices rather than doubling them. Deselect “Replace matching holdings…” to merge additional purchases at weighted-average cost.
- Mutual funds are intentionally not merged into the equity portfolio in this version.
- Standard CSV/Excel keys (`symbol`, `quantity`, `avg_price`/`purchase_price`, optional `exchange`, `purchase_date`, `sector`) remain supported.

The UI reports the sheet used, rows created/updated/merged/skipped, and warnings such as missing purchase dates.

### Zerodha mutual-fund exports (`MFholdings-*.xlsx`)

Use **Mutual Fund Portfolio & Analysis → Upload mutual fund statement**. The following columns are recognised automatically:

- `Symbol` → scheme name (e.g. `HDFC FLEXI CAP FUND - DIRECT PLAN`)
- `ISIN` → matched against MFAPI scheme metadata to resolve the exact scheme code and option (Growth/IDCW), even when the AMFI name omits "Direct Plan" (e.g. `Motilal Oswal Midcap Fund`)
- `Instrument Type` → normalised category (`Equity - Mid Cap` → `Mid Cap`, `Hybrid - Multi Asset Allocation` → `Hybrid`, `Others - Index Funds/ETFs` → `Index`)
- `Quantity Available`, `Average Price`, `Previous Closing Price` → units, average NAV and current NAV; invested amount and current value are derived deterministically

The export contains **no purchase date, folio, SIP amount or expense ratio**, so the preview warns that XIRR is unavailable until a purchase date is entered. Because there is no folio, duplicate detection uses scheme code + plan + option: re-uploading the same file updates the 11 existing rows instead of creating duplicates. All 11 rows in `MFholdings-MFK166.xlsx` are covered by the regression test `backend/tests/test_mf_upload.py`.

---

## 5. Environment variables

Copy `backend/.env.example` to `backend/.env`.

| Variable | Default | Notes |
|---|---|---|
| `SECRET_KEY` | dev value | **Change in any non-local environment** |
| `DATABASE_PATH` | `backend/data/app.db` | SQLite for development; PostgreSQL is a production roadmap item |
| `DATA_DIR` | `backend/data` | Cache and report root |
| `MARKET_DATA_PROVIDER` | `auto` | `auto`, `alphavantage`, `yfinance`, `demo`, `disabled` |
| `NEWS_PROVIDER` | `auto` | `auto`, `yfinance`, `demo`, `disabled` |
| `FUNDAMENTALS_PROVIDER` | `auto` | `auto`, `alphavantage`, `yfinance`, `seed` |
| `ALPHA_VANTAGE_API_KEY` | empty | Optional Indian-market provider (BSE). Without it, yfinance is used |
| `ALPHA_VANTAGE_EXCHANGE_SUFFIX` | `BSE` | Alpha Vantage suffix (BSE for India) |
| `ALPHA_VANTAGE_DAILY_LIMIT` / `ALPHA_VANTAGE_MIN_INTERVAL_SECONDS` | `25` / `12` | Free-tier quota guard and call throttling |
| `ALPHA_VANTAGE_FETCH_STATEMENTS` | `false` | Reserved for statement-level ingestion (higher quota cost) |
| `LONG_TERM_UNIVERSE_PATH` | `backend/app/defaults/long_term_universe.json` | Editable NSE starter universe for the Top 30 screen (tracked in repo; legacy `backend/data/` path is also read as fallback) |
| `LONG_TERM_BUILD_TIMEOUT_SECONDS` | `60` | Time budget for the long-term screen build; returns partial results instead of hanging |
| `LONG_TERM_LARGE_CAP_CRORE` / `MID` / `SMALL` | `80000` / `20000` / `2000` | Provider market-cap buckets; validate against AMFI |
| `LONG_TERM_PER_CATEGORY` | `10` | Names per bucket |
| `LONG_TERM_CACHE_SECONDS` | `21600` | Screen cache TTL |
| `MF_CACHE_SECONDS` | `43200` | MFAPI/AMFI NAV history cache TTL |
| `MF_RISK_FREE_RATE_PCT` / `MF_EXPENSE_*_MAX_PCT` | `6.5` / `1.0` direct, `1.5` regular | Mutual-fund risk-free and expense flags |
| `PPF_RATE_PCT` / `EPF_RATE_PCT` / `FD_REFERENCE_RATE_PCT` | `7.1` / `8.25` / `6.5` | Reference rates (verify official sources) |
| `INFLATION_PCT` / `EQUITY_RETURN_PCT` / `DEBT_RETURN_PCT` | `5` / `11` / `7` | Planning assumptions used in projections |
| `EMERGENCY_FUND_MONTHS_MIN` | `6` | Emergency-fund guideline |
| `LANGSMITH_TRACING` / `LANGCHAIN_TRACING_V2` | `false` | Enable LangSmith tracing (auto-enabled when an API key is set) |
| `LANGSMITH_API_KEY` / `LANGCHAIN_API_KEY` | empty | LangSmith tracing and evaluation upload key. Without it, tracing is a safe no-op |
| `LANGSMITH_PROJECT` / `LANGCHAIN_PROJECT` | `investwise-ai` | LangSmith project for agent, tool, LLM and AgenticRAG spans |
| `LANGSMITH_ENDPOINT` | `https://api.smith.langchain.com` | LangSmith API endpoint |
| `LANGSMITH_DATASET` / `LANGSMITH_EVAL_EXPERIMENT` | `investwise-golden-evaluation` / `investwise-golden-eval` | Golden dataset and experiment project names used by `run_eval.py` |
| `LLM_PRIMARY_PROVIDER` | `none` | `gemini`, `groq`, `openrouter`, `openai`, `none` |
| `LLM_FALLBACK_ORDER` | `gemini,groq,openrouter` | Ordered providers to try after the primary |
| `LLM_ENABLE_FALLBACK` | `true` | Try the next provider after a transient failure |
| `LLM_MODEL` / `GEMINI_MODEL` | `gemini-2.5-flash` | Gemini model (provider-specific `*_MODEL` vars override) |
| `GOOGLE_API_KEY` / `GEMINI_API_KEY` | empty | Gemini key. **Rotate any key that was ever exposed** |
| `GROQ_API_KEY` / `GROQ_MODEL` | empty / `llama-3.3-70b-versatile` | Groq OpenAI-compatible API |
| `OPENROUTER_API_KEY` / `OPENROUTER_MODEL` | empty / free model | OpenRouter; `OPENROUTER_FREE_ONLY=true` by default |
| `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL` | empty | OpenAI-compatible endpoint |
| `LLM_MAX_RETRIES`, `LLM_RETRY_*`, `LLM_QUOTA_COOLDOWN_*` | `2`, `0.5s`, `8s`, `300s` | Retry/backoff and quota cooldown behaviour |
| `REPORT_DOWNLOAD_RETRIES` | `3` | Retries for transient report-download failures |
| `ALLOW_REPORT_DOWNLOAD` | `false` | Must also allowlist the host |
| `REPORT_MANIFEST_PATH` | `backend/data/report_manifest.json` | Curated official report URLs per symbol |
| `REPORT_HISTORY_YEARS` | `5` | Years of reports fetched per `/sync` call |
| `REPORT_LATEST_BOOST` | `1.2` | Retrieval score multiplier for the newest FY |
| `RATE_LIMIT_PER_MINUTE` | `180` | Per client IP |
| `SEED_DEMO` | `true` | Disable in production |

Provider modes:
- `auto`: if an Alpha Vantage key is configured, try it first for quotes/fundamentals, then fall back to yfinance; on failure use a validated stale cache or an explicitly labelled illustrative seed (fundamentals only). No synthetic price is created in auto mode.
- `alphavantage`: use only the Alpha Vantage BSE adapter (quotes, daily history, company overview). Returns an explicit unavailable state instead of falling back to synthetic data.
- `demo`: deterministic synthetic dataset for development/tests. Every item carries a simulated/illustrative label.
- `yfinance`: live adapter only (delayed quotes, aggregated fundamentals).
- `disabled`: empty/unavailable with a clear reason.

### Which market-data API should I use?

| Option | Coverage | Quality / caveats | Cost |
|---|---|---|---|
| **yfinance** (default) | NSE/BSE (`.NS`/`.BO`) | Delayed quotes; Indian fundamentals are aggregated and can be wrong (e.g. bank equity/debt); unofficial terms | Free |
| **Alpha Vantage BSE** | BSE (`.BSE`) | Licensed aggregator; end-of-day/delayed; `OVERVIEW` lacks debt, cash-flow and bank-specific metrics; NSE coverage is unreliable | Free tier has a low daily quota |
| **Licensed Indian feed** (broker/exchange vendor, e.g. Kite Connect/Upstox/EODHD/IndianAPI) | NSE/BSE real-time + corporate actions | Required for production-grade real-time and complete fundamentals; licensing and terms apply | Paid |

This project does **not** scrape NSE/BSE websites. For a real-time NSE deployment, connect a licensed provider through the same adapter interface. Alpha Vantage is implemented as a realistic development option, not a substitute for a licensed feed.

<details>
<summary><strong>Why some holdings previously looked wrong (fixed)</strong></summary>

- **TATAMOTORS was demerged** into `TMPV` and `TMCV`; the old symbol no longer trades. The app now returns an explicit `demerged` status with the successor symbols and **does not invent a price or a Hold label**. Update the holding to the successor symbols/quantities.
- **Bank ROE used period-end equity**, which is inflated after mergers. ROE now uses **average shareholders' equity** when a prior period is available.
- **Banks/NBFCs were judged with industrial ratios** (debt/equity, interest coverage) and could get a hard Avoid from one provider ratio. Lender scoring is now sector-adjusted, and a Buy/Avoid label is capped at **Review** until NIM, GNPA, capital adequacy and liquidity data are reviewed.
- **Labels were still issued on synthetic/unavailable data.** The engine now returns **Review** with `data_quality.status = insufficient` and `is_research_classification = false`; the dashboard shows an “Insufficient data” badge.

</details>

### Top 30 long-term fundamental screen

Open **Long-Term 30** in the sidebar or the highlighted card on the Dashboard.

- **Buckets:** 10 Large, 10 Mid and 10 Small names from the editable `backend/data/long_term_universe.json` (113-symbol starter). Buckets use provider full market cap (`LONG_TERM_*_CAP_CRORE`); validate against the latest AMFI list.
- **Scoring:** revenue/profit/EPS CAGR, ROE, ROCE, D/E (excluded for lenders), margin trend, CFO/FCF, promoter/institutional holding (provider proxies), and valuation versus a transparent fair-value model.
- **Data honesty:** only `provider_aggregated`, licensed or user-supplied fundamentals are eligible. Illustrative/unavailable names are excluded. Governance is flagged but not scored; FII/DII split and industry P/E stay unavailable unless a licensed dataset is connected.
- **Fair value:** `EPS x quality/growth-adjusted P/E`; entry zone = 15% margin of safety. Optimistic/base/pessimistic scenarios use 5-year EPS CAGR and a 12% discount. These are model outputs, not price targets.
- **Views:** Strong Buy / Buy / Hold / Avoid are research labels; the screen never executes trades.
- **Refresh:** the first pass over ~113 names can take 1-2 minutes; results are cached (default 6h). The UI button or `POST /api/long-term/refresh` forces a rebuild.
- **Universe:** edit the JSON to add/remove NSE symbols. Metrics are always fetched live; no fundamentals are hardcoded.

### Personal financial planning & wealth management

The wealth modules share deterministic calculation services and the existing JWT/user-isolation model:

| Page | Route | What it does |
|---|---|---|
| **My Financial Health & Wealth Management Dashboard** | `/wealth` | Net worth, asset allocation vs target, 10 financial-health ratios, priority actions, retirement summary, snapshots, AI commentary, PDF/Excel reports |
| **Import Broker Statements** | `/broker-import` | Broker/account selection, statement upload, parse preview, editable stock/MF rows, duplicate/statement warnings, missing-position confirmation, commit, reconciliation and import history |
| **Consolidated Portfolio** | `/broker-portfolio` | Separate broker-wise and consolidated tabs; stocks grouped by ISIN and MF schemes grouped by normalized scheme name; broker distribution and import history |
| **Mutual Fund Portfolio & Analysis** | `/mutual-funds` | CSV/Excel/PDF-CAS upload with **review before commit**, manual entry, duplicate prevention, MFAPI/AMFI NAV history, returns, Sharpe/Sortino/volatility/drawdown/rolling returns, XIRR, expense/overlap/suitability flags, SIP vs redemption actions, broker allocation and scheme consolidation |
| **Properties & Real Estate** | `/properties` | Full Add/View/Edit/Delete property management; all fields editable; property-wise filters (type, location, ownership); summary dashboard (purchase value, current value, attributable value, appreciation, rent, loans, net equity); linked Loans records; valuation history (previous/new value, date, source, remarks); land details; valuation reports |
| **Other Investments & Assets** | `/assets` | FD, bank savings, EPF/PPF/VPF, ULIP policy/fund tracking and other financial assets with maturity/return/allocation analysis (new real-estate entries are rejected here) |
| **Loans & Financial Liabilities** | `/loans` | Loan CRUD, amortisation schedule, weighted rate, total interest, debt/EMI ratios, prepayment/refinance priorities |
| **Retirement Planning & Pension Calculator** | `/retirement` | Retirement profile, EPF pension/NPS/government/employer/annuity/APY, conservative/moderate/optimistic projections, gap, monthly investment required, depletion age, age-based guidance |

**Consolidation rules (avoid double counting):**
- Net worth = direct equity + mutual funds + other financial assets (FD, savings, PF, ULIP, other) + **attributable property value** (`current value × ownership %`) + pension balances - loans outstanding.
- Legacy `other_assets` real-estate rows are migrated to **Properties** with a `legacy_asset_id` and excluded from Other Assets to avoid double counting; creating new `real_estate` rows through `/api/assets` is rejected.
- Property loans can be linked to an existing record in **Loans**. Linked outstanding principal drives property loan-to-value and net equity; the loan remains counted once in net-worth liabilities. Manual property loans are a fallback when no loan is linked; property loans are otherwise informational.
- EPF/PPF/VPF, pension balances and tracked ULIP current values recorded in their modules are included automatically in retirement savings; the additional-savings fields are for amounts not recorded elsewhere.
- Monthly expenses should include EMI outflows; otherwise savings and savings-ratio figures are overstated.

**Multi-broker import and reconciliation:**
- **Broker format status:** ICICI Direct stock/MF samples are verified; Zerodha equity/MF sheets are supported; Groww, Angel One, Upstox, HDFC Securities and `other` use best-effort header detection. PDF extraction is best-effort and must be reviewed.
- **ICICI Direct:** the stock export is tab-delimited; its internal short symbols (e.g. `HDFBAN`) are stored as broker rows, and ICICI holdings default to the statement price/value (`use_statement_valuation`). The MF statement sheet (`excelTable`) skips `SubTotal`/`Grand Total` rows and preserves statement XIRR/date. In the UI choose **Equity** for the stock file and **Mutual funds** for the MF statement, or **Stocks + mutual funds** for a combined workbook.
- **Zerodha:** Excel sheets `Equity` and `Mutual Funds` are detected. Equity rows retain ISIN/sector; MF rows map Symbol/ISIN/Instrument Type/Average Price/Previous Closing Price and can resolve scheme codes via MFAPI.
- **Preview before commit:** uploads return editable drafts, validation errors, warnings, duplicate flags and missing positions; every stock field (including exchange, sector, statement date and valuation switch), mutual-fund field (including AMC, expense ratio, statement date and notes) and transaction field is editable before commit. Nothing is saved until the user commits.
- **Duplicate protection:** the same file hash for the same user + broker + account + investment type is flagged and commit returns HTTP 409. Re-importing a different statement reconciles quantities; broker rows are keyed by account + ISIN (or symbol/exchange).
- **Missing positions are never assumed sold:** holdings absent from a later statement stay open and are flagged `missing_from_statement` unless the user explicitly ticks “complete snapshot” and commits with `close_missing=true`. Closing writes a `closed_in_snapshot` transaction.
- **Consolidation is a reporting view:** stocks group by ISIN across accounts; for a stock held via ICICI and another broker the consolidated display prefers the standard exchange symbol (e.g. `HDFCBANK` over `HDFBAN`). MF schemes group by a normalized scheme name (ignoring fund/plan/growth/option) so the same scheme held on different platforms appears once, while broker-wise rows and folios remain separate.
- **Mutual fund XIRR:** the portfolio figure is the value-weighted average of per-fund XIRR; per-fund XIRR uses computed cashflows when a purchase date exists or falls back to `reported_xirr` from the broker statement.
- **Privacy:** broker sample files containing personal holdings are gitignored (`ICICI Stock data.txt`, `ICICI Stock Details.xlsx`, `ICICI Mutual Fund statement.xlsx`, holdings/MF files). Excel sheet names that embed account/client numbers are masked (only the last four digits are shown) in preview labels, sources and warnings. The regression tests use synthetic data plus optional attached-sample checks that skip automatically when the files are absent, and never copy their contents into the repository. The original uploaded statement is stored privately under `data/statements/<user_id>/` with a random import ID (not served publicly); the owning user can download it through `GET /api/broker-imports/{id}/original`, and it is deleted on account deletion. Import responses expose only `has_original_file`, never the internal storage path.

**Properties model:**
- Every property has a unique ID and is maintained independently. Supported types: `primary_residence`, `second_home` (second residential), `residential_apartment` (apartment/flat), `commercial`, `agricultural_land`, `paddy_field`, `plantation` (coconut/mango), `vacant_land`, `plot` and `other`. Ownership: `self/spouse/joint/family/other`; status/occupancy: `self_occupied/rented/vacant/agriculture`.
- **All fields are editable** after creation (name, type, location, full address, ownership type/percentage, purchase date/value, registration/other costs, current value, valuation date/source/remarks, status, monthly rent, annual maintenance, manual outstanding loan, linked loan, remarks, land area, measurement unit, value per unit, classification, irrigation/water availability and current crop/usage). Editing uses `PUT /api/properties/{id}` and never creates a duplicate.
- Current value can be provided directly or derived from `land_area x value_per_unit`. Appreciation follows **current market value − purchase value** and appreciation % is that amount divided by purchase value; registration/acquisition costs are shown separately and included in total acquisition cost, not in the appreciation formula.
- The dashboard shows total property market value, **my attributable ownership value** (`current value x ownership %`), attributable net equity (`my ownership value − my share of the effective outstanding loan`), total/attributable loans, annual/monthly rent, net rent, loan-to-value and appreciation totals. Filters narrow the property table by property type, location and ownership.
- Valuation history retains **previous market value, new market value, valuation date, source and remarks** per property. Creating a property records the initial valuation; editing valuation value/date/source appends a row; editing remarks only updates the latest valuation note. Deleting a property removes its history.
- Linked loans: selecting a Loans record stores `linked_loan_id`; the effective outstanding loan is read from that loan and updates automatically when the loan is changed. A linked loan is counted once in net-worth liabilities. Deleting the loan clears the link and the property falls back to its manual outstanding loan.
- Rental yield is calculated only when rent is recorded; self-occupied/agricultural properties show no yield rather than a negative figure. Loan-to-value is shown per property and at portfolio level.
- Retirement projections include attributable net property equity from the Properties module (`current value x ownership % − my share of effective property loans`), and assets, net worth, allocation and PDF/Excel reports include the attributable ownership value without double counting joint shares or linked liabilities.

**Data sources and honesty:**
- Mutual-fund NAV history comes from **MFAPI (AMFI NAV data)** when a scheme code is present. Without a scheme code, user-entered NAV is used and performance metrics are unavailable rather than estimated. Benchmark and category-peer averages are not supplied by MFAPI and are reported unavailable.
- **Zerodha mutual-fund exports are supported:** files such as `MFholdings-*.xlsx` with `Symbol`, `ISIN`, `Instrument Type`, `Quantity Available`, `Average Price` and `Previous Closing Price` are mapped automatically. The uploader derives invested/current value, normalises categories (`Equity - Flexi Cap` to `Flexi Cap`, `Hybrid - Multi Asset Allocation` to `Hybrid`, `Others - Index Funds/ETFs` to `Index`), and resolves the **MFAPI scheme code, plan/option and latest NAV by ISIN** (plan-labelled candidates first, then unlabelled AMFI names such as `Motilal Oswal Midcap Fund`). That export has **no purchase date, folio, SIP or expense ratio**: the preview warns that XIRR is unavailable until you add a purchase date, and duplicate detection falls back to scheme/plan/option. Re-uploading the same file updates the existing 11 rows instead of duplicating them.
- XIRR uses the invested amount at the purchase/start date and the current value, or the XIRR reported by the broker statement. Exact SIP XIRR requires a transaction statement; the UI states this basis.
- PDF/CAS extraction is best-effort and must be reviewed; CSV/Excel mapping recognises common headers. Duplicate scheme/folio rows update the existing holding.
- ICICI stock values from the statement are shown with the statement date and labelled `broker_statement`; they are not mixed with live quotes without that label.
- Account/policy/folio numbers are stored only as **masked identifiers and SHA-256 hashes**; full numbers are never persisted.
- Reference rates (PPF, EPF, FD, inflation, returns) are configurable assumptions and must be verified with official sources.
- **ULIP policy and fund tracking:** each policy stores provider, plan name, masked/hashed policy number, dates, premium, total invested, status and notes, with multiple policies per insurer. Each underlying fund stores name, fund code, SFIN/scheme identifier, NAV and NAV date, units, invested amount, current value (`units x NAV`), allocation %, source and verification flag. The ULIP tab includes policy cards, expandable fund tables, a consolidated fund view, allocation chart, manual NAV updates, optional sample ICICI Life LifeTime Pension Maxima data and an exact-match NAV refresh. Configure `ULIP_NAV_DATA_URL` for automatic provider JSON feeds; matching uses exact fund code/SFIN first (exact full fund name only when no identifier is recorded), never a similarly named mutual-fund NAV, and unmatched funds keep their stored NAV and are flagged for manual verification. Tracked ULIPs are included once in total assets, investment totals and retirement/pension planning as a separate category from direct equity and mutual funds; legacy flat ULIP asset rows migrate once into the policy/fund model to avoid double counting.
- ULIP analysis warns against surrender without checking penalties, tax, remaining premiums and insurance cover.
- Fair value, retirement projections, property appreciation/rental yields and 5/10-year wealth projections are model outputs with stated assumptions, not guarantees. Tax impacts are qualitative unless a precise lot-level calculation is possible; verify with a tax adviser.

**Reports and AI:** `/api/wealth/report/pdf` and `/excel` generate downloadable reports containing the profile, net worth, allocations, equity/MF/asset/property/loan/pension summaries, retirement scenarios, ratios, recommendations, projections and limitations. The Excel report includes a **Properties** sheet and the PDF includes a real-estate/properties section. `POST /api/wealth/ai-plan` uses the existing LLM chain for wording only, falling back to a deterministic summary; all calculations stay in Python.

Without any LLM key, chat still works through deterministic grounded composition. Set `LLM_PRIMARY_PROVIDER=gemini`, `LLM_FALLBACK_ORDER=gemini,groq,openrouter` and the matching keys for generative wording with automatic fallback. Set `LLM_PRIMARY_PROVIDER=none` to force deterministic mode.

---

## 6. Important API routes

| Method | Route | Purpose |
|---|---|---|
| POST | `/api/auth/register`, `/api/auth/login` | Authentication |
| POST | `/api/auth/delete-account` | Password-confirmed account/data deletion |
| GET/PUT | `/api/profile` | Profile + risk assessment |
| GET | `/api/profile/assessments` | Versioned risk-assessment history |
| GET | `/api/profile/questionnaire` | Questionnaire |
| GET | `/api/portfolio` | Valued holdings, allocation, concentration, benchmark |
| POST/PUT/DELETE | `/api/portfolio/holdings`, `/api/portfolio/holdings/{id}` | Add/edit/remove holdings |
| POST | `/api/portfolio/import` | Zerodha Excel / CSV import |
| POST | `/api/portfolio/holdings/{id}/sell` | Record a user-confirmed sale |
| GET | `/api/market/quote/{symbol}`, `/api/market/history/{symbol}`, `/api/market/actions/{symbol}`, `/api/market/indices` | Market, history, corporate actions |
| GET | `/api/analysis/{symbol}` | Quote + fundamentals + risk + recommendation + news |
| GET | `/api/analysis/portfolio` | All holdings analysis |
| GET | `/api/news/portfolio` | Deduplicated portfolio news |
| GET | `/api/schemes?amount=&horizon_years=` | Suitability comparison |
| POST | `/api/reports/{symbol}/upload` | Cache/extract/index authorized PDF |
| POST | `/api/reports/{symbol}/fetch` | Allowlisted authorized download |
| POST | `/api/reports/{symbol}/sync` | Manifest-driven download of the last N years |
| POST | `/api/reports/{symbol}/reindex` | Rebuild the vector index for cached reports |
| GET | `/api/reports/search?q=&symbol=` | AgenticRAG retrieval (deterministic, cited) |
| GET | `/api/reports/ask?q=&symbol=` | AgenticRAG answer (LLM when configured, else extractive) |
| GET | `/api/reports/manifest`, `/api/reports/manifest/{symbol}` | Curated report URLs + cache status |
| POST | `/api/chat` | LangGraph advisory answer |
| GET | `/api/dashboard` | Dashboard aggregate |
| GET | `/api/long-term` | Top 30 long-term fundamental screen (cached; `?refresh=true` forces a rebuild) |
| POST | `/api/long-term/refresh` | Re-score the universe with the latest provider data |
| GET | `/api/mutual-funds` | Mutual-fund analysis, allocation, overlap and recommendations |
| GET/POST/PUT/DELETE | `/api/mutual-funds`, `/api/mutual-funds/{id}` | Mutual-fund CRUD |
| GET | `/api/mutual-funds/search?q=` | MFAPI scheme search |
| POST | `/api/mutual-funds/import/preview`, `/import/commit` | Parse and review a statement, then commit reviewed rows |
| POST | `/api/mutual-funds/refresh-nav` | Refresh NAVs for funds with a scheme code |
| GET | `/api/brokers`, `/api/broker-accounts` | Supported brokers and the user's broker accounts |
| POST | `/api/broker-imports/preview`, `/api/broker-imports/commit` | Parse a broker statement into reviewable drafts, then commit with reconciliation (`close_missing` optional) |
| GET | `/api/broker-imports/history`, `/api/broker-imports/{id}`, `/api/broker-imports/transactions` | Import history, reconciliation detail and recorded transactions |
| GET | `/api/broker-imports/{id}/original` | Owner-only download of the privately preserved original statement |
| GET | `/api/broker-portfolio` | Broker-wise stock/MF holdings, consolidated stock/scheme views, broker distribution and import history |
| GET/POST/PUT/DELETE | `/api/assets`, `/api/assets/{id}` | FD, savings, EPF/PPF/VPF, gold, unlisted/commercial and other financial-asset CRUD + analysis (legacy ULIP rows migrate to the ULIP model; new real-estate entries rejected) |
| GET/POST/PUT/DELETE | `/api/ulip`, `/api/ulip/policies`, `/api/ulip/policies/{id}` | ULIP policies and consolidated policy/fund summary, allocation and charts data |
| POST/PUT/DELETE | `/api/ulip/policies/{id}/funds`, `/api/ulip/policies/{id}/funds/{fund_id}` | Add/update/delete underlying ULIP funds and recalculate units x NAV allocation |
| POST | `/api/ulip/refresh-nav`, `/api/ulip/policies/{id}/refresh-nav` | Exact-match NAV refresh from the configured provider feed with manual-verification fallback |
| POST | `/api/ulip/sample-data` | Idempotently load the two sample ICICI Life LifeTime Pension Maxima policies and seven funds |
| GET/POST | `/api/properties`, `/api/properties/{id}` | Property summary/dashboard (optional `property_type`, `location`, `ownership_type` filters), create and single-property details |
| PUT/DELETE | `/api/properties/{id}` | Update all fields of an existing property by ID (no duplicate) / delete property and history after confirmation |
| GET | `/api/properties/{id}/valuations` | Property-wise valuation history with previous/new values, date, source and remarks |
| GET/POST/PUT/DELETE | `/api/loans`, `/api/loans/{id}` | Loan CRUD + amortisation/ratio analysis |
| GET/PUT/POST | `/api/retirement`, `/api/retirement/profile`, `/api/retirement/calculate` | Retirement profile, what-if calculation and projections |
| POST/PUT/DELETE | `/api/retirement/pensions`, `/api/retirement/pensions/{id}` | Pension scheme CRUD |
| GET | `/api/wealth/health` | Consolidated net worth, allocation, ratios and action plan |
| GET/POST | `/api/wealth/snapshots` | Net-worth snapshot history |
| POST | `/api/wealth/ai-plan?use_llm=` | AI commentary with deterministic fallback |
| GET | `/api/wealth/report/pdf`, `/api/wealth/report/excel` | Downloadable financial-planning reports |
| GET | `/api/system/status`, `/api/system/audit` | Providers + user audit trail |

All routes except health/meta/auth require `Authorization: Bearer <token>`.

### Annual-report ingestion and AgenticRAG

Curate official PDF links in `backend/data/report_manifest.json` (see `report_manifest.example.json`), then enable downloads with `ALLOW_REPORT_DOWNLOAD=true`. Call `POST /api/reports/{symbol}/sync` to download the last `REPORT_HISTORY_YEARS` years, verify the `%PDF` signature, SHA-256 dedupe, extract page text/chunks and index them. All years stay on disk; the newest financial year per symbol is boosted during retrieval and older years remain as historical context. `POST /api/reports/{symbol}/reindex` rebuilds the ChromaDB collection from cached chunks. `GET /api/reports/ask` uses a hybrid AgenticRAG loop: deterministic multi-query planning/retrieval, optional LLM synthesis, and a deterministic extractive fallback with page citations. Manifest hosts are trusted; request-body entries must still resolve to an allowlisted host.

---

## 7. Tests and evaluation

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -q
..\.venv\Scripts\python.exe evaluation\run_eval.py
```

The API tests use an isolated temporary SQLite database and explicit demo providers, covering:
- auth and per-user portfolio isolation;
- deterministic valuation, concentration and realised P&L;
- Zerodha Excel import, snapshot idempotence and CSV import;
- profile validation, risk classification and versioned assessment history;
- dashboard/analysis/scheme payloads and the Low/Medium/High/Critical risk taxonomy;
- ROI and expanded financial-ratio calculations (including average-equity ROE);
- report PDF upload, SHA-256 cache reuse, metadata versioning and no-re-download sync;
- AgenticRAG ask endpoint, latest-year priority, section/manifest parsing and reindex;
- chat grounding, the ten named tools, trade-request blocking, response checks and history isolation;
- demerged/renamed symbol resolution, data-quality gating, sector-aware bank scoring and Alpha Vantage parsing;
- long-term Top 30 scoring, market-cap bucket selection, illustrative-data exclusion and cache-safe custom universes;
- wealth modules: mutual-fund CRUD/import/dedupe/XIRR, assets (FD/savings/PF/ULIP), loans/EMI/amortisation, retirement projections, net worth/ratios, snapshots, PDF/Excel reports, AI fallback and user isolation;
- multi-broker import: ICICI stock/MF format parsing (including optional attached-sample tests that skip when files are absent), Zerodha equity/MF sheets, preview-before-commit, duplicate-statement HTTP 409, same-stock cross-broker consolidation, multi-platform MF scheme consolidation and user isolation;
- reconciliation: missing positions kept open by default, `close_missing` confirmation, quantity increases/reductions and closure transactions;
- properties: multiple-property CRUD/validation, all-field editing and no duplicate on update, ownership isolation, paddy/plantation types, land-derived value, filters, rental yield, valuation history (previous/new values and remarks), linked Loans flow-through and fallback, property inclusion in net worth at attributable value, retirement corpus inclusion, no double counting with legacy real estate/loans, and the enhanced Excel Properties sheet;
- broker-import draft editing: every stock, mutual-fund and transaction preview field is editable before commit; account-number-like sheet names are masked in labels/sources;
- Zerodha `MFholdings-*.xlsx` format parsing, scheme-name/ISIN query normalisation and mocked ISIN-based MFAPI enrichment;
- LLM error classification, provider fallback and no-fallback-on-auth policy;
- account deletion and absence of secret leakage in system status.

Golden dataset: `backend/evaluation/golden_dataset.json` now covers risk, ratios (including ROI), news, recommendation consistency, scheme suitability, RAG sectioning, page-level citations, data freshness, guardrails and hallucination prevention. It contains **31 cases / 62 deterministic assertions; all pass**. LLM language quality is intentionally not scored deterministically — it requires human review.

### LangSmith observability & evaluation

LangSmith tracing is enabled by setting `LANGSMITH_API_KEY` (or `LANGCHAIN_API_KEY`) plus `LANGSMITH_TRACING=true`. The app traces the full advisory workflow (`advisory.answer_question`), LangGraph nodes, every user-scoped tool call, LLM provider attempts, and AgenticRAG retrieval/synthesis. Without a key, all helpers are safe no-ops.

`backend/evaluation/run_eval.py` runs the deterministic golden evaluator and, when LangSmith is configured, syncs the **31-example / 62-assertion** golden dataset (`investwise-golden-evaluation`) and logs an experiment with per-case `golden_pass` and `assertion_accuracy` feedback. Full details and dataset breakdown: `docs/LangSmith_Observability_Evaluation.md`.

---

## 8. Repository layout

```
backend/
  app/
    main.py                 FastAPI + security middleware + SPA mount
    config.py, db.py, security.py, deps.py, schemas.py, seed.py
    routers/                auth, profile, portfolio, market, analysis,
                            news, reports, schemes, dashboard, chat, system,
                            long_term, mutual_funds, assets, loans, retirement, wealth,
                            properties, broker_portfolio
    services/               market_data, fundamentals, news, portfolio, risk,
                            analysis, reports, schemes, dashboard, demo_data,
                            long_term (Top 30 screen), finance_math,
                            mutual_funds, assets, loans, retirement, wealth,
                            properties, broker_parsers, broker_portfolio,
                            wealth_reports (PDF/Excel),
                            agentic_rag (plan/retrieve/verify/synthesise),
                            vector_store (ChromaDB + section/FY metadata)
    agents/                 advisory.py (LangGraph), llm.py (providers), runtime.py
  data/                     app.db, report_manifest.json, long_term_universe.json,
                            chroma/, cache/, users/
  evaluation/               golden_dataset.json, run_eval.py
  tests/                    pytest suite (API, agentic RAG, long-term, wealth, broker import, properties, LLM)
  requirements.txt, requirements-rag.txt, .env.example,
  run_api.ps1, run_tests.ps1, run_eval.ps1
frontend/
  src/
    api.ts, auth.tsx, types.ts, styles.css
    components/             Layout, FloatingAdvisor, ui, forms
    pages/                  Login, Dashboard, Wealth, BrokerImport,
                            ConsolidatedPortfolio, MutualFunds, Properties,
                            Assets, Loans, Retirement, LongTerm, Portfolio,
                            StockDetail, Chat, Profile, Schemes, Architecture, NotFound
  vite.config.ts, package.json, tsconfig.json, index.html, public/favicon.svg
README.md
start.ps1
sample_holdings.csv
```

---

## 9. Implementation phases completed

1. **Foundation** — FastAPI, SQLite schema, JWT auth, CORS, rate limiting, audit log, demo seed.
2. **Investor intelligence** — profile, questionnaire, separate tolerance/capacity, explanations, correction and versioned assessment history.
3. **Portfolio** — CRUD, Zerodha/CSV import, sales/realised gains, valuation, allocation, concentration, benchmark.
4. **Evidence services** — market adapter with honesty labels, deterministic fundamentals (including explicitly-defined ROI and trend series), news classification/dedup.
5. **Research layer** — stock risk (Low/Medium/High/Critical, with scored governance/regulatory/guidance/beta risk), research classifications, scheme suitability, dashboard aggregation and report cache.
6. **AgenticRAG** — manifest-driven 5-year report ingestion, section-tagged ChromaDB index, multi-query retrieval, latest-FY prioritisation, LLM/deterministic synthesis, page citations, reindexing, metadata versioning and download retries (highlighted in `/architecture`).
7. **Agentic layer** — LangGraph `guard → plan → conditional tools → compose` graph, the ten named tools, `MemorySaver` checkpointer, retry handling, citation/freshness validation and a real Gemini/Groq/OpenRouter/OpenAI fallback chain with deterministic fallback.
8. **React UI** — auth, dashboard, holdings, stock detail, annual reports, chat, risk profile, schemes, floating advisor and the `/architecture` technical reference page.
9. **Quality** — 62-check golden evaluation, 72 pytest tests, production build verification.
10. **Wealth management** — mutual-fund portfolio upload/analysis, other financial assets (FD/savings/EPF/PPF/VPF/ULIP), loans, retirement and pension projections, consolidated financial-health dashboard, snapshots, AI commentary and PDF/Excel financial-planning reports.
11. **Multi-broker & property management** — ICICI Direct/Zerodha/multi-broker statement import with preview, duplicate prevention, reconciliation and history; broker-wise plus consolidated stock/MF views; fully editable multiple properties with paddy/plantation types, filters, details view, linked loans, valuation history (previous/new values), retirement/wealth/report integration and no double counting.

### Deliberate future phases

- Replace yfinance/Alpha Vantage with a licensed real-time NSE/BSE feed (broker/exchange vendor) and a corporate-action provider; keep the existing provider interface.
- Add PostgreSQL + migrations, Redis-backed caches and background report/news ingestion.
- Upgrade AgenticRAG with finance-tuned embeddings, cross-encoder reranking, LLM-refined planning and retrieval evaluation.
- Add MFA, email verification, refresh-token rotation, secret-manager integration and encryption at rest.
- Add broker integrations only after a separate, audited order-management security review.
- Complete legal/regulatory review for public advisory deployment in India.

---

## 10. Security, compliance and limitations

- User data is filtered by `user_id` at every SQL/vector query; tests assert isolation.
- Passwords use PBKDF2-SHA256 with per-user salt; JWTs expire; secrets come from environment variables.
- The shipped `.env` was sanitized after provider keys were exposed: **rotate/revoke every Gemini, OpenAI, Groq and OpenRouter key** and clear any matching OS-level environment variables before reusing them. Startup warns on a weak or placeholder `SECRET_KEY`.
- The public `/api/meta` endpoint no longer returns demo credentials (only `demo_seeded`).
- Report files are path-constructed server-side; downloads are ownership-checked. Source downloads are disabled by default and restricted to an allowlist with redirect validation and transient-error retries.
- Rate limiting, security headers and audit logging are enabled.
- Users can delete their account, holdings, chat history, cached reports, assessment history and vector index entries with password confirmation.
- The application does **not** provide personalised investment advice, execute orders, assure returns or infer sensitive traits from conversation.
- yfinance is an unofficial aggregator. Data may be delayed, incomplete or inaccurate; verify with NSE/BSE filings or a licensed provider.
- Demo/illustrative data is synthetic and must not be used for real decisions.
- Seek SEBI-registered investment advice and tax counsel before investing. Review the product with legal/compliance counsel before public deployment in India.

---

## 11. Troubleshooting

**`ModuleNotFoundError: No module named 'dotenv'` (or any other missing package)**

You are running under the wrong environment. Confirm:

```powershell
python -c "import sys; print(sys.executable)"
```

It must point to `<project>\.venv\Scripts\python.exe`, not `<project>\venv\Scripts\python.exe` or `<project>\venv313\Scripts\python.exe`. Use the direct interpreter path or activate `.venv`. Then install once if needed:

```powershell
uv pip install --python .venv\Scripts\python.exe -r backend\requirements.txt
```

**`No module named pip` inside `.venv`**

The environment was created by `uv`, which does not add pip. Keep using `uv pip ... --python .venv\Scripts\python.exe`, or run `python -m ensurepip` inside it.

**`ERROR: Could not find a version that satisfies the requirement onnxruntime>=1.14.1 (from chromadb)` / `No matching distribution found`**

You are installing into Python **3.15** (`venv`). ChromaDB depends on `onnxruntime`, which has no CPython 3.15 Windows wheel yet. Either:

```powershell
# Recommended: use the supported Python 3.14 environment
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-rag.txt  # optional ChromaDB
```

or, if you must use Python 3.15, install only the core file (ChromaDB is skipped by the environment marker and AgenticRAG uses the keyword fallback):

```powershell
venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

**Frontend refresh on `/dashboard`, `/architecture` or `/stock/...` returns 404**

Restart FastAPI after `npm run build`; the SPA fallback mount is created at startup only when `frontend/dist` exists.

**Market provider returns unavailable/stale quotes**

This is intentional rather than invented data. Check network/provider status, or set `MARKET_DATA_PROVIDER=demo` explicitly for a labelled synthetic demonstration dataset.

**All holdings show Risk "Unknown" and Research "Review", or the dashboard says data is insufficient**

This means the app could not obtain verified price/fundamental data — it is **not** a low-risk finding. The dashboard now shows a **Data coverage warning** with the reason. Check:

0. **The interpreter.** Open `/api/system/status`: `runtime.executable` should ideally point to `.venv\Scripts\python.exe` (Python 3.14) and `runtime.missing_core` must be empty. Running from the legacy `venv` (Python 3.15) is allowed once its packages are installed, but the backend logs a warning and recommends `.\start.ps1` / `backend\run_api.ps1`. `auto` mode still **refuses to start** without `yfinance` and prints the reason. If two servers are started, the second will fail with “address already in use”; stop the old process first.
1. The backend is running the current code and has been restarted after any `.env` change.
2. `.env` (and any OS-level variables) use `MARKET_DATA_PROVIDER=auto` and `FUNDAMENTALS_PROVIDER=auto`. `demo`/`seed`/`disabled` deliberately suppress research labels for non-demo holdings.
3. The machine can reach Yahoo Finance (corporate proxies/firewalls often block it). Test a single symbol from the backend directory:
   ```powershell
   ..\.venv\Scripts\python.exe -c "from app.services.fundamentals import get_fundamentals; f=get_fundamentals('RELIANCE','NSE',force=True); print(f['data_type'], f['period'], f['source'])"
   ```
4. If Yahoo is blocked, set `ALPHA_VANTAGE_API_KEY` (BSE) and keep `auto`, or point the provider interface at a licensed Indian feed. Alpha Vantage's free tier is small; a 50-stock portfolio generally needs a paid/licensed feed.

If you are logged in as `demo@investwise.local`, you are viewing the 7-stock demo account. Log in with your own account (the database already contains your 50-stock portfolio) to see your holdings.

Validated fundamentals are now cached on disk under `backend/data/cache/fundamentals/`. Cached provider data is reused across restarts and, if a live refresh fails, shown as **stale cached** rather than discarded. The cache key includes the provider, so switching providers does not reuse the old provider's data.

---

## 12. Exact commands summary

```powershell
# Backend (from project root) — always uses the supported .venv
.\start.ps1

# Equivalent explicit command
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --port 8000

# Frontend dev (separate terminal)
cd frontend
npm run dev

# Tests and evaluation (separate terminal)
cd backend
..\.venv\Scripts\python.exe -m pytest -q
..\.venv\Scripts\python.exe evaluation\run_eval.py

# Production UI
cd frontend
npm run build
# restart the backend, then open http://127.0.0.1:8000
```

Technical architecture: open the app and click **Architecture** in the sidebar or topbar, or navigate directly to **`/architecture`**.
