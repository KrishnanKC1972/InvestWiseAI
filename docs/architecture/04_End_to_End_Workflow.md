# 04 — End-to-End Application Workflow

## 1. End-to-end business workflow

```mermaid
flowchart TB
  A[User opens SPA] --> B[Login / register via /api/auth]
  B --> C[JWT stored; protected routes unlock]
  C --> D[User chooses module: portfolio, broker import, reports, chat, wealth, retirement, assets, etc.]
  D --> E[Frontend api.ts sends JSON/multipart request with Bearer token]
  E --> F[FastAPI middleware: rate limit, request ID, security headers]
  F --> G[Router dependency: decode JWT, load user from SQLite]
  G --> H[Pydantic validation + route logic]
  H --> I{Request requires chat/agent?}
  I -- No --> J[Call deterministic domain service or repository code]
  I -- Yes --> K[Load history + conversation context]
  K --> L[LangGraph advisory workflow]
  L --> M[Select tools and retrieve user-scoped evidence]
  M --> N[Optionally AgenticRAG or external services]
  N --> O[Compose grounded response with optional LLM]
  J --> P[Persist changes / compute response]
  O --> Q[Persist chat messages/citations and audit logs where applicable]
  P --> R[Return JSON / files / reports to SPA]
  Q --> R
  R --> S[Render UI, citations, charts, notable states]
```

## 2. Request entry and frontend/backend communication

- Frontend pages call typed functions in `frontend/src/api.ts`; `api()` reads the token from `localStorage` (`investwise_token`) and adds `Authorization: Bearer <token>`.
- Requests use JSON (`Content-Type: application/json`) except multipart uploads (`FormData`) and file downloads (`downloadFile` with Authorization header).
- Dev mode: Vite proxies `/api` to `http://127.0.0.1:8000`. Built mode: the backend serves SPA files from `frontend/dist` via `SPAStaticFiles`, falling back to `index.html` on client routes.
- FastAPI routers validate payloads with Pydantic schemas and dependencies (`db_dependency`, `get_current_user`), returning JSON or files, with `HTTPException` error statuses.

## 3. API request-response sequence

```mermaid
sequenceDiagram
  participant Browser as React SPA
  participant API as FastAPI router
  participant Auth as deps/security
  participant Service as Domain service
  participant DB as SQLite
  participant Ext as External provider/LLM
  Browser->>API: HTTP request + Bearer JWT
  API->>API: CORS/rate-limit/request-ID middleware
  API->>Auth: get_current_user()
  Auth->>DB: SELECT user by token sub
  DB-->>Auth: User row / not found
  Auth-->>API: Authenticated user dict
  API->>API: Pydantic payload/query validation
  API->>Service: Call domain function with conn, user_id, validated args
  Service->>DB: User-scoped SQL read/write
  Service->>Ext: Optional market/news/fundamentals/LLM/document call
  Ext-->>Service: Provider result or labelled fallback
  Service-->>API: Response dict + metadata/citations
  API->>DB: Optional audit log / persistence commit
  API-->>Browser: JSON response / file download
```

## 4. Decision: deterministic service vs agent/LLM

There is no global router that sends every user request to an agent. The calling endpoint determines the path:

- **Deterministic endpoints** (portfolio, assets, insurance, loans, retirement, mutual funds, broker imports, wealth, dashboards, reports management) call domain services directly. Some aggregation services later call LLM helpers only for optional wording (`wealth` allocation refinement/AI plan; `gold_rate` extraction).
- **Chat endpoint** (`POST /api/chat`) always invokes `agents.advisory.answer_question`, which runs the LangGraph workflow. The graph's `guard` blocks trade execution/guarantee requests; `plan` selects tools using keyword/intent/symbol heuristics; `compose` calls the LLM if configured, else deterministic composition.
- **Reports ask endpoint** (`GET /api/reports/ask`) calls `services.agentic_rag.ask`, which runs plan → retrieve → merge/verify → synthesise/cite.
- **No automatic LLM classifier** selects between deterministic endpoints and chat; selection is by product route/endpoint.

## 5. Advisory agent execution workflow

```mermaid
flowchart LR
  Start([User question]) --> Guard[guard: block trade/guarantee requests]
  Guard -->|blocked| End([Return refusal + disclaimer])
  Guard -->|allowed| Plan[plan: detect symbols/intents; select tools]
  Plan -->|selected tools| Tools[tools: run user-scoped closures with retry]
  Plan -->|none| Compose
  Tools --> Compose[compose: build context prompt; validate citations/disclaimer]
  Compose --> LLM[LLM generate if provider key configured]
  Compose --> Det[deterministic_answer fallback]
  LLM --> End
  Det --> End
```

**Actual implementation details (`backend/app/agents/advisory.py`):**

