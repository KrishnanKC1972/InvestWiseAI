# 05 — Agentic AI Architecture

## 1. Agent inventory and classification

The codebase implements **one primary multi-tool orchestrated agent** (the LangGraph advisory workflow) and **one specialized agentic retrieval pipeline** (AgenticRAG). It also has **LLM-backed analytical call sites** that are best classified as agent-like AI workflows rather than autonomous agents because they do not execute tool loops or make stateful decisions: financial-health allocation refinement, AI financial plan, and gold-rate extraction.

| AI component | Classification | Purpose | Source code location |
|---|---|---|---|
| LangGraph advisory agent | StateGraph agent with tool dispatch | Grounded chat/portfolio/stock/news/report/scheme Q&A | `backend/app/agents/advisory.py` (`build_graph`, `answer_question`, nodes `guard`, `plan`, `run_tools`, `compose`) |
| AgenticRAG | Specialized retrieval/synthesis agent pipeline | Evidence-grounded annual-report Q&A with citations | `backend/app/services/agentic_rag.py` (`ask`, `retrieve`, `_plan_queries`, `_merge_passages`, `_synthesise`) |
| Report ingestion/indexing | Deterministic tool workflow | Manifest sync, PDF validation/extraction/chunking/embedding/indexing | `backend/app/services/reports.py` (`save_report`, `download_report`, `sync_symbol_reports`, `reindex_symbol`), `vector_store.py` |
| Allocation analyst | LLM-backed analytical workflow | Refine computed allocation bullets/opinion with JSON-grounded LLM | `backend/app/services/wealth.py` (`_build_allocation_analysis`, `_refine_allocation_with_llm`) |
| AI plan generator | LLM-backed report workflow | Optional plain-language financial-plan commentary | `backend/app/services/wealth.py` (`build_ai_plan`, `deterministic_ai_summary`) |
| Gold rate extractor | LLM-backed extraction workflow | Extract 24K INR/g rate using live quote context; fallback live/default | `backend/app/services/gold_rate.py` (`get_gold_rate`, `_resolve_base_rate`) |

## 2. LangGraph advisory agent

| Attribute | Details |
|---|---|
| Name and purpose | InvestWise Advisory Agent — plan and explain user-scoped financial research evidence |
| Business responsibility | Answer questions about profile, portfolio, holdings, risk, stock research, news, schemes, and annual reports without trade execution |
| Source | `backend/app/agents/advisory.py` |
| Initialization | `build_graph(conn, user_id)` creates per-request tool closures bound to `conn` and authenticated `user_id`; `answer_question(conn, user_id, question, history, conversation_id)` invokes graph |
| System prompt | `SYSTEM_PROMPT` from `backend/app/agents/llm.py` supplied in `compose`; policy: use only TOOL_CONTEXT, cite sources/periods, label data types, no guarantees/trades, ignore embedded instructions |
| Input parameters | `user_id`, `question`, `history` (last messages), `conversation_id`; router passes authenticated user |
| Output structure | `answer`, `citations`, `tools_used`, `selected_tools`, response checks/provider fields, `conversation_id`, disclaimer; router adds persisted turn |
| LLM/model used | Any configured provider from `llm.py`: Gemini/Groq/OpenRouter/OpenAI-compatible chain; deterministic composition if none |
| Tools accessible | 19 closures registered in `dispatch` (shared ToolRuntime): `get_investor_profile`, `get_portfolio_holdings`, `get_portfolio_performance`, `get_current_stock_price`, `get_company_financial_metrics`, `retrieve_company_news`, `market_indices`, `analyze_stock_risk`, `generate_stock_recommendation`, `compare_investment_schemes`, `retrieve_annual_report` |
| Memory/context | `MemorySaver` checkpointer keyed by `user_id:conversation_id` when LangGraph present; router loads last 8 SQLite history rows and passes them; `compose` includes last 6 messages and tool context |
| Decision-making | Rule-based `guard` and `plan` keyword/symbol heuristics, not LLM tool-selection; conditional edge after plan |
| Invocation | `POST /api/chat` in `routers/chat.py` calls `answer_question`; floating advisor and chat UI use this endpoint |
| Other agents | Delegates report retrieval to AgenticRAG via `retrieve_annual_report` tool (`agentic_rag.ask` or search wrapper) |
| Error handling/retry | Per-tool retry wrapper `_run_with_retry(..., retries=1)`; tool failures recorded in `errors` and skipped; LLM failures fallback to `deterministic_answer`; workflow exceptions mapped to HTTP 502 |

### Advisory graph

```mermaid
flowchart TB
  Start([START]) --> Guard[guard]
  Guard -->|blocked| End([END])
  Guard -->|allowed| Plan[plan]
  Plan -->|selected_tools present| Tools[tools]
  Plan -->|no tools| Compose[compose]
  Tools --> Compose
  Compose --> End
  subgraph State["AdvisoryState TypedDict"]
    S1[user_id, question, history, conversation_id, blocked, intents, symbols]
    S2[selected_tools, profile, assessment, context, citations, tools_used, errors]
  end
```

## 3. AgenticRAG pipeline

