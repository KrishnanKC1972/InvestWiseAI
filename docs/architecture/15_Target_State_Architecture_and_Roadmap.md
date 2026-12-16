# 15 — Target-State Architecture and Roadmap

## 1. Current-state architecture

```mermaid
flowchart LR
  SPA["React SPA"] --> API["FastAPI monolith"]
  API --> Services["Deterministic services + agents"]
  Services --> SQL[(SQLite local)]
  Services --> FS[(Local files/caches)]
  Services --> Chroma[(Local ChromaDB)]
  Services --> LLM["Direct provider HTTP calls"]
  Services --> Ext["Market/MF/report/gold APIs"]
```

## 2. Recommended target-state architecture

Keep the modular monolith and deterministic-first design; avoid unnecessary new technologies or microservice sprawl. Evolve into a **modular monolith + worker + managed infrastructure**:

```mermaid
flowchart TB
  Client["React SPA"] --> Gateway["API gateway / FastAPI API workers (stateless)"]
  Gateway --> Auth["Auth & policy service/module<br/>MFA-ready, secure cookies/JWT, audit"]
  Gateway --> Domain["Modular domain services<br/>portfolio, wealth, retirement, insurance, assets, properties, loans, MF, broker import"]
  Gateway --> AgentAPI["Agent orchestration module<br/>LangGraph advisory + AgenticRAG + typed tool registry"]
  AgentAPI --> ModelGateway["Model gateway<br/>routing, prompt registry, token/cost budgets,<br/>JSON schemas, retries/circuit breaker, telemetry"]
  AgentAPI --> ToolRegistry["Typed tool registry<br/>user/schema/timeout/permission contracts"]
  ToolRegistry --> Domain
  ToolRegistry --> RAG["RAG module"]
  RAG --> Search["Managed vector/search index<br/>finance embeddings + reranker (roadmap)"]
  Domain --> DB[(Managed PostgreSQL + migrations + backups)]
  Auth --> DB
  RAG --> DocStore[(Object storage + metadata DB + encrypted report store)]
  Gateway --> Cache[(Redis: shared cache, rate limit, provider cooldown, state)]
  ModelGateway --> Providers["Gemini / Groq / OpenRouter / OpenAI-compatible<br/>+ deterministic fallbacks"]
  Domain --> ProvidersExt["Market/news/fundamentals/MFAPI/gold/forex/report hosts<br/>via provider adapters"]
  Jobs["Worker queue (report sync, long-term, LLM commentary, reindex)"] --> DB
  Jobs --> DocStore
  Jobs --> ModelGateway
  Jobs --> Search
  Gateway --> Jobs
  Observability["OpenTelemetry metrics/traces + logs + cost dashboards + append-only audit"] -.-> Gateway
  Observability -.-> Jobs
  Observability -.-> ModelGateway
```

### Modular architecture guidance

- **API/routers** remain thin transport adapters with typed schemas and standardized error envelope.
- **Domain modules** share a data-access/repository layer that enforces `user_id` scope and migrations; separate read models for dashboard/wealth aggregation.
- **Agent orchestration** remains deterministic-first: Python plans, authorizes, validates and executes tools; LLM only synthesizes/writes from grounded context or returns validated JSON.
- **LLM abstraction layer:** one model gateway with capability-based routing, per-call token/cost budgets, prompt registry/versioning, timeout/retry/circuit breaker, structured JSON schema support, audit/telemetry, environment-based provider chain.
- **Tool registry:** declarative tool definitions (name, input schema, user scope, timeout, retry, citation contract, approval requirement, enabled status); every tool call logged and catalogued consistently (resolve `market_indices`/`TOOL_DEFINITIONS` drift).
- **RAG optimization:** layout/table-aware chunking, configurable approved finance embeddings, hybrid vector+BM25 fusion, cross-encoder reranking, retrieval evaluation, versioned indexes, reindex jobs, citation provenance. Keep keyword fallback for availability.
- **Memory/state:** replace in-process `MemorySaver` with durable checkpointer (DB/Redis) or explicit conversation summary; retention/TTL policy; store agent run traces/citations; avoid long-lived unbounded memory.
- **Observability:** OpenTelemetry spans for HTTP/DB/vector/provider/tool/LLM; metrics for latency, errors, cache hits, token/cost, provider health, queue depth; structured logs with request ID and redaction; dashboards/alerts.
- **Security/governance:** fail-closed production secret config, managed secret store, HttpOnly/SameSite sessions or short-lived tokens + refresh rotation, MFA/email verification, CSP/HSTS, shared rate limiting, encryption at rest, signed/immutable audit sink, data classification/retention, backup/restore and DR.
- **Scalability/reliability:** stateless API workers behind load balancer, Redis shared state, PostgreSQL with connection pooling/backups, object storage, background worker queue for long-running tasks, provider circuit breakers/timeouts, graceful degradation, load/chaos tests.
- **Testing/deployment:** CI pipeline with lint/typecheck, unit/integration/contract tests, RAG retrieval/golden evals, prompt-injection/security tests, migration tests, performance tests, SBOM/dependency/secret scanning, container/IaC manifests with environment-specific configs; keep frontend build verification.