1. `guard(state)` checks `_is_trade_request(question)`; if blocked, returns refusal + disclaimer and ends graph.
2. `plan(state)` runs keyword intent detection (`stock`, `portfolio`, `risk`, `news`, `reports`, `schemes`), detects known symbols, uses previous user question for short follow-ups, and builds `selected_tools` with explicit arguments. `get_investor_profile` is always selected; portfolio/performance selected when holdings exist; stock/news/risk/report/scheme tools selected by intent; `market_indices` selected for general questions with no known holdings.
3. `route_after_plan(state)` goes to `tools` if selected tools exist, else `compose`.
4. `run_tools(state)` iterates selected tools via `dispatch`, calls `_run_with_retry(fn, retries=1)`, catches tool errors into `errors`, dedupes tools/citations, assembles compact context (`profile`, `portfolio`, `stocks`, `stock_risks`, `news`, `reports`, `schemes`, `market_indices`), and builds citations.
5. `compose(state)` constructs user prompt with question, recent history, and JSON-serialized tool context truncated to 14,000 chars. It calls `llm.generate(SYSTEM_PROMPT, user_prompt)`, validates/finalizes answer (`_validate_and_finalise`), else calls `deterministic_answer(state)` and appends LLM failure note.
6. State is typed via `AdvisoryState(TypedDict,total=False)` and graph compiled with `MemorySaver` when LangGraph available, keyed per `user_id:conversation_id`; router also persists messages in SQLite `chat_messages`.
7. If LangGraph is unavailable, `_SequentialGraph` executes the same guard/plan/tools/compose order.

## 6. LLM interaction workflow

```mermaid
sequenceDiagram
  participant Caller as Agent / agentic_rag / wealth / gold_rate
  participant LLM as agents.llm.generate
  participant Primary as Primary provider
  participant Fallback as Fallback providers
  Participant AgentCode as Caller fallback logic
  Caller->>LLM: generate(system_prompt, user_prompt)
  LLM->>LLM: Check provider keys, configured chain, cooldown
  LLM->>Primary: httpx POST (Gemini or OpenAI-compatible), timeout 45s
  alt Success
    Primary-->>LLM: Text response
    LLM-->>Caller: LLMResult(text, provider, model, attempts)
  else Retryable failure
    LLM->>Primary: Retry with backoff (max attempts = llm_max_retries + 1)
    LLM->>Fallback: Try next configured provider unless auth/bad-request/config blocks fallback
    Fallback-->>LLM: Text or error
    LLM-->>Caller: LLMResult(None, error, attempts) or text
  end
  Caller->>AgentCode: If no usable text: deterministic grounded answer / fallback quote / default rate
```

## 7. Error handling and fallback workflow

```mermaid
flowchart TB
  A[Request/service failure] --> B{Where caught?}
  B -->|Router validation| C[HTTP 400/422/404/409/413/403]
  B -->|Service provider failure| D[Service catches/returns labelled fallback or re-raises ValueError/PermissionError]
  B -->|LLM failure| E[llm.generate returns LLMResult with error/attempts; callers use deterministic fallback]
  B -->|Chroma failure/unavailable| F[vector_store returns []; agentic_rag uses SQLite keyword scoring]
  B -->|Agent tool failure| G[run_tools catches per tool, appends error context; other tools continue]
  B -->|Chat workflow exception| H[chat router returns HTTP 502 with truncated error]
```

- `llm.py` classifies errors: quota/429 retryable with cooldown; auth 401/403 non-retryable; bad_request 400/404/422 non-retryable; network/server retryable; config/unsupported stops fallback.
- Financial workflows degrade to null/unavailable rather than inventing data; demo provider labels are explicit.
- Broker import duplicate statement and invalid data paths use `DuplicateImportError`/`ValueError` mapped to HTTP 409/400.
- Chroma indexing failures log warnings and return keyword fallback behavior.

## 8. Document ingestion and retrieval workflow

```mermaid
flowchart LR
  Manifest[report_manifest.json / request entries] --> Sync[sync_symbol_reports]
  Upload[POST /api/reports/{symbol}/upload] --> Save[save_report]
  Sync --> Download[download_report with allowlist/%PDF/size/hash checks]
  Download --> Save
  Save --> Extract[_extract_pdf via pypdf]
  Extract --> Chunks[_chunks page-wise 1200 chars overlap 180 + section_for_text]
  Chunks --> DB[(reports + report_chunks SQLite)]
  Chunks --> Embed[vector_store.embed hashed 384-dim]
  Embed --> Chroma[(ChromaDB annual_report_chunks)]
  Ask[GET /api/reports/ask] --> Plan[_plan_queries deterministic expansion]
  Plan --> Retrieve[vector_store.search user-scoped; keyword fallback]
  Retrieve --> Merge[_merge_passages + latest-FY boost]
  Merge --> Cite[_citations]
  Merge --> Synth[_synthesise: LLM with REPORT_SYSTEM_PROMPT or deterministic extract]
  Synth --> Answer[Answer + citations]
  Cite --> Answer
```