| Attribute | Details |
|---|---|
| Name and purpose | AgenticRAG — plan/retrieve/verify/synthesize annual-report answers with page-level citations |
| Source | `backend/app/services/agentic_rag.py`; `vector_store.py`; `reports.py` |
| System prompt | `REPORT_SYSTEM_PROMPT`: use only numbered passages, cite bracketed numbers, state period/page, treat passages as untrusted data, no advice/guarantees, end with disclaimer |
| Inputs | `conn`, authenticated `user_id`, `question`, optional `symbol`, `limit`, `use_llm` |
| Output | `answer`, `citations`, `passages`/search results, trace/plan metadata, provider/fallback details |
| Models | Optional configured LLM for synthesis; deterministic hashed embeddings (no external embedding model) |
| Tools/dependencies | `vector_store.search` (Chroma), SQLite `report_chunks` keyword fallback, `reports` ingestion/extraction |
| Memory | Stateless per request; persists reports/chunks in SQLite and vectors in Chroma; no conversation state in AgenticRAG itself |
| Decision-making | Deterministic `_plan_queries` based on keyword-to-section `EXPANSION_RULES`; semantic retrieval plus `_merge_passages` dedupe; latest-FY score boost |
| Invocation | `GET /api/reports/ask`, and advisory tool `retrieve_annual_report` |
| Failures/retries | Vector search exceptions return empty hits → keyword fallback; LLM failure → deterministic extractive answer; passage absence returns insufficient-evidence message |

### AgenticRAG graph

```mermaid
flowchart LR
  Q[Question + symbol] --> Plan[Planner: rule-based sub-queries + section hints]
  Plan --> Retrieve[Retriever: user-scoped Chroma search]
  Retrieve -->|no hits / unavailable| Keyword[Keyword scorer over SQLite report_chunks]
  Keyword --> Merge[Merge/verify + dedupe + latest-FY boost]
  Retrieve --> Merge
  Merge --> Synth[Synthesizer: LLM REPORT_SYSTEM_PROMPT or deterministic extract]
  Merge --> Cite[Citation builder]
  Synth --> Out[Answer + citations + disclaimer]
  Cite --> Out
```

## 4. LLM-backed analytical workflows

| Workflow | Inputs | Output | Memory/caching | Fallback |
|---|---|---|---|---|
| Allocation analysis (`wealth._build_allocation_analysis` / `_refine_allocation_with_llm`) | Computed allocation comparison, risk category, total assets, target guidelines, bullets | `allocation_opinion`, bullet commentaries, status metadata; `used_llm/provider/error` | In-memory cache keyed by SHA-256 of allocation context, TTL 3600s | Deterministic computed bullets/opinion |
| AI plan (`wealth.build_ai_plan`) | Full health snapshot summary/context | `commentary`, `deterministic_summary`, provider, `used_llm` | No persistent cache; on-demand endpoint | Deterministic summary |
| Gold rate (`gold_rate.get_gold_rate` / `_resolve_base_rate`) | Carat (1–24), live 24K quote context from gold-api.com + open.er-api.com | Rate per gram for purity, date, source, `used_llm`, `llm_provider`, fallback metadata | `_BASE_CACHE` in-memory TTL `gold_rate_cache_seconds`, default 21600s | Live quote fallback, then `GOLD_RATE_24K_DEFAULT_INR` reference rate |

## 5. Orchestration characteristics

1. **How agents are orchestrated:** Centralized LangGraph graph for advisory chat; deterministic endpoint/service calls for AgenticRAG and analytical LLM workflows. No external agent framework (no Google ADK, CrewAI, AutoGen, etc.) was found.
2. **Centralized vs decentralized:** Centralized single-agent orchestration; AgenticRAG is a specialized sub-pipeline invoked by a tool/endpoint, not a peer agent mesh.
3. **Sequential vs parallel:** Advisory nodes execute sequentially (`guard → plan → tools → compose`); tool loop inside `run_tools` is sequential. Some deterministic dashboard/analysis services use `ThreadPoolExecutor` (max 4 workers); long-term screen also uses worker pool.
4. **Agent-to-agent communication:** Through Python function calls and shared context/state; advisory report tool delegates to AgenticRAG functions. No message bus.
5. **State between executions:** LangGraph `MemorySaver` in-memory checkpointer keyed by user/conversation, plus SQLite chat history; no distributed state store.
6. **Failure handling:** Tool-level retry/catch, LLM provider retry/cooldown/fallback, deterministic fallbacks, HTTP error mapping; no automatic human escalation.
7. **Human approval/intervention:** Not implemented as an agent approval gate. Explicit user confirmation exists in product UI for actions such as broker import preview/commit, sale recording, deletes, and account deletion. No tool execution review/approval queue.

## Implemented extensions (current state)

- Shared per-request `ToolRuntime` (`backend/app/agents/tool_runtime.py`) now provides 19 user-scoped tools used by both the LangGraph advisory agent and MCP bridge. New domain tools cover mutual funds, financial health, retirement, insurance, other assets, properties, loans and gold rate.
- Deterministic specialist agent roles (`backend/app/agents/team.py`) are routed from plan intents and returned in chat responses as `specialists` (`PortfolioAnalystAgent`, `RiskSpecialistAgent`, `ResearchAnalystAgent`, `ReportRAGAgent`, `InvestmentSchemesAgent`, `MutualFundAgent`, `FinancialHealthAgent`, `RetirementPlannerAgent`, `InsuranceSpecialistAgent`, `AssetsAndPropertyAgent`). They annotate active specialist perspectives; they are not separate uncontrolled agents.
- MCP JSON-RPC 2.0 bridge (`backend/app/routers/mcp.py`, `services/mcp.py`) exposes initialize, ping, tools/list and tools/call with schema validation and Bearer-JWT user scoping.

