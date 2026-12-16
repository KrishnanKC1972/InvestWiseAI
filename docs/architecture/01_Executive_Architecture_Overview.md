# 01 — Executive Architecture Overview

## Purpose and assessment scope

This package is an evidence-based architecture and technical design assessment of the InvestWise AI repository. It covers the React frontend, FastAPI backend, SQLite operational store, ChromaDB document index, LLM provider layer, LangGraph advisory workflow, AgenticRAG pipeline, external market/document integrations, authentication, reporting, and deployment scripts.

**Method:** repository inspection of source code, configuration, dependency manifests, tests, and runtime entry points. Folder names and documentation were not treated as proof; observations were validated against implementation files. No application source code was changed for this assessment.

**Evidence roots**

- Backend: `backend/app/`
- Frontend: `frontend/src/`
- Tests and golden evaluation: `backend/tests/`, `backend/evaluation/`
- Runtime configuration: `backend/app/config.py`, `.env.example`, `requirements.txt`, `frontend/package.json`
- Runtime data: `backend/data/` (`app.db`, `cache/`, `chroma/`, `statements/`, `users/`)

## Executive summary

InvestWise AI is a **single-repository, modular monolith** with a React/Vite SPA and a FastAPI API. The backend serves both JSON APIs and, when `frontend/dist` exists, the compiled SPA through `SPAStaticFiles` in `backend/app/main.py`.

The system separates deterministic financial calculation from generative language output. Portfolio valuation, risk scoring, ratios, recommendations, retirement projections, insurance/transaction analytics, and report retrieval logic are implemented in Python services. LLMs are invoked only at specific grounded call sites: advisory chat composition, AgenticRAG synthesis, financial-health allocation commentary, AI financial-plan wording, and gold-rate extraction.

The AI architecture has two primary agentic workflows:

1. **LangGraph advisory agent** (`backend/app/agents/advisory.py`): `guard → plan → conditional tools → compose`, with 19 registered user-scoped tools, a `MemorySaver` checkpointer when LangGraph is available, SQLite conversation history, citation validation, retry handling, and deterministic fallback composition.
2. **AgenticRAG** (`backend/app/services/agentic_rag.py` + `vector_store.py` + `reports.py`): rule-based multi-query planning, user-scoped ChromaDB retrieval with a deterministic SQLite keyword fallback, merge/latest-FY boosting, grounded synthesis, and page-level citations.

External integrations are environment-driven: yfinance/Alpha Vantage for market/fundamentals, MFAPI for mutual funds, optional report downloads from allowlisted hosts, live gold/forex APIs with fallback, and a Gemini → Groq → OpenRouter → OpenAI-compatible LLM chain. Authentication uses PBKDF2-SHA256 password hashing and HS256 JWTs; every user-owned query is intended to be scoped by `user_id`.

## Architecture characteristics

| Characteristic | Finding |
|---|---|
| Architecture style | Layered modular monolith: SPA → FastAPI routers → domain services → SQLite/vector/file stores |
| Deployment model | Local/development single backend process serving API + static Vite build; Vite dev proxy for local UI development |
| LLM abstraction | Central `agents/llm.py` provider adapter with retry/backoff, quota cooldown, fallback chain, and deterministic fallbacks |
| Agent orchestration | Centralized LangGraph graph for advisory chat; single-agent tool orchestration plus a separate AgenticRAG pipeline; no peer-to-peer agent mesh |
| RAG | Implemented AgenticRAG with manifest ingestion, `%PDF`/SHA-256 validation, page chunks, offline hashed 384-dim embeddings, ChromaDB, keyword fallback, latest-FY boost, citations |
| Embeddings | Deterministic local hashed bag-of-words/bigrams; no external embedding model or embedding API |
| State | SQLite for operational/conversation state; LangGraph `MemorySaver` in-memory checkpointer; ChromaDB persistent local index; in-process/disk caches |
| Observability | Structured request logs with request IDs, audit logs, provider freshness/status; no full metrics/tracing backend |
| Security posture | Strong user-scoping and input validation in many paths, PBKDF2/JWT, host allowlists, masked identifiers, no trade execution; gaps include no MFA, no refresh-token rotation, default placeholder secret warning, synchronous provider calls |

## Key strengths

- Clear deterministic-first design: LLMs do not calculate financial metrics or query user data directly.
- Grounded context contracts and explicit citations/freshness labels.
- Strong user isolation convention across SQL queries and Chroma metadata filters.
- Practical fallback paths: deterministic advisory composition, deterministic RAG answers, keyword retrieval fallback, live gold fallback, demo/disabled providers.
- Existing automated tests and deterministic evaluation assets, including LLM provider fallback tests and AgenticRAG tests.

## Top executive risks

| Risk | Evidence | Recommended direction |
|---|---|---|
| Long-running synchronous LLM/provider calls inside request paths | `agents/llm.py` `httpx.post(..., timeout=45)`, synchronous service calls from routers | Move heavy LLM/document work to background jobs or bounded async execution; expose progress/status |
| Limited production scalability of SQLite + in-memory limiter/state | `db.py` SQLite WAL; `main.py` in-process `RATE_BUCKETS`; `MemorySaver` | PostgreSQL + migrations, Redis/shared limiter/cache, worker queue for production |
| No formal agent/tool abstraction or registry boundary | Tools are closures inside `build_graph`; call sites directly import `generate` | Introduce tool registry contracts and a model gateway interface |
| RAG uses lightweight hashed embeddings and deterministic planner | `vector_store.embed`, `agentic_rag._plan_queries`; docstring mentions optional LLM planning but code is rule-based | Finance-tuned embeddings, reranker, retrieval evaluation; avoid pretending this is semantic LLM planning |
| Governance/observability gaps | Audit logs and request logs exist; no central metrics/tracing/token budget | Add OpenTelemetry/metrics, token/cost accounting, policy config, approval gates where required |

## Deliverables index

1. `01_Executive_Architecture_Overview.md`
2. `02_High_Level_Architecture.md`
3. `03_Detailed_Component_Architecture.md`
4. `04_End_to_End_Workflow.md`
5. `05_Agentic_AI_Architecture.md`
6. `06_LLM_Integration_Architecture.md`
7. `07_Tools_API_Integration.md`
8. `08_RAG_Architecture.md`
9. `09_Data_Flow_and_State_Management.md`
10. `10_End_to_End_Connectivity_Matrix.md`
11. `11_Security_and_Governance.md`
12. `12_Performance_and_Scalability.md`
13. `13_Code_Level_Architecture_Mapping.md`
14. `14_Architecture_Gap_Assessment.md`
15. `15_Target_State_Architecture_and_Roadmap.md`

## Assessment limitations

- The repository was inspected statically plus test/command evidence available in the workspace; live third-party provider availability varies by environment.
- No production deployment manifests, container definitions, load-test evidence, or infrastructure-as-code were found.
- Some README/Architecture-page statements describe roadmap items or approximate counts that should be read as documentation rather than implemented runtime guarantees (see gap assessment).