## 3. Current vs target comparison

| Capability | Current state | Target state | Rationale |
|---|---|---|---|
| Architecture style | Modular monolith, single process | Modular monolith + stateless API workers + background worker queue | Retain simplicity while enabling reliability/scaling |
| Storage | SQLite local + local Chroma/files | Managed PostgreSQL + object storage + managed/versioned vector index | Concurrency, backup, HA, retention |
| Shared state/cache/limits | In-memory dicts + disk caches | Redis shared cache/rate limit/cooldown/checkpointer | Multi-worker correctness and observability |
| LLM integration | Central `llm.py` HTTP adapters + call-site fallbacks | Model gateway with routing, prompt registry, budgets, schemas, telemetry, circuit breakers | Governance/cost/quality/reliability |
| Tools/agents | LangGraph closures + deterministic AgenticRAG | Typed tool registry + durable orchestration, deterministic-first policy, approval hooks | Extensibility, testability, auditability |
| RAG | Offline hashed 384-dim vectors + keyword fallback; rule planner | Finance embeddings, layout-aware chunks, hybrid retrieval + rerank, retrieval evals, versioned reindex | Answer quality and evaluation |
| Document lifecycle | Local files, allowlist/%PDF/hash checks | Encrypted object store, retention/AV/sandbox pipeline, background sync/index | Security/compliance/scale |
| Observability | Request/audit logs + provider status | Traces/metrics/cost dashboards/alerts + append-only audit | Operations/incident response/compliance |
| Security | PBKDF2/JWT, user scoping, basic headers, optional demo | Fail-closed secrets, MFA/refresh/rotation, CSP/HSTS, shared limits, encryption, governance | Financial-data security/compliance |
| Deployment/testing | Local scripts, pytest/golden eval | CI/CD with tests/security/performance/contract gates, container/IaC, backup restore | Enterprise readiness |
| RAG/agent docs accuracy | Some docs mention roadmap/mismatched counts; this assessment package added | Code-derived catalogs/docs, implemented vs roadmap labels, review gates | Trust and maintainability |

## 4. Phased implementation roadmap

### Phase 0 — Immediate hardening (1–2 weeks)
- Enforce production config: strong secret required, demo seeding blocked, explicit origins; sanitize error responses.
- Add backup/restore and integrity checks for SQLite, local report/statement files, Chroma.
- Add CI gates: lint/typecheck, current pytest suite, dependency/secret scanning, frontend build.
- Document current deterministic/LLM modes and operator runbook; keep `docs/architecture` as reference.

### Phase 1 — Governance & observability foundations (3–6 weeks)
- Introduce standardized error envelope + centralized exception handlers; add request/provider/tool timing logs.
- Add shared rate limiter/cache abstraction (Redis for deployed environments, local fallback dev).
- Implement model gateway interface + token/cost budgeting + prompt registry around existing `llm.py`.
- Fix tool catalog drift and create typed tool registry contracts; add tool/prompt/provider tests and RAG retrieval evaluation fixtures.
- Add OpenTelemetry traces/metrics, dashboards/alerts, immutable/central audit sink.

### Phase 2 — Data platform & background processing (6–10 weeks)
- Migrate SQLite schema to PostgreSQL with Alembic migrations and repository layer; add connection pooling/backups.
- Move reports/statements to encrypted object storage with retention/AV/sandbox workflow; add background worker queue for report sync/extraction/reindex, long-term build, LLM commentary, and batch imports with progress endpoints.
- Replace `MemorySaver`/process caches with durable state + Redis caches; define conversation retention/summarization.
- Add cross-module canonical source linking/dedupe detection for assets/insurance/holdings.

### Phase 3 — RAG/agent quality & enterprise scale (8–12 weeks)
- Upgrade chunking (layout/table-aware), embeddings, hybrid vector+keyword fusion, reranker, versioned index/reindex jobs; measure quality with evaluation sets.
- Stream chat/AgenticRAG responses; add parallel read-only tool execution and circuit breakers.
- Harden auth/session (secure cookies or short tokens + refresh rotation, MFA/email verification), CSP/HSTS, secret manager, encryption at rest.
- Add container/IaC deployment, load/chaos/security tests, SLOs and production runbooks; optionally add gated LLM plan refinement/human approval workflow where policy requires.

## 5. Practical guardrails

- Preserve the core principle: deterministic Python calculates and authorizes; LLM only synthesizes from supplied grounded context with fallbacks and citations.
- Keep a full deterministic mode (`LLM_PRIMARY_PROVIDER=none`) operational for resilience and compliance.
- Avoid adding microservices or heavy frameworks until module boundaries/contracts and shared infrastructure are stabilized.
- Treat every target-state item as measurable: define latency/error/cost/retrieval-quality SLOs and tests before migration.
