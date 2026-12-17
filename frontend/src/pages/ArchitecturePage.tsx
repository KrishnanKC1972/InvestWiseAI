import { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  Bot,
  Boxes,
  Brain,
  CheckCircle2,
  Code2,
  Coins,
  Database,
  DatabaseZap,
  ExternalLink,
  FileSearch,
  FileStack,
  Fingerprint,
  FolderTree,
  Gauge,
  GitBranch,
  Globe2,
  Layers3,
  ListChecks,
  LockKeyhole,
  Merge,
  MessageSquare,
  Printer,
  Quote,
  RefreshCw,
  Rocket,
  ScanText,
  Search,
  Server,
  ShieldCheck,
  Sparkles,
  Terminal,
  TestTube2,
  TriangleAlert,
  Waypoints,
  Workflow,
} from "lucide-react";
import { http } from "../api";
import { SectionHeader } from "../components/ui";

interface ComponentRow {
  category: string;
  name: string;
  responsibility: string;
  files: string;
}

interface SystemStatus {
  environment: string;
  providers: {
    market_provider: string;
    news_provider: string;
    fundamentals_provider: string;
    llm_provider: string;
  };
  features: Record<string, unknown>;
  observability?: {
    provider: string;
    enabled: boolean;
    project: string;
    traces: string[];
    evaluation?: {
      framework: string;
      dataset: string;
      experiment: string;
      golden_cases: number;
      golden_assertions: number;
    };
  };
  checked_at: string;
}

const STAGES = [
  {
    icon: Globe2,
    title: "React client",
    caption: "Presentation & interaction",
    items: ["Vite + React 19 + TypeScript", "Auth, password reset & protected routes", "Financial Health first, Portfolio Import, Equity Portfolio, Mutual Funds Portfolio", "Floating stock-aware advisor"],
  },
  {
    icon: Server,
    title: "FastAPI boundary",
    caption: "Authentication & contracts",
    items: ["JWT auth + PBKDF2 + password reset", "Pydantic validation", "Rate limiting + security headers", "21 REST routers + OpenAPI"],
  },
  {
    icon: Boxes,
    title: "Domain services",
    caption: "Deterministic intelligence",
    items: ["Portfolio valuation", "Risk capacity & tolerance", "Ratio math & stock risk", "Recommendations & schemes"],
  },
  {
    icon: Brain,
    title: "AgenticRAG",
    caption: "Plan → retrieve → verify → cite",
    items: ["5-year manifest ingestion", "Section-tagged chunk index", "User-scoped multi-query retrieval", "Latest-FY boost + page citations"],
  },
  {
    icon: Database,
    title: "Evidence & storage",
    caption: "Sources, cache and state",
    items: ["Render web service + GitHub auto-deploy", "SQLite + ChromaDB hybrid AgenticRAG", "LangGraph 19-tool agent + specialist roles", "LangSmith tracing + Gemini → Groq → OpenRouter fallback + MCP bridge"],
  },
];

const AGENTIC_RAG_PHASES = [
  {
    icon: FileStack,
    tag: "Ingest phase",
    title: "Official reports → local vector index",
    steps: [
      "Admin-curated manifest lists official annual/relevant report PDFs per symbol for a 5-year window.",
      "Sync enforces ALLOW_REPORT_DOWNLOAD, host allowlist, size cap and %PDF signature checks.",
      "SHA-256 dedupe, per-user/financial-year cache paths and metadata integrity checks.",
      "Page text extraction plus coarse section tagging (auditor, financials, risk, governance, debt, capex, segments, MD&A, ESG).",
      "Overlapping page-level chunks are embedded (offline hashed vectors) and upserted to ChromaDB with user/report/FY/section metadata.",
      "Reindex rebuilds vectors from cached chunks; the latest FY is prioritised while older years stay searchable as historical context.",
    ],
  },
  {
    icon: Brain,
    tag: "Query phase",
    title: "Question → grounded, cited answer",
    steps: [
      "Plan: the question is expanded into section-focused sub-queries (risk, audit, financials, governance, debt, ...).",
      "Retrieve: multi-query ChromaDB search filtered by the authenticated user_id and optional symbol.",
      "Fallback: deterministic keyword scoring when vectors are unavailable or below the similarity floor.",
      "Merge & verify: deduplicate passages, drop weak hits and apply the latest-financial-year score boost.",
      "Synthesise: the configured LLM answers only from the passages; otherwise a deterministic extractive answer is composed.",
      "Cite: every passage returns report, financial year, page, section and source URL.",
    ],
  },
];

const AGENTIC_RAG_COMPONENTS = [
  { icon: Waypoints, name: "Planner", detail: "Expands a question into focused sub-queries and section hints.", file: "agentic_rag.py · _plan_queries" },
  { icon: Search, name: "Retriever", detail: "Multi-query, user-scoped semantic search with keyword fallback.", file: "agentic_rag.py · retrieve" },
  { icon: Merge, name: "Merger / verifier", detail: "Dedupes passages, filters weak hits and applies latest-FY boost.", file: "agentic_rag.py · _merge_passages" },
  { icon: Sparkles, name: "Synthesizer", detail: "Grounded LLM answer or deterministic extractive answer.", file: "agentic_rag.py · ask / _synthesise" },
  { icon: Quote, name: "Citation builder", detail: "Report, FY, page, section and source URL per claim.", file: "agentic_rag.py · _citations" },
  { icon: Fingerprint, name: "Extraction & hashing", detail: "%PDF, size, SHA-256 dedupe and page extraction.", file: "reports.py · save_report" },
  { icon: ScanText, name: "Section tagging", detail: "Coarse annual-report section label per chunk.", file: "agentic_rag.py · section_for_text" },
  { icon: DatabaseZap, name: "Vector index", detail: "Chroma collection with user/report/FY/section metadata.", file: "vector_store.py" },
  { icon: RefreshCw, name: "Manifest ingestion", detail: "5-year sync, latest-FY prioritisation and reindex.", file: "reports.py · sync_symbol_reports" },
];

const AGENT_NODES = [
  { name: "guard", icon: ShieldCheck, detail: "Blocks trade execution and guaranteed-return requests." },
  { name: "plan", icon: ListChecks, detail: "Detects intent and symbols, then selects the required named tools." },
  { name: "tools", icon: Search, detail: "Runs the selected user-scoped tools with retry; report search uses AgenticRAG." },
  { name: "compose", icon: Sparkles, detail: "LLM wording constrained to context, or deterministic answer; citations validated." },
];

const AGENT_TOOLS = [
  "get_investor_profile", "get_portfolio_holdings", "get_current_stock_price",
  "get_company_financial_metrics", "retrieve_annual_report", "retrieve_company_news",
  "analyze_stock_risk", "generate_stock_recommendation", "compare_investment_schemes",
  "get_portfolio_performance", "market_indices", "get_mutual_fund_summary",
  "get_financial_health_summary", "get_retirement_projection", "get_insurance_coverage",
  "get_other_assets_summary", "get_property_summary", "get_loan_summary", "get_current_gold_rate",
];

const LLM_TOOL_GROUPS = [
  {
    title: "Profile & portfolio tools",
    icon: Fingerprint,
    tone: "blue",
    tools: [
      { name: "get_investor_profile", detail: "Investor profile, risk scores and category.", usedBy: ["Advisory chat", "Floating advisor"] },
      { name: "get_portfolio_holdings", detail: "Holdings, valuation, allocation and concentration.", usedBy: ["Advisory chat", "Floating advisor"] },
      { name: "get_portfolio_performance", detail: "Portfolio return, benchmark and data freshness.", usedBy: ["Advisory chat", "Floating advisor"] },
    ],
  },
  {
    title: "Market & evidence tools",
    icon: Globe2,
    tone: "green",
    tools: [
      { name: "get_current_stock_price", detail: "Labelled delayed/simulated/unavailable quote.", usedBy: ["Advisory chat", "Stock research"] },
      { name: "get_company_financial_metrics", detail: "Deterministic fundamentals with source and period.", usedBy: ["Advisory chat", "Stock research"] },
      { name: "retrieve_company_news", detail: "Deduplicated, classified headlines and severity.", usedBy: ["Advisory chat", "Stock research"] },
      { name: "market_indices", detail: "Index context for market-level questions.", usedBy: ["Advisory chat"] },
    ],
  },
  {
    title: "Risk & decision tools",
    icon: Gauge,
    tone: "amber",
    tools: [
      { name: "analyze_stock_risk", detail: "Rule-based risk score and category-level findings.", usedBy: ["Advisory chat", "Stock research"] },
      { name: "generate_stock_recommendation", detail: "Research classification with evidence and suitability.", usedBy: ["Advisory chat", "Stock research"] },
      { name: "compare_investment_schemes", detail: "Suitability-aware scheme comparison.", usedBy: ["Advisory chat", "Schemes page"] },
    ],
  },
  {
    title: "Document intelligence / AgenticRAG",
    icon: FileSearch,
    tone: "purple",
    tools: [
      { name: "retrieve_annual_report", detail: "Calls hybrid AgenticRAG plan → retrieve → rerank → verify → cite.", usedBy: ["Advisory chat", "Stock research", "AgenticRAG"] },
    ],
  },
  {
    title: "Financial planning, domain & MCP tools",
    icon: Layers3,
    tone: "blue",
    tools: [
      { name: "get_mutual_fund_summary", detail: "Mutual-fund holdings, returns, XIRR, expense, overlap and actions.", usedBy: ["Advisory chat", "Mutual Funds specialist", "MCP clients"] },
      { name: "get_financial_health_summary", detail: "Net worth, allocation bullets, ratios, recommendations and executive summary.", usedBy: ["Advisory chat", "Financial Health specialist", "MCP clients"] },
      { name: "get_retirement_projection", detail: "Retirement scenarios, spouse-income duration and corpus adequacy.", usedBy: ["Advisory chat", "Retirement specialist", "MCP clients"] },
      { name: "get_insurance_coverage", detail: "Health/life cover, premiums and investment-policy values.", usedBy: ["Advisory chat", "Insurance specialist", "MCP clients"] },
      { name: "get_other_assets_summary", detail: "Deposits, PF, ULIP, gold, unlisted and business investments.", usedBy: ["Advisory chat", "Assets specialist", "MCP clients"] },
      { name: "get_property_summary", detail: "Property values, ownership-attributable equity and occupancy.", usedBy: ["Advisory chat", "Assets & Property specialist", "MCP clients"] },
      { name: "get_loan_summary", detail: "Outstanding debt, EMI, interest and recommendations.", usedBy: ["Advisory chat", "Assets & Property specialist", "MCP clients"] },
      { name: "get_current_gold_rate", detail: "Current INR per gram rate for the requested carat purity.", usedBy: ["Advisory chat", "Gold/Assets specialist", "MCP clients"] },
    ],
  },
];

const ASSESSMENT_DOMAINS = [
  { id: "01", title: "Executive architecture overview", finding: "Modular monolith: React/Vite SPA → FastAPI → deterministic domain services → SQLite/Chroma/local files, deployed as a Render web service with GitHub auto-deploy and /api/health checks. LLMs are optional grounded call sites with deterministic fallbacks; LangSmith traces agent, tool, LLM and RAG runs; Render free-instance local state is the main scale constraint.", evidence: "main.py, config.py, db.py, requirements.txt, services/*, render deployment" },
  { id: "02", title: "High-level architecture", finding: "One API boundary and one browser client. FastAPI serves the Vite production build through SPAStaticFiles on Render; Vite dev proxy remains for local development. Deployments auto-run from GitHub main with build + health checks.", evidence: "main.py SPAStaticFiles, vite.config.ts, start.ps1, Render service" },
  { id: "03", title: "Detailed component architecture", finding: "21 routers (including auth, password reset, wealth, broker import, mutual funds, properties, assets, insurance, loans, retirement, long-term, chat, system, MCP) delegate to domain services; agents receive conn + authenticated user_id; Chroma is optional and report files/caches are local.", evidence: "routers/*, services/*, agents/*, db.py" },
  { id: "04", title: "End-to-end workflow", finding: "Endpoint choice selects deterministic service vs chat/AgenticRAG. Advisory graph runs guard → plan → conditional tools → compose; reports ask runs plan → retrieve → verify → synthesise/cite. Error paths degrade to labelled fallbacks.", evidence: "advisory.py, agentic_rag.py, routers/chat.py, reports.py" },
  { id: "05", title: "Agentic AI architecture", finding: "Centralized LangGraph advisory agent with 19 shared tools, deterministic specialist role routing, MCP JSON-RPC tool bridge and hybrid AgenticRAG; no uncontrolled multi-agent mesh. State uses MemorySaver + SQLite history; human approval exists only as UI confirmations.", evidence: "agents/advisory.py, agents/team.py, agents/tool_runtime.py, routers/mcp.py, agentic_rag.py" },
  { id: "06", title: "LLM integration architecture", finding: "Central llm.py provider chain (Gemini → Groq → OpenRouter → OpenAI-compatible), 45s HTTP timeout, retries/cooldown/fallback, no streaming/token budgets. Embeddings are local hashed 384-dim vectors, not an external embedding model.", evidence: "agents/llm.py, vector_store.py, config.py" },
  { id: "07", title: "Tools, APIs & integrations", finding: "19 user-scoped advisory tools wrap deterministic services/AgenticRAG and are exposed through both LangGraph and MCP JSON-RPC; external providers include yfinance, optional Alpha Vantage, MFAPI, gold/FX APIs and allowlisted report hosts. Alpha Vantage/Chroma/report downloads are optional/disabled by default.", evidence: "tool_runtime.py, advisory.py TOOL_DEFINITIONS, routers/mcp.py, requirements.txt, services/*" },
  { id: "08", title: "RAG & knowledge management", finding: "AgenticRAG ingests manifest/uploaded PDFs with %PDF/hash/host checks, 1200-char overlap-180 chunks, section tags, Chroma upsert plus keyword retrieval; hybrid vector+keyword fusion and lexical reranking with latest-FY priority; citations include symbol/FY/page/section.", evidence: "reports.py, agentic_rag.py, vector_store.py" },
  { id: "09", title: "Data flow & state management", finding: "SQLite stores domain/chat/report/audit state and hashed single-use password-reset tokens; local directories store PDFs/statements/caches; in-memory caches/MemorySaver are process-local and the Render free instance disk is ephemeral. Cross-module duplicates (e.g., insurance investment vs other assets) are warned in UI/notes but not universally enforced.", evidence: "db.py, services, agents, wealth.py" },
  { id: "10", title: "End-to-end connectivity matrix", finding: "Browser→API REST/JWT; API→SQLite; agent tools→services/RAG; services→providers via httpx/SDK; Chroma optional fallback. Single SQLite/Chroma/backend process and in-memory limiters/checkpointers are potential SPOF/scale constraints.", evidence: "10_End_to_End_Connectivity_Matrix.md, llm.py, main.py" },
  { id: "11", title: "Security & governance", finding: "PBKDF2 + HS256 JWT, hashed single-use password-reset tokens with 30-minute expiry and SMTP email delivery, user-scoped SQL/vector filters, audit logs, validation, security headers and Render environment-managed secrets are implemented. Gaps: fail-closed secret enforcement, MFA/refresh rotation, token storage/CSP, encryption at rest, shared rate limiting and prompt/output hardening.", evidence: "security.py, auth.py, mailer.py, deps.py, main.py, 11_Security_and_Governance.md" },
  { id: "12", title: "Performance, scalability & reliability", finding: "Provider caches and ThreadPoolExecutor (max 4) help deterministic work, but synchronous LLM/document calls, sequential report sync, SQLite/Chroma locks and in-memory state limit concurrency. Add background jobs, shared cache/limiter and managed storage.", evidence: "12_Performance_and_Scalability.md, reports.py, long_term.py, llm.py" },
  { id: "13", title: "Code-level mapping", finding: "Source paths, key functions, dependency map and traced POST /api/chat + GET /api/reports/ask flows are documented. Some doc/catalog drift exists (e.g., market_indices dispatch vs TOOL_DEFINITIONS; AgenticRAG LLM-plan docstring).", evidence: "13_Code_Level_Architecture_Mapping.md, advisory.py, agentic_rag.py" },
  { id: "14", title: "Gaps, target state & roadmap", finding: "Render deployment, health checks, LangSmith tracing/evaluation and password reset are implemented. Priority path: fail-closed security/backups → model gateway + token/cost budgets + prompt registry → persistent PostgreSQL/object storage/worker queue/shared Redis on Render → RAG embeddings/reranking and enterprise scale. Preserve deterministic-first architecture.", evidence: "14_Architecture_Gap_Assessment.md, 15_Target_State_Architecture_and_Roadmap.md, docs/LangSmith_Observability_Evaluation.md" },
];

const ASSESSMENT_CONNECTIVITY = [
  ["React SPA", "FastAPI /api/*", "HTTPS/HTTP REST; JSON/multipart", "Bearer JWT", "Vite proxy in dev; SPAStaticFiles in production/Render; ApiError maps FastAPI detail"],
  ["GitHub main", "Render web service", "Build: pip backend + npm build frontend; start Uvicorn on $PORT", "Render GitHub connection + env vars", "Auto-deploy, /api/health check; free-instance disk is ephemeral"],
  ["Observability", "LangSmith API", "HTTPS SDK spans for agent, nodes, tools, LLM and AgenticRAG", "LANGSMITH_API_KEY / LANGCHAIN_API_KEY", "Safe no-op without key; evaluation experiments log golden_pass and assertion_accuracy feedback"],
  ["FastAPI routers", "SQLite app.db", "In-process sqlite3; parameterized SQL", "App-level user_id scope", "SQLite WAL, FK on, timeout 30s; commits/rollbacks via get_db"],
  ["Advisory graph + MCP", "19 tools via shared ToolRuntime + services", "Python calls / HTTP JSON-RPC MCP bridge", "Authenticated user context; bearer JWT for MCP", "Sequential tool loop; retry once per tool; MCP argument schema validation; per-tool errors collected"],
  ["Services / agents", "LLM providers", "HTTPS POST via httpx (timeout 45s)", "Provider API keys from env", "Retries/backoff + quota cooldown + provider chain + deterministic fallback"],
  ["Reports / AgenticRAG", "ChromaDB + SQLite chunks", "In-process Chroma client / SQLite", "Local user_id metadata filter", "Optional Chroma; keyword fallback on unavailable/empty hits"],
  ["Services", "External market/data APIs", "yfinance SDK / httpx HTTPS", "Varies (Alpha Vantage key; public others)", "Caches, labelled demo/unavailable fallbacks, timeouts, host allowlist for reports"],
];

const ASSESSMENT_GAPS = [
  { priority: "Critical/High", area: "Security & secrets", current: "PBKDF2 + JWT; hashed single-use password-reset tokens (30-min expiry, SMTP email); Render env-managed secrets. Still: weak-secret warning only, JWT in localStorage, no MFA/refresh rotation, in-memory rate limiter", action: "Fail-closed production config, secret manager, secure session/refresh flow, shared rate limiting, CSP/HSTS, encryption at rest" },
  { priority: "High", area: "Scale & shared state", current: "Single Render web service (free instance, ephemeral local disk); in-memory caches/limiter/MemorySaver; local SQLite/Chroma/files", action: "Stateless API workers, persistent disk or PostgreSQL + migrations, Redis shared cache/limits/state, object storage, managed/versioned vector index" },
  { priority: "High", area: "Long-running synchronous work", current: "45s LLM calls + retries and sequential report sync/extract/index inside requests", action: "Background job queue with progress/status endpoints; bounded async execution; streaming chat/AgenticRAG" },
  { priority: "High", area: "Model gateway & observability", current: "LangSmith traces agent/tool/LLM/RAG runs and logs golden evaluation experiments; no token/cost budgets, central prompt registry or provider circuit breaker yet", action: "Central model gateway, prompt registry/versioning, token/cost telemetry, OpenTelemetry metrics, provider circuit breakers" },
  { priority: "High", area: "Tool & agent governance", current: "Tool closures in build_graph; deterministic heuristics; catalog drift for market_indices", action: "Typed tool registry with schemas/scopes/timeouts/citation contracts, tool/permission tests, approval hooks where policy requires" },
  { priority: "High", area: "RAG retrieval quality", current: "Offline hashed 384-dim embeddings, character chunks, sequential keyword fallback, no reranker; docstring overstates LLM planner", action: "Finance embeddings, layout/table-aware chunking, hybrid retrieval + reranker, retrieval evaluation, aligned docs" },
  { priority: "High", area: "Source-of-truth / duplicate data", current: "Same economic asset can be entered in multiple modules; cross-module dedupe is warning/docs only", action: "Canonical module per asset type, link/dedupe keys, reconciliation warnings and tests" },
  { priority: "Medium", area: "Quality & operations", current: "93 pytest tests, 62 golden assertions, LangSmith experiment logging and Render auto-deploy health checks; still limited CI/IaC, backup/restore and chaos coverage", action: "CI gates, contract/golden/RAG evals, load/security/chaos tests, IaC manifests, backup/restore runbooks" },
];

const ASSESSMENT_ROADMAP = [
  { phase: "Phase 0", title: "Immediate hardening", detail: "Render deployment + health checks are live. Next: fail-closed production config, secret enforcement, sanitized errors, backups/integrity checks, CI baseline (tests/build/dependency/secret scan)." },
  { phase: "Phase 1", title: "Governance & observability", detail: "LangSmith tracing and golden evaluation experiments are live. Next: error envelope, shared rate-limit/cache, model gateway + token/cost budgets, typed tool registry, RAG evaluation fixtures." },
  { phase: "Phase 2", title: "Data & background platform", detail: "PostgreSQL + persistent storage on Render, migrations/repository layer, encrypted object storage, worker queue for report sync/reindex/LLM commentary, durable agent state, dedupe linking." },
  { phase: "Phase 3", title: "RAG & enterprise scale", detail: "Finance embeddings/reranker/hybrid retrieval/versioned reindex, streaming responses, parallel read-only tools, circuit breakers, MFA/refresh tokens, IaC/load/chaos tests." },
];

const ASSESSMENT_DELIVERABLES = [
  ["01_Executive_Architecture_Overview.md", "Executive overview, method, strengths, risks, index"],
  ["02_High_Level_Architecture.md", "Context, high-level/logical/physical/dependency diagrams"],
  ["03_Detailed_Component_Architecture.md", "Frontend/backend/services/agents/storage/components"],
  ["04_End_to_End_Workflow.md", "Business, API, agent, LLM, fallback and ingestion workflows (Mermaid)"],
  ["05_Agentic_AI_Architecture.md", "Agent inventory, orchestration, tools, state, failures, interaction diagram"],
  ["06_LLM_Integration_Architecture.md", "Providers/models/params, fallback, call sites, model-use matrix"],
  ["07_Tools_API_Integration.md", "Tool and external-service catalogue, attributes, integration diagram"],
  ["08_RAG_Architecture.md", "Ingestion, chunking, embedding, retrieval, citations, RAG workflows"],
  ["09_Data_Flow_and_State_Management.md", "Data flows, state stores, consistency/retention observations"],
  ["10_End_to_End_Connectivity_Matrix.md", "Component connectivity matrix + optional/duplicate/SPOF findings"],
  ["11_Security_and_Governance.md", "Implemented controls, risks and prioritized governance improvements"],
  ["12_Performance_and_Scalability.md", "Latency/concurrency/caching bottlenecks and recommendations"],
  ["13_Code_Level_Architecture_Mapping.md", "Module/function map, dependency map, traced chat and report-ask requests"],
  ["14_Architecture_Gap_Assessment.md", "Gap register with current state, impact, remedy, priority, complexity"],
  ["15_Target_State_Architecture_and_Roadmap.md", "Current vs target diagrams, comparison, phased roadmap, guardrails"],
];

const LLM_CALL_SITES = [
  {
    icon: MessageSquare,
    title: "Advisory chat + floating advisor",
    file: "advisory.py · compose node → llm.generate",
    detail: "Guard → plan → selected tools → compose. LLM wording is restricted to tool context; deterministic grounded answer otherwise.",
  },
  {
    icon: FileSearch,
    title: "AgenticRAG synthesis",
    file: "agentic_rag.py · ask / _synthesise → llm.generate",
    detail: "Passages are planned, retrieved, merged and verified; the LLM only writes from numbered passages and page citations.",
  },
  {
    icon: Brain,
    title: "Financial health allocation opinion",
    file: "wealth.py · _build_allocation_analysis → llm.generate",
    detail: "Python computes current/target/drift bullets; the LLM refines commentary and adjustment wording using strict JSON grounding, cached for 1 hour.",
  },
  {
    icon: Sparkles,
    title: "AI financial-planning commentary",
    file: "wealth.py · build_ai_plan → llm.generate",
    detail: "Generates plain-language commentary from the health snapshot on demand, with deterministic summary fallback.",
  },
  {
    icon: Coins,
    title: "Gold rate extraction",
    file: "gold_rate.py · get_gold_rate → llm.generate",
    detail: "LLM extracts 24K INR/gram using live XAU/USD and USD/INR quote context; falls back to the live quote, then a labelled reference rate.",
  },
  {
    icon: Server,
    title: "Provider chain & fallback",
    file: "llm.py · generate",
    detail: "Gemini → Groq → OpenRouter → OpenAI-compatible fallback with retries, quota cooldowns and deterministic fallback across all call sites.",
  },
  {
    icon: Waypoints,
    title: "MCP bridge & specialist agent team",
    file: "routers/mcp.py · agents/tool_runtime.py · agents/team.py",
    detail: "MCP JSON-RPC endpoint exposes 19 user-scoped tools; ToolRuntime is shared with advisory graph. Specialist roles route portfolio, risk, research, RAG, mutual-fund, health, retirement, insurance and asset tools.",
  },
];

const FLOWS = [
  {
    title: "Zerodha / CSV import",
    tag: "Portfolio ingestion",
    steps: [
      "Upload .xlsx/.xls/.csv → scan for the holdings header row.",
      "Map Symbol, Quantity Available, Average Price, Sector; canonicalise -T/-BE suffixes.",
      "Snapshot replace or weighted-average merge per user choice.",
      "Write holdings to SQLite; value positions with labelled quotes.",
      "Return import summary + skipped-row warnings to the UI.",
    ],
  },
  {
    title: "Stock intelligence",
    tag: "Analysis request",
    steps: [
      "Resolve symbol/exchange and the user's portfolio weight.",
      "Fetch quote, history, provider fundamentals and deduplicated news.",
      "Calculate ratios deterministically; skip unavailable inputs.",
      "Score risk dimensions and build a research classification.",
      "Attach suitability, confidence, monitoring conditions and sources.",
    ],
  },
  {
    title: "Advisory chat",
    tag: "LangGraph workflow",
    steps: [
      "Question enters guard; trade/guarantee requests are refused.",
      "Plan identifies stock, portfolio, risk, news, report or scheme intent and selects tools.",
      "Run the selected named tools using only the authenticated user_id; report search delegates to AgenticRAG.",
      "Compose from compact context with citations and freshness labels; validate citations and disclaimer.",
      "Persist user/assistant messages and citations to SQLite; state is checkpointed per conversation.",
    ],
  },
  {
    title: "AgenticRAG ingestion",
    tag: "Document intelligence",
    steps: [
      "Sync the last 5 years from the official-URL manifest (or an authorized upload).",
      "Enforce %PDF signature, size cap, host allowlist and SHA-256 dedupe.",
      "Extract page text, tag each chunk's section and split with overlap.",
      "Embed with offline hashed vectors and upsert to ChromaDB with user/report/FY/section metadata.",
      "Reindex on demand; keep all years and prioritise the newest FY in retrieval.",
    ],
  },
  {
    title: "AgenticRAG query",
    tag: "Grounded retrieval",
    steps: [
      "Plan section-focused sub-queries for the question.",
      "Run multi-query ChromaDB search scoped to the authenticated user_id.",
      "Fall back to deterministic keyword scoring if vectors are unavailable.",
      "Merge/verify passages and boost the latest financial year per symbol.",
      "Synthesise with the LLM or deterministic extract; return page-level citations.",
    ],
  },
  {
    title: "Dashboard aggregation",
    tag: "Read model",
    steps: [
      "Load holdings and risk profile for the current user.",
      "Value holdings and compute allocation, HHI and benchmark context.",
      "Analyse holdings in parallel with cached evidence services.",
      "Aggregate risk distribution, review queue, news and schemes.",
      "Expose source/freshness status with every KPI.",
    ],
  },
];

const COMPONENTS: ComponentRow[] = [
  // Backend core
  { category: "Backend core", name: "main.py", responsibility: "FastAPI app, lifespan, CORS, rate limit, security headers, request tracing, SPA mount.", files: "backend/app/main.py" },
  { category: "Backend core", name: "config.py", responsibility: "Environment settings, storage paths, provider modes, disclaimer constants.", files: "backend/app/config.py" },
  { category: "Backend core", name: "db.py", responsibility: "SQLite schema, connection factory and FastAPI DB dependency.", files: "backend/app/db.py" },
  { category: "Backend core", name: "security.py", responsibility: "PBKDF2-SHA256 password hashing and signed JWT issue/verify.", files: "backend/app/security.py" },
  { category: "Backend core", name: "deps.py", responsibility: "Bearer auth dependency and audit-log helper.", files: "backend/app/deps.py" },
  { category: "Backend core", name: "schemas.py", responsibility: "Pydantic contracts for auth, profile, holdings, sales, chat, reports.", files: "backend/app/schemas.py" },
  { category: "Backend core", name: "seed.py", responsibility: "Development-only demo investor, risk answers and holdings.", files: "backend/app/seed.py" },
  { category: "Backend core", name: "Runtime configuration", responsibility: "Dependencies, environment template and PowerShell run helpers.", files: "backend/requirements.txt · .env.example · run_api.ps1 · run_tests.ps1 · run_eval.ps1" },

  // Routers
  { category: "API routers", name: "auth.py", responsibility: "Register, login, current user, forgot/reset password (hashed single-use tokens, SMTP email) and password-confirmed account deletion.", files: "backend/app/routers/auth.py" },
  { category: "API routers", name: "profile.py", responsibility: "Profile CRUD, questionnaire and risk assessment persistence.", files: "backend/app/routers/profile.py" },
  { category: "API routers", name: "portfolio.py", responsibility: "Holdings CRUD, Zerodha/CSV import, sale recording, realised gains.", files: "backend/app/routers/portfolio.py" },
  { category: "API routers", name: "market.py", responsibility: "Quote, history, corporate actions, indices and provider status.", files: "backend/app/routers/market.py" },
  { category: "API routers", name: "analysis.py", responsibility: "Stock fundamentals, risk, recommendation and portfolio-wide analysis.", files: "backend/app/routers/analysis.py" },
  { category: "API routers", name: "news.py", responsibility: "Per-stock and portfolio news with review aggregation.", files: "backend/app/routers/news.py" },
  { category: "API routers", name: "reports.py", responsibility: "PDF upload/download, cache listing, retrieval search and deletion.", files: "backend/app/routers/reports.py" },
  { category: "API routers", name: "schemes.py", responsibility: "Profile-aware investment scheme comparison.", files: "backend/app/routers/schemes.py" },
  { category: "API routers", name: "dashboard.py", responsibility: "Authenticated dashboard read model.", files: "backend/app/routers/dashboard.py" },
  { category: "API routers", name: "chat.py", responsibility: "Conversation history and LangGraph chat invocation.", files: "backend/app/routers/chat.py" },
  { category: "API routers", name: "system.py", responsibility: "Provider status, feature flags and user audit trail.", files: "backend/app/routers/system.py" },

  // Services
  { category: "Domain services", name: "market_data.py", responsibility: "yfinance/demo adapters, delay labels, stale cache, history, actions, benchmark.", files: "backend/app/services/market_data.py" },
  { category: "Domain services", name: "fundamentals.py", responsibility: "Provider/seed fundamentals, deterministic ratios, metric sources and periods.", files: "backend/app/services/fundamentals.py" },
  { category: "Domain services", name: "news.py", responsibility: "News adapters, deduplication, keyword sentiment/severity and impact notes.", files: "backend/app/services/news.py" },
  { category: "Domain services", name: "portfolio.py", responsibility: "Valuation, allocation, HHI, benchmark, Zerodha/CSV parser.", files: "backend/app/services/portfolio.py" },
  { category: "Domain services", name: "risk.py", responsibility: "Seven-question tolerance, capacity model, category constraints and rationale.", files: "backend/app/services/risk.py" },
  { category: "Domain services", name: "analysis.py", responsibility: "Stock risk dimensions, evidence, research labels and investor suitability.", files: "backend/app/services/analysis.py" },
  { category: "Domain services", name: "reports.py", responsibility: "Report hashing, cache paths, PDF extraction, section-tagged chunks, manifest sync, latest-FY reindex and keyword fallback.", files: "backend/app/services/reports.py" },
  { category: "Domain services", name: "vector_store.py", responsibility: "ChromaDB persistent index with section metadata, latest-FY boosting, user filters and offline hashed embeddings.", files: "backend/app/services/vector_store.py" },

  // AgenticRAG (highlighted)
  { category: "AgenticRAG", name: "agentic_rag.py", responsibility: "Planner, multi-query retriever, merge/verifier, latest-FY prioritisation, LLM/deterministic synthesis and page citations.", files: "backend/app/services/agentic_rag.py" },
  { category: "AgenticRAG", name: "Report manifest", responsibility: "Admin-curated official annual/relevant report PDF URLs per symbol for the 5-year ingestion window.", files: "backend/data/report_manifest.json · report_manifest.example.json" },
  { category: "AgenticRAG", name: "Ingestion & reindex", responsibility: "Manifest sync, %PDF/size/SHA-256 checks, section chunking, Chroma indexing and reindex of cached reports.", files: "backend/app/services/reports.py · sync_symbol_reports · reindex_symbol" },
  { category: "AgenticRAG", name: "AgenticRAG tests", responsibility: "Ask endpoint, latest-year priority, section/manifest parsing and endpoint coverage.", files: "backend/tests/test_agentic_rag.py" },
  { category: "Domain services", name: "schemes.py", responsibility: "Risk/horizon/liquidity suitability scoring and illustrative projections.", files: "backend/app/services/schemes.py" },
  { category: "Domain services", name: "dashboard.py", responsibility: "Parallel aggregation of KPIs, allocations, risk, news and scheme read model.", files: "backend/app/services/dashboard.py" },
  { category: "Domain services", name: "demo_data.py", responsibility: "Explicitly labelled synthetic prices, fundamentals, news and schemes for offline mode.", files: "backend/app/services/demo_data.py" },

  // Agent
  { category: "Agent layer", name: "advisory.py", responsibility: "LangGraph state, guard/plan/tools/compose nodes, 19 named tools, deterministic specialist routing, MemorySaver checkpointer, citations, fallback synthesis.", files: "backend/app/agents/advisory.py" },
  { category: "Agent layer", name: "llm.py", responsibility: "Gemini, Groq, OpenRouter and OpenAI-compatible adapters with retry/backoff, quota cooldown and fallback chain.", files: "backend/app/agents/llm.py" },
  { category: "Agent layer", name: "tool_runtime.py", responsibility: "Shared per-request user-scoped ToolRuntime exposing 19 tool closures to LangGraph advisory agent and MCP bridge.", files: "backend/app/agents/tool_runtime.py" },
  { category: "Agent layer", name: "team.py", responsibility: "Specialist agent definitions and deterministic intent-to-specialist routing for portfolio, risk, research, RAG, schemes, MF, wealth, retirement, insurance and assets.", files: "backend/app/agents/team.py" },
  { category: "Agent layer", name: "mcp.py (service + router)", responsibility: "Model Context Protocol JSON-RPC 2.0 endpoint (/api/mcp): initialize, ping, tools/list, tools/call with schema validation and Bearer auth; exposes the shared 19-tool catalogue.", files: "backend/app/services/mcp.py · backend/app/routers/mcp.py" },
  { category: "Agent layer", name: "observability.py + mailer.py", responsibility: "LangSmith trace spans/client for agent workflows, tools, LLM and RAG; SMTP password-reset email delivery with safe logging.", files: "backend/app/services/observability.py · backend/app/services/mailer.py" },
  { category: "Agent layer", name: "wealth.py allocation analyst", responsibility: "Financial health aggregation, allocation bullet analysis with LLM JSON refinement and cached fallback, AI financial-plan commentary.", files: "backend/app/services/wealth.py" },
  { category: "Agent layer", name: "gold_rate.py", responsibility: "LLM gold-rate extraction using live XAU/USD and USD/INR quote context, 6-hour cache, live quote and fallback reference chain.", files: "backend/app/services/gold_rate.py" },

  // Frontend shell
  { category: "Frontend shell", name: "main.tsx", responsibility: "React root, StrictMode, BrowserRouter and AuthProvider.", files: "frontend/src/main.tsx" },
  { category: "Frontend shell", name: "App.tsx", responsibility: "Lazy route map, protected layout and fallback pages.", files: "frontend/src/App.tsx" },
  { category: "Frontend shell", name: "api.ts", responsibility: "Fetch wrapper, bearer token, typed errors, formatting and file download.", files: "frontend/src/api.ts" },
  { category: "Frontend shell", name: "auth.tsx", responsibility: "Session persistence, login/register, /me validation and unauthorized handling.", files: "frontend/src/auth.tsx" },
  { category: "Frontend shell", name: "types.ts", responsibility: "Shared TypeScript contracts for API payloads and UI models.", files: "frontend/src/types.ts" },
  { category: "Frontend shell", name: "styles.css", responsibility: "Design system, responsive layouts, charts, tables, chat and print styles.", files: "frontend/src/styles.css" },
  { category: "Frontend shell", name: "Build configuration", responsibility: "Vite proxy, TypeScript strictness, favicon and package scripts.", files: "frontend/vite.config.ts · tsconfig.json · package.json · index.html · public/favicon.svg" },

  // Frontend components
  { category: "Frontend components", name: "Layout.tsx", responsibility: "Sidebar with Financial Health first, Portfolio Import, Equity Portfolio, Mutual Funds Portfolio, Retirement Planning and other modules; topbar, route titles, architecture button and responsive navigation.", files: "frontend/src/components/Layout.tsx" },
  { category: "Frontend components", name: "FloatingAdvisor.tsx", responsibility: "Bottom-right stock-aware quick chat with citations and session state.", files: "frontend/src/components/FloatingAdvisor.tsx" },
  { category: "Frontend components", name: "ui.tsx", responsibility: "Shared loading, error, badge, risk/recommendation pills and stat cards.", files: "frontend/src/components/ui.tsx" },

  // Pages
  { category: "Frontend pages", name: "WealthPage.tsx", responsibility: "Financial Health & Wealth Management Dashboard (first menu item): net worth, 10 ratios, overall summary/common opinion & recommendation, priority actions, snapshots, PDF/Excel, inline risk-profile updater.", files: "frontend/src/pages/WealthPage.tsx" },
  { category: "Frontend pages", name: "LoginPage.tsx", responsibility: "Sign-in, registration, demo entry, forgot-password and reset-password flows, product/risk disclosures.", files: "frontend/src/pages/LoginPage.tsx" },
  { category: "Frontend pages", name: "DashboardPage.tsx", responsibility: "Equity Portfolio page: KPIs, allocation/risk charts, filters, review queue, news, indicators, schemes, manual holding entry and realised gains (Investor cockpit hero removed).", files: "frontend/src/pages/DashboardPage.tsx" },
  { category: "Frontend pages", name: "BrokerImportPage.tsx", responsibility: "Portfolio Import: multi-broker statement preview, editable rows, duplicate protection, reconciliation and private original download.", files: "frontend/src/pages/BrokerImportPage.tsx" },
  { category: "Frontend pages", name: "ConsolidatedPortfolioPage.tsx", responsibility: "Broker-wise and consolidated stock/MF views, grouping by ISIN/scheme, broker distribution and import history.", files: "frontend/src/pages/ConsolidatedPortfolioPage.tsx" },
  { category: "Frontend pages", name: "MutualFundsPage.tsx", responsibility: "Mutual Funds Portfolio: statement upload/manual entry, NAV analysis, XIRR, risk metrics, overlap, SIP actions and broker views.", files: "frontend/src/pages/MutualFundsPage.tsx" },
  { category: "Frontend pages", name: "PropertiesPage.tsx", responsibility: "Editable real-estate properties, ownership share, valuation history, rent/yield, land details and linked loans.", files: "frontend/src/pages/PropertiesPage.tsx" },
  { category: "Frontend pages", name: "AssetsPage.tsx", responsibility: "FDs, savings, EPF/PPF/VPF, ULIPs, gold, unlisted shares and other financial assets.", files: "frontend/src/pages/AssetsPage.tsx" },
  { category: "Frontend pages", name: "LoansPage.tsx", responsibility: "Loan CRUD, EMI/amortisation schedules, debt ratios and prepayment/refinance priorities.", files: "frontend/src/pages/LoansPage.tsx" },
  { category: "Frontend pages", name: "RetirementPage.tsx", responsibility: "Retirement Planning: spouse age/income/retirement age, children details with dependent status and education/foreign studies/travel/marriage goal estimates, self/spouse pension schemes (EPF/NPS/pension/annuity/APY), scenarios, corpus gap and monthly investment required.", files: "frontend/src/pages/RetirementPage.tsx" },
  { category: "Frontend pages", name: "LongTermPage.tsx", responsibility: "Top 30 fundamental research screen (10 Large/Mid/Small caps) with scoring, filters, fair-value range and scenarios.", files: "frontend/src/pages/LongTermPage.tsx" },
  { category: "Frontend pages", name: "StockDetailPage.tsx", responsibility: "Quote/history, fundamentals, risk evidence, recommendation, news and report RAG.", files: "frontend/src/pages/StockDetailPage.tsx" },
  { category: "Frontend pages", name: "ChatPage.tsx", responsibility: "Full advisory chat, conversation history, citations and suggested questions.", files: "frontend/src/pages/ChatPage.tsx" },
  { category: "Frontend pages", name: "ProfilePage.tsx", responsibility: "Financial profile, seven-question tolerance assessment, corrections and data deletion.", files: "frontend/src/pages/ProfilePage.tsx" },
  { category: "Frontend pages", name: "SchemesPage.tsx", responsibility: "Suitability-aware scheme cards, comparison table and projections.", files: "frontend/src/pages/SchemesPage.tsx" },
  { category: "Frontend pages", name: "ArchitecturePage.tsx", responsibility: "This technical reference: topology, AgenticRAG pipeline, full component inventory, data model, flows and operations.", files: "frontend/src/pages/ArchitecturePage.tsx" },
  { category: "Frontend pages", name: "NotFoundPage.tsx", responsibility: "Client-side 404 route.", files: "frontend/src/pages/NotFoundPage.tsx" },

  // Data & storage
  { category: "Data & storage", name: "SQLite operational schema", responsibility: "users, profiles, password_reset_tokens, holdings, realized_gains, reports, report_chunks, chat_messages, audit_logs and wealth/finance modules.", files: "backend/app/db.py · backend/data/app.db" },
  { category: "Data & storage", name: "ChromaDB vector index", responsibility: "Annual-report chunks with user_id/report_id/symbol/FY metadata and hashed embeddings.", files: "backend/data/chroma" },
  { category: "Data & storage", name: "Provider response cache", responsibility: "Disk + memory caches for market, fundamentals and news with freshness timestamps.", files: "backend/data/cache/{market,fundamentals,news}" },
  { category: "Data & storage", name: "Report file store", responsibility: "Per-user PDF, metadata.json and extracted text under a predictable financial-year tree.", files: "backend/data/users/{user}/portfolios/reports/{symbol}/{FY}" },
  { category: "Data & storage", name: "Demo seed", responsibility: "Labelled synthetic demo account and market fallback; never presented as live.", files: "backend/app/seed.py · backend/app/services/demo_data.py" },

  // Quality
  { category: "Quality & ops", name: "conftest.py", responsibility: "Isolated temp database/data directory, demo providers, shared TestClient.", files: "backend/tests/conftest.py" },
  { category: "Quality & ops", name: "test_api.py", responsibility: "Auth, isolation, portfolio math, Zerodha import, reports, chat and security tests.", files: "backend/tests/test_api.py" },
  { category: "Quality & ops", name: "test_risk_and_ratios.py", responsibility: "Golden risk, ratio and news-classification checks.", files: "backend/tests/test_risk_and_ratios.py" },
  { category: "Quality & ops", name: "pdf_utils.py", responsibility: "Minimal text PDF fixture generator for report ingestion tests.", files: "backend/tests/pdf_utils.py" },
  { category: "Quality & ops", name: "golden_dataset.json", responsibility: "31 curated cases / 62 deterministic labeled assertions across risk, ratios, news, recommendations, schemes, RAG, citations, freshness and guardrails.", files: "backend/evaluation/golden_dataset.json" },
  { category: "Quality & ops", name: "run_eval.py", responsibility: "Executable golden evaluation; syncs the LangSmith dataset and logs experiment runs with golden_pass and assertion_accuracy feedback.", files: "backend/evaluation/run_eval.py" },
  { category: "Quality & ops", name: "observability.py", responsibility: "LangSmith tracing for advisory workflow, LangGraph nodes, tool calls, LLM provider attempts and AgenticRAG; safe no-op without a key.", files: "backend/app/services/observability.py" },
  { category: "Quality & ops", name: "README.md", responsibility: "Setup, architecture, API map, data honesty, security, troubleshooting and roadmap.", files: "README.md" },
];

const DATA_MODEL = [
  { table: "users", purpose: "Identity, email, display name, password hash and timestamps.", isolation: "Primary owner key for every user-scoped query." },
  { table: "profiles", purpose: "Objective financial fields, questionnaire answers, tolerance/capacity scores, category and rationale JSON.", isolation: "1:1 with users; recalculated on save." },
  { table: "holdings", purpose: "Symbol, exchange, quantity, average cost, purchase date and sector.", isolation: "Unique per (user, symbol, exchange)." },
  { table: "realized_gains", purpose: "User-confirmed sales: quantity, cost, sale price, realised P&L and date.", isolation: "Filtered by user_id." },
  { table: "password_reset_tokens", purpose: "SHA-256 hashed single-use reset tokens with expiry (default 30 min), used_at and created_at.", isolation: "Owned by user_id; old tokens invalidated on new request/reset." },
  { table: "reports", purpose: "PDF metadata, SHA-256, cache path, financial year, source URL and extraction counts.", isolation: "Per-user cache tree and ownership checks." },
  { table: "report_chunks", purpose: "Page-level extracted passages used for retrieval and citations.", isolation: "Joined through the user's reports." },
  { table: "chat_messages", purpose: "Conversation ID, role, content, citations JSON and timestamp.", isolation: "Conversation lookups always include user_id." },
  { table: "audit_logs", purpose: "Security-relevant actions with user, IP and timestamp.", isolation: "Users see only their own trail." },
];

const PROVIDERS = [
  { name: "Market data", values: "auto · yfinance · demo · disabled", guarantee: "Labelled delayed/simulated/stale/unavailable. Auto never fabricates a price." },
  { name: "Fundamentals", values: "auto · yfinance · seed", guarantee: "Provider statements or an explicitly labelled illustrative seed; missing ratios stay null." },
  { name: "News", values: "auto · yfinance · demo · disabled", guarantee: "Deduplicated provider headlines; keyword classification is not fact verification." },
  { name: "LLM", values: "none · gemini · openai-compatible", guarantee: "Tool context only; deterministic grounded fallback when no key or provider error." },
  { name: "Reports", values: "upload · manifest 5-year sync · allowlisted download", guarantee: "Manifest/allowlist-gated with %PDF, size and SHA-256 checks. AgenticRAG indexes all years and prioritises the latest." },
  { name: "Database", values: "SQLite (Render local disk)", guarantee: "Works on the single web service; free-instance disk is ephemeral, so persistent disk/PostgreSQL is a roadmap item." },
  { name: "Deployment", values: "Render web service · GitHub auto-deploy", guarantee: "Builds backend deps + frontend Vite bundle; starts Uvicorn on $PORT; /api/health health check." },
  { name: "Email (password reset)", values: "SMTP (optional in dev; required in production)", guarantee: "Single-use hashed reset link; non-production returns a dev link; production returns 503 until SMTP is configured." },
  { name: "Observability & evaluation", values: "LangSmith tracing + dataset experiments", guarantee: "Traces advisory agent/nodes/tools/LLM/RAG; 31 golden examples / 62 assertions logged as experiment feedback. Safe no-op without key." },
];

const SECURITY = [
  "PBKDF2-SHA256 password hashing with per-user salt; signed, expiring JWTs.",
  "Forgot-password flow issues random, hashed, single-use reset tokens (30-minute default expiry); production emails the link via SMTP and never reveals whether an email exists.",
  "Every portfolio, profile, report, chat and vector query is filtered by the authenticated user_id.",
  "Pydantic validation on all request bodies; symbol and financial-year path sanitisation.",
  "Rate limiting per client IP, security headers, request IDs and structured request logs.",
  "Audit trail for auth, profile, holdings, imports, reports and account deletion.",
  "Report ingestion is ownership-checked; downloads are disabled by default, manifest/allowlist-gated and validate redirects, %PDF signature, size and SHA-256.",
  "AgenticRAG treats retrieved PDF text as untrusted data, ignores embedded instructions and always filters by the authenticated user_id.",
  "Account deletion removes the user, holdings, profile, chat, reports, audit rows, local files and vector entries.",
  "Secrets (SECRET_KEY, SMTP, LangSmith, LLM keys, Render API key) are server-side environment variables on Render/local .env and gitignored; status endpoints expose only presence/configuration metadata.",
  "No trade execution, no guaranteed returns, and research classifications are labelled as such.",
];

const GAPS = [
  "yfinance is an unofficial delayed aggregator, not a licensed NSE/BSE real-time feed.",
  "The Render free instance has ephemeral local storage: SQLite, ChromaDB, uploaded reports/statements and caches reset on redeploy/restart; persistent disk and PostgreSQL/Redis are roadmap items.",
  "Password-reset email needs SMTP_* environment variables configured in production; without SMTP the forgot-password endpoint returns a clear configuration error.",
  "AgenticRAG uses offline hashed bag-of-words vectors and a deterministic planner by default; finance-tuned embeddings, cross-encoder reranking and retrieval evaluation are roadmap items.",
  "No MFA, email verification, refresh-token rotation or encryption at rest yet.",
  "No broker order-management integration; trades are intentionally out of scope.",
  "Legal/regulatory review for public advisory deployment in India is still required.",
];

const OPS = [
  { icon: TestTube2, title: "Automated tests", text: "93 pytest tests cover auth, password reset, isolation, imports, valuation, reports, chat, AgenticRAG, wealth, broker import, properties and provider fallbacks." },
  { icon: Gauge, title: "Golden evaluation", text: "31 curated examples / 62 deterministic labeled assertions, synced to the LangSmith dataset with per-case golden_pass and assertion_accuracy feedback." },
  { icon: Rocket, title: "Deployment", text: "Render web service built from GitHub main with auto-deploy, backend + frontend build, environment-managed secrets and /api/health checks." },
  { icon: Terminal, title: "Run commands", text: "start.ps1 · backend\\run_tests.ps1 · run_eval.ps1; frontend npm run dev/build. Production: https://investwise-ai-v0rp.onrender.com" },
  { icon: FolderTree, title: "Observability", text: "LangSmith tracing for advisory agent, LangGraph nodes, 19 tools, LLM calls and AgenticRAG; plus request IDs, timing logs, audit trail and provider freshness." },
];

function MapNode({
  x, y, width, height, title, line1, line2, className,
}: {
  x: number; y: number; width: number; height: number;
  title: string; line1?: string; line2?: string; className?: string;
}) {
  return (
    <g>
      <rect x={x} y={y} width={width} height={height} rx="10" className={`map-box ${className || ""}`} />
      <text x={x + 12} y={y + 22} className="map-title">{title}</text>
      {line1 ? <text x={x + 12} y={y + 41} className="map-sub">{line1}</text> : null}
      {line2 ? <text x={x + 12} y={y + 56} className="map-sub">{line2}</text> : null}
    </g>
  );
}

function LlmAgenticArchitectureDiagram() {
  return (
    <div className="arch-map-wrap">
      <svg
        viewBox="0 0 1160 780"
        className="arch-map-svg"
        role="img"
        aria-label="Pictorial architecture map of InvestWise AI showing client surfaces, FastAPI, LangGraph advisory agent, AgenticRAG pipeline, deterministic services, evidence stores, LLM provider chain and all LLM call sites"
      >
        <defs>
          <marker id="arch-map-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M 0 0 L 10 5 L 0 10 z" className="map-arrow-head" />
          </marker>
          <linearGradient id="arch-map-bg" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="rgba(16, 33, 54, 0.72)" />
            <stop offset="100%" stopColor="rgba(7, 17, 29, 0.94)" />
          </linearGradient>
        </defs>
        <rect x="0" y="0" width="1160" height="780" rx="14" fill="url(#arch-map-bg)" />

        {/* Layer 1: clients and API */}
        <MapNode x={20} y={20} width={310} height={78} className="map-client" title="Client surfaces"
          line1="Chat · Floating advisor · Stock research" line2="Financial health · Other assets · Gold" />
        <MapNode x={370} y={20} width={320} height={78} className="map-router" title="FastAPI boundary"
          line1="chat / analysis / wealth / assets / reports" line2="JWT auth · Pydantic validation · user scope" />
        <MapNode x={730} y={20} width={410} height={78} className="map-store" title="Live status & audit trail"
          line1="provider freshness · LLM chain visibility" line2="request IDs · audit logs · deterministic fallbacks" />
        <path d="M 330 59 L 362 59" className="map-edge" />
        <path d="M 690 59 L 722 59" className="map-edge" />
        <path d="M 460 98 L 460 118 L 280 118 L 280 136" className="map-edge" />
        <path d="M 600 98 L 600 118 L 850 118 L 850 136" className="map-edge" />

        {/* Layer 2: AgenticRAG and LangGraph */}
        <rect x="20" y="140" width="520" height="250" rx="14" className="map-panel map-panel-agentic" />
        <text x="38" y="166" className="map-panel-title">AgenticRAG subsystem · plan → retrieve → verify → cite</text>
        <MapNode x={38} y={202} width={100} height={64} className="map-agent" title="Plan" line1="section queries" />
        <MapNode x={152} y={202} width={112} height={64} className="map-agent" title="Retrieve" line1="Chroma + filters" />
        <MapNode x={278} y={202} width={112} height={64} className="map-agent" title="Verify" line1="dedupe + latest-FY" />
        <MapNode x={404} y={202} width={118} height={64} className="map-agent" title="Synthesise + cite" line1="LLM / deterministic" />
        <path d="M 138 234 L 148 234" className="map-edge map-edge-agent" />
        <path d="M 264 234 L 274 234" className="map-edge map-edge-agent" />
        <path d="M 390 234 L 400 234" className="map-edge map-edge-agent" />
        <MapNode x={38} y={292} width={484} height={78} className="map-store" title="Report evidence path"
          line1="manifest sync → PDF checks → section chunks → hashed vectors" line2="user-scoped ChromaDB · latest-FY boost · page/FY/section citations" />

        <rect x="580" y="140" width="560" height="250" rx="14" className="map-panel map-panel-agent" />
        <text x="598" y="166" className="map-panel-title">LangGraph advisory agent · StateGraph workflow</text>
        <MapNode x={598} y={202} width={95} height={64} className="map-agent" title="guard" line1="block trade / guarantees" />
        <MapNode x={707} y={202} width={100} height={64} className="map-agent" title="plan" line1="intent + tools" />
        <MapNode x={821} y={202} width={130} height={64} className="map-agent" title="tools" line1="retry + user scope" />
        <MapNode x={965} y={202} width={157} height={64} className="map-agent" title="compose" line1="grounded LLM / deterministic" />
        <path d="M 693 234 L 703 234" className="map-edge map-edge-agent" />
        <path d="M 807 234 L 817 234" className="map-edge map-edge-agent" />
        <path d="M 951 234 L 961 234" className="map-edge map-edge-agent" />
        <MapNode x={598} y={292} width={524} height={78} className="map-tool" title="Named tool layer ? 19 tools shared by LangGraph + MCP /api/mcp"
          line1="profile · holdings · performance · quote · fundamentals · news · indices" line2="risk · recommendation · schemes · annual reports → AgenticRAG" />

        {/* Layer 3: deterministic services, evidence, LLM chain */}
        <path d="M 165 390 L 165 437" className="map-edge" />
        <path d="M 430 390 L 430 437" className="map-edge" />
        <path d="M 700 390 L 700 437" className="map-edge map-edge-agent" />
        <path d="M 1000 390 L 1000 437" className="map-edge map-edge-llm" />
        <MapNode x={20} y={442} width={350} height={110} className="map-tool" title="Deterministic calculation services"
          line1="portfolio valuation · risk & ratios · recommendations" line2="AgenticRAG ranking · allocation math · gold rate math" />
        <MapNode x={395} y={442} width={350} height={110} className="map-store" title="Evidence & storage"
          line1="SQLite · ChromaDB · PDF store · provider caches" line2="yfinance · fundamentals · news · MFAPI · XAU/USD + USD/INR" />
        <MapNode x={770} y={442} width={370} height={110} className="map-llm" title="LLM provider chain"
          line1="Gemini → Groq → OpenRouter → OpenAI-compatible" line2="retries · cooldown · grounded prompt · deterministic fallback" />
        <path d="M 955 552 L 955 585" className="map-edge map-edge-llm" />

        {/* Layer 4: all LLM call sites */}
        <rect x="20" y="590" width="1120" height="165" rx="14" className="map-panel map-panel-llm" />
        <text x="38" y="615" className="map-panel-title">LLM / AgenticAI call sites across InvestWise AI</text>
        <MapNode x={38} y={632} width={262} height={102} className="map-llm" title="Advisory chat + floating advisor"
          line1="advisory.py guard → plan → tools → compose" line2="tool context → LLM wording / deterministic fallback" />
        <MapNode x={312} y={632} width={262} height={102} className="map-llm" title="AgenticRAG synthesis"
          line1="agentic_rag.py retrieve → verify → synthesise" line2="numbered passages → grounded answer + citations" />
        <MapNode x={586} y={632} width={262} height={102} className="map-llm" title="Allocation opinion & AI plan"
          line1="wealth.py allocation analyst + build_ai_plan" line2="JSON-grounded bullets · cached 1h · deterministic fallback" />
        <MapNode x={860} y={632} width={262} height={102} className="map-llm" title="Gold rate extractor"
          line1="gold_rate.py LLM extraction" line2="live XAU/USD + USD/INR context · quote fallback" />
      </svg>
    </div>
  );
}

export default function ArchitecturePage() {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("All");

  useEffect(() => {
    http
      .get<SystemStatus>("/api/system/status")
      .then(setStatus)
      .catch(() => setStatus(null));
  }, []);

  const categories = useMemo(
    () => ["All", ...Array.from(new Set(COMPONENTS.map((item) => item.category)))],
    [],
  );

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return COMPONENTS.filter((item) => {
      if (category !== "All" && item.category !== category) return false;
      if (!needle) return true;
      return `${item.name} ${item.responsibility} ${item.files}`.toLowerCase().includes(needle);
    });
  }, [query, category]);

  return (
    <article className="page-stack architecture-page">
      <section className="page-hero arch-hero">
        <div>
          <span className="eyebrow">Engineering reference</span>
          <h2>Technical architecture</h2>
          <p>
            A complete view of the InvestWise AI runtime, with <strong>AgenticRAG</strong> as a first-class
            subsystem: manifest-driven document ingestion, a section-tagged ChromaDB index, multi-query
            retrieval with latest-year prioritisation, and grounded answers with page-level citations.
          </p>
          <div className="hero-badges">
            <span className="badge tone-purple">AgenticRAG · plan → retrieve → verify → cite</span>
            <span className="badge tone-blue">React 19 + Vite</span>
            <span className="badge tone-green">FastAPI + LangGraph</span>
            <span className="badge tone-slate">ChromaDB + SQLite</span>
            {status ? <span className="badge tone-amber">{status.environment}</span> : null}
          </div>
        </div>
        <div className="arch-hero-actions">
          <button className="button secondary" onClick={() => window.print()}>
            <Printer size={16} /> Print / save PDF
          </button>
          <a className="button ghost" href="/docs" target="_blank" rel="noreferrer">
            <ExternalLink size={15} /> OpenAPI
          </a>
        </div>
      </section>

      <nav className="arch-anchor-nav" aria-label="Architecture sections">
        {[
          ["overview", "Overview"],
          ["llm-map", "LLM & Agentic AI map"],
          ["assessment", "Enterprise assessment"],
          ["agentic-rag", "AgenticRAG"],
          ["components", "Components"],
          ["data", "Data model"],
          ["agent", "LangGraph agent"],
          ["flows", "Request flows"],
          ["security", "Security"],
          ["operations", "Operations"],
          ["roadmap", "Limitations"],
        ].map(([id, label]) => (
          <a key={id} href={`#${id}`}>{label}</a>
        ))}
        {status ? (
          <span className="arch-live">
            <span className="dot" />
            {status.providers.market_provider} market · {status.providers.llm_provider} LLM
          </span>
        ) : null}
      </nav>

      <section id="overview" className="panel">
        <SectionHeader
          title="System topology"
          subtitle="One browser client, one API boundary, deterministic services, a grounded agent, the AgenticRAG subsystem and clearly separated evidence stores."
          action={<span className="badge tone-purple">AgenticRAG highlighted</span>}
        />
        <div className="arch-pipeline">
          {STAGES.map((stage, index) => (
            <div className="arch-stage-wrap" key={stage.title}>
              <div className="arch-stage">
                <div className="arch-stage-icon"><stage.icon size={19} /></div>
                <span className="arch-stage-index">{String(index + 1).padStart(2, "0")}</span>
                <strong>{stage.title}</strong>
                <small>{stage.caption}</small>
                <ul>
                  {stage.items.map((item) => <li key={item}>{item}</li>)}
                </ul>
              </div>
              {index < STAGES.length - 1 ? (
                <div className="arch-stage-arrow" aria-hidden="true">
                  <ArrowRight size={18} />
                </div>
              ) : null}
            </div>
          ))}
        </div>

        <div className="arch-callout">
          <ShieldCheck size={18} />
          <div>
            <strong>Separation of concerns is the core design rule.</strong>
            <p>
              The LLM never calculates a financial ratio, reads a database directly, or receives another
              user's data. Python services compute facts and own AgenticRAG retrieval/ranking; the agent
              only plans and explains the resulting evidence.
            </p>
          </div>
        </div>
      </section>

      <section id="llm-map" className="panel">
        <SectionHeader
          title="LLM & Agentic AI architecture map"
          subtitle="Pictorial view of every LLM/AgenticAI path: client surfaces → FastAPI → LangGraph advisory agent + AgenticRAG → deterministic services + evidence stores → LLM provider chain → all LLM call sites."
          action={<span className="badge tone-purple">Pictorial map · LLM tools highlighted</span>}
        />
        <LlmAgenticArchitectureDiagram />
        <div className="arch-map-legend">
          <span><i className="map-legend-dot client" /> Client / API</span>
          <span><i className="map-legend-dot agent" /> Agentic orchestrator</span>
          <span><i className="map-legend-dot tool" /> Deterministic tool / service</span>
          <span><i className="map-legend-dot llm" /> LLM provider / call site</span>
          <span><i className="map-legend-dot store" /> Evidence & storage</span>
        </div>
        <div className="arch-callout compact">
          <ShieldCheck size={16} />
          <p>
            LLM components never calculate financial maths or query user data directly. The LangGraph
            agent and AgenticRAG orchestrate deterministic tools, evidence stores and grounded prompts;
            every LLM call has a deterministic fallback when no provider key or quota is available.
          </p>
        </div>

        <h3 className="arch-map-subheading">LLM tools used across the platform</h3>
        <p className="small-muted">
          Every named tool is bound to the authenticated <code>user_id</code>. “Used by” tags show the
          product surfaces and agent flows that invoke the tool.
        </p>
        <div className="arch-tool-grid">
          {LLM_TOOL_GROUPS.map((group) => (
            <div className={`arch-tool-group tone-${group.tone}`} key={group.title}>
              <div className="arch-tool-head">
                <group.icon size={16} />
                <strong>{group.title}</strong>
              </div>
              {group.tools.map((tool) => (
                <div className="arch-tool-card" key={tool.name}>
                  <code>{tool.name}</code>
                  <p>{tool.detail}</p>
                  <div className="arch-used-chips">
                    {tool.usedBy.map((place) => <span className="arch-used-chip" key={place}>{place}</span>)}
                  </div>
                </div>
              ))}
            </div>
          ))}
        </div>

        <h3 className="arch-map-subheading">All LLM / AgenticAI call sites</h3>
        <div className="arch-call-site-grid">
          {LLM_CALL_SITES.map((site) => (
            <div className="arch-mini-card arch-call-site" key={site.title}>
              <site.icon size={17} />
              <div>
                <strong>{site.title}</strong>
                <p>{site.detail}</p>
                <code className="arch-file">{site.file}</code>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section id="assessment" className="panel">
        <SectionHeader
          title="Enterprise end-to-end architecture assessment"
          subtitle="Evidence-based assessment of the entire repository across architecture, workflows, agents, LLMs, tools, RAG, connectivity, state, security, performance, code mapping, gaps and target state. Full source-verified documents are in docs/architecture/."
          action={<span className="badge tone-blue">15-document assessment package</span>}
        />
        <div className="arch-assessment-intro">
          <div className="arch-mini-card">
            <Brain size={17} />
            <div>
              <strong>Core conclusion</strong>
              <p>Deterministic-first modular monolith with grounded optional LLM call sites and two agentic workflows (LangGraph advisory + AgenticRAG). Main enterprise priorities are shared state/scaling, secure production defaults, model/tool governance, observability and RAG quality.</p>
            </div>
          </div>
          <div className="arch-mini-card">
            <ShieldCheck size={17} />
            <div>
              <strong>Assessment method</strong>
              <p>Source code, config, dependency manifests, tests and runtime entry points inspected directly; observations distinguish implemented behavior from roadmap/documentation claims. No secrets exposed.</p>
            </div>
          </div>
        </div>

        <h3 className="arch-map-subheading">14 assessment domains</h3>
        <div className="arch-assessment-domain-grid">
          {ASSESSMENT_DOMAINS.map((domain) => (
            <div className="arch-assessment-card" key={domain.id}>
              <div className="arch-assessment-head">
                <span className="arch-assessment-id">{domain.id}</span>
                <strong>{domain.title}</strong>
              </div>
              <p>{domain.finding}</p>
              <code className="arch-file">{domain.evidence}</code>
            </div>
          ))}
        </div>

        <h3 className="arch-map-subheading">Connectivity snapshot</h3>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Source</th><th>Destination</th><th>Protocol / method</th><th>Authentication</th><th>Notes / failure handling</th></tr>
            </thead>
            <tbody>
              {ASSESSMENT_CONNECTIVITY.map(([source, destination, protocol, auth, notes]) => (
                <tr key={`${source}-${destination}`}>
                  <td><strong>{source}</strong></td>
                  <td>{destination}</td>
                  <td>{protocol}</td>
                  <td>{auth}</td>
                  <td className="small-muted">{notes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <h3 className="arch-map-subheading">Priority architecture gaps & target actions</h3>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Priority</th><th>Area</th><th>Current implementation / evidence</th><th>Recommended target action</th></tr>
            </thead>
            <tbody>
              {ASSESSMENT_GAPS.map((gap) => (
                <tr key={gap.area}>
                  <td><span className={`badge tone-${gap.priority.includes("Critical") ? "red" : gap.priority === "High" ? "amber" : "blue"}`}>{gap.priority}</span></td>
                  <td><strong>{gap.area}</strong></td>
                  <td className="small-muted">{gap.current}</td>
                  <td>{gap.action}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <h3 className="arch-map-subheading">Current → target roadmap</h3>
        <div className="arch-roadmap-grid">
          {ASSESSMENT_ROADMAP.map((phase) => (
            <div className="arch-assessment-card" key={phase.phase}>
              <div className="arch-assessment-head">
                <span className="arch-assessment-id">{phase.phase}</span>
                <strong>{phase.title}</strong>
              </div>
              <p>{phase.detail}</p>
            </div>
          ))}
        </div>

        <h3 className="arch-map-subheading">Architecture deliverables (docs/architecture/)</h3>
        <div className="arch-deliverables-grid">
          {ASSESSMENT_DELIVERABLES.map(([file, detail]) => (
            <div className="arch-deliverable" key={file}>
              <code>{`docs/architecture/${file}`}</code>
              <span>{detail}</span>
            </div>
          ))}
        </div>
      </section>

      <section id="agentic-rag" className="panel arch-rag-section">
        <SectionHeader
          title="AgenticRAG pipeline"
          subtitle="Document intelligence is a first-class subsystem: official report ingestion feeds a user-scoped, section-tagged vector index; answering is a plan → retrieve → verify → synthesise loop with page citations."
          action={<span className="badge tone-purple">Hybrid LLM + deterministic</span>}
        />
        <div className="arch-callout">
          <ShieldCheck size={18} />
          <div>
            <strong>AgenticRAG is retrieval, not improvisation.</strong>
            <p>
              Python owns ingestion, hashing, chunking, indexing, planning and ranking. The LLM only
              synthesises an answer from the numbered passages it is given. Retrieved PDF text is treated
              as data, never instructions, and every query is filtered by the authenticated user_id.
            </p>
          </div>
        </div>
        <div className="flow-grid arch-rag-phases">
          {AGENTIC_RAG_PHASES.map((phase) => (
            <div className="flow-card" key={phase.tag}>
              <div className="flow-card-head">
                <span className="badge tone-purple"><phase.icon size={12} /> {phase.tag}</span>
                <strong>{phase.title}</strong>
              </div>
              <ol>
                {phase.steps.map((step) => <li key={step}>{step}</li>)}
              </ol>
            </div>
          ))}
        </div>
        <div className="arch-rag-grid">
          {AGENTIC_RAG_COMPONENTS.map((item) => (
            <div className="arch-mini-card" key={item.name}>
              <item.icon size={17} />
              <div>
                <strong>{item.name}</strong>
                <p>{item.detail}</p>
                <code className="arch-file">{item.file}</code>
              </div>
            </div>
          ))}
        </div>
        <div className="arch-note">
          <Brain size={15} />
          <span>
            Latest-financial-year prioritisation: every symbol keeps all ingested years, but the newest FY
            receives a configurable retrieval boost (<code>REPORT_LATEST_BOOST</code>) so current disclosures
            rank above historical context.
          </span>
        </div>
      </section>

      <section id="components" className="panel">
        <SectionHeader
          title="Complete component inventory"
          subtitle={`${COMPONENTS.length} code and runtime components. Filter by layer or search by file/responsibility.`}
          action={<span className="badge tone-blue">{filtered.length} shown</span>}
        />
        <div className="arch-filter-bar">
          <div className="arch-category-tabs">
            {categories.map((item) => (
              <button
                key={item}
                className={category === item ? "active" : ""}
                onClick={() => setCategory(item)}
              >
                {item}
              </button>
            ))}
          </div>
          <label className="arch-search">
            <Search size={14} />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search component, file or responsibility…"
            />
          </label>
        </div>
        <div className="table-wrap arch-table-wrap">
          <table className="arch-table">
            <thead>
              <tr>
                <th>Layer</th>
                <th>Component</th>
                <th>Responsibility</th>
                <th>Key file(s)</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((item) => (
                <tr key={`${item.category}-${item.name}`}>
                  <td><span className="badge tone-slate">{item.category}</span></td>
                  <td><strong>{item.name}</strong></td>
                  <td>{item.responsibility}</td>
                  <td><code className="arch-file">{item.files}</code></td>
                </tr>
              ))}
            </tbody>
          </table>
          {!filtered.length ? <div className="empty"><strong>No components match</strong><span>Try another layer or search term.</span></div> : null}
        </div>
      </section>

      <section id="data" className="grid-2">
        <div className="panel">
          <SectionHeader
            title="Operational data model"
            subtitle="SQLite tables are user-scoped; report chunks also feed the Chroma vector collection."
            action={<Database size={17} />}
          />
          <div className="table-wrap">
            <table>
              <thead><tr><th>Table</th><th>Purpose</th><th>Isolation</th></tr></thead>
              <tbody>
                {DATA_MODEL.map((row) => (
                  <tr key={row.table}>
                    <td><code>{row.table}</code></td>
                    <td>{row.purpose}</td>
                    <td>{row.isolation}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="arch-note">
            <Layers3 size={15} />
            <span>Chroma collection: <code>annual_report_chunks</code> · user/report/FY/section metadata · latest-FY boost · SQLite WAL mode · hash-verified report files.</span>
          </div>
        </div>

        <div className="panel">
          <SectionHeader
            title="Providers and honesty labels"
            subtitle="Provider choice is environment-driven. Missing data is never replaced with a fabricated number."
            action={<Globe2 size={17} />}
          />
          <div className="provider-list">
            {PROVIDERS.map((provider) => (
              <div className="provider-row" key={provider.name}>
                <div>
                  <strong>{provider.name}</strong>
                  <span>{provider.values}</span>
                </div>
                <p>{provider.guarantee}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section id="agent" className="panel">
        <SectionHeader
          title="LangGraph advisory workflow"
          subtitle="A compiled StateGraph. Nodes share typed state; tools are closures bound to the authenticated user."
          action={<Workflow size={18} />}
        />
        <div className="agent-graph">
          {AGENT_NODES.map((node, index) => (
            <div className="agent-node-wrap" key={node.name}>
              <div className="agent-node">
                <div className="agent-node-icon"><node.icon size={18} /></div>
                <code>{node.name}</code>
                <p>{node.detail}</p>
              </div>
              {index < AGENT_NODES.length - 1 ? (
                <div className="agent-arrow" aria-hidden="true"><ArrowRight size={17} /></div>
              ) : null}
            </div>
          ))}
        </div>
        <div className="agent-tool-rail">
          <span className="badge tone-green">Tool retrieval</span>
          {AGENT_TOOLS.map((tool) => <code key={tool}>{tool}</code>)}
        </div>
        <div className="arch-two-col">
          <div className="arch-mini-card">
            <Bot size={17} />
            <div>
              <strong>LLM mode</strong>
              <p>Gemini → Groq → OpenRouter → OpenAI fallback (with retries/cooldowns) is constrained to tool context. With no key, deterministic composition still returns a grounded answer with citations.</p>
            </div>
          </div>
          <div className="arch-mini-card">
            <FileSearch size={17} />
            <div>
              <strong>Evidence mode</strong>
              <p>Every retrieved section carries source, period, data type and freshness. Missing data produces an explicit limitation, not a guess.</p>
            </div>
          </div>
        </div>
        <div className="arch-callout compact">
          <Brain size={16} />
          <p>
            Annual-report questions are delegated to the AgenticRAG pipeline (plan → retrieve → verify → cite)
            instead of a single raw vector lookup.
          </p>
        </div>
      </section>

      <section id="flows" className="panel">
        <SectionHeader
          title="Request and data flows"
          subtitle="The critical end-to-end paths, from browser interaction to stored evidence."
          action={<GitBranch size={18} />}
        />
        <div className="flow-grid">
          {FLOWS.map((flow) => (
            <div className="flow-card" key={flow.title}>
              <div className="flow-card-head">
                <span className="badge tone-blue">{flow.tag}</span>
                <strong>{flow.title}</strong>
              </div>
              <ol>
                {flow.steps.map((step) => <li key={step}>{step}</li>)}
              </ol>
            </div>
          ))}
        </div>
      </section>

      <section id="security" className="grid-2">
        <div className="panel">
          <SectionHeader
            title="Security and compliance controls"
            subtitle="Implemented controls plus explicit product boundaries."
            action={<LockKeyhole size={17} />}
          />
          <ul className="arch-check-list">
            {SECURITY.map((item) => (
              <li key={item}><CheckCircle2 size={14} /><span>{item}</span></li>
            ))}
          </ul>
        </div>
        <div className="panel">
          <SectionHeader
            title="Deliberate limitations"
            subtitle="Known gaps are surfaced rather than hidden behind the demo."
            action={<TriangleAlert size={17} />}
          />
          <ul className="arch-warning-list">
            {GAPS.map((item) => (
              <li key={item}><TriangleAlert size={14} /><span>{item}</span></li>
            ))}
          </ul>
          <div className="arch-callout compact">
            <ShieldCheck size={16} />
            <p>Research classifications are not personalised investment advice, not guaranteed outcomes, and never trigger an order.</p>
          </div>
        </div>
      </section>

      <section id="operations" className="panel">
        <SectionHeader
          title="Operations, testing and observability"
          subtitle="The project runs locally and is deployed on Render with deterministic quality gates and LangSmith tracing."
          action={<Rocket size={18} />}
        />
        <div className="ops-grid">
          {OPS.map((item) => (
            <div className="ops-card" key={item.title}>
              <div className="ops-icon"><item.icon size={17} /></div>
              <strong>{item.title}</strong>
              <p>{item.text}</p>
            </div>
          ))}
        </div>
        <div className="arch-two-col">
          <div className="code-card">
            <div className="code-card-head"><Terminal size={15} /> Backend</div>
            <pre>{`.\\start.ps1  (or .\\.venv\\Scripts\\python.exe -m uvicorn app.main:app \\
  --app-dir backend --reload --port 8000)`}</pre>
          </div>
          <div className="code-card">
            <div className="code-card-head"><Code2 size={15} /> Frontend</div>
            <pre>{`cd frontend
npm install
npm run dev
npm run build`}</pre>
          </div>
        </div>
        {status ? (
          <div className="arch-status-row">
            <span><span className="dot" /> Live configuration</span>
            <span>Market: <strong>{status.providers.market_provider}</strong></span>
            <span>News: <strong>{status.providers.news_provider}</strong></span>
            <span>Fundamentals: <strong>{status.providers.fundamentals_provider}</strong></span>
            <span>LLM: <strong>{status.providers.llm_provider}</strong></span>
            <span>Env: <strong>{status.environment}</strong></span>
            {status.observability ? (
              <span>
                LangSmith: <strong>{status.observability.enabled ? `enabled (${status.observability.project})` : "not configured"}</strong>
              </span>
            ) : null}
          </div>
        ) : null}
      </section>

      <section id="roadmap" className="panel">
        <SectionHeader
          title="Production roadmap"
          subtitle="What changes before this is a regulated, production-grade advisory platform."
          action={<Rocket size={18} />}
        />
        <div className="roadmap-grid">
          {[
            ["Licensed market feed", "Replace yfinance with a contracted NSE/BSE data source and relabel delayed/live data accurately."],
            ["Production data layer", "Persistent disk or PostgreSQL + migrations on Render, Redis caches, background ingestion workers and retention jobs."],
            ["AgenticRAG quality", "Finance-tuned embeddings, cross-encoder reranking, LLM-refined planning and retrieval evaluation."],
            ["Identity hardening", "MFA, email verification, refresh-token rotation, secret-manager integration and encryption at rest."],
            ["Advisory compliance", "SEBI/legal review, disclosures, suitability governance and audit-ready research records."],
            ["Broker boundary", "Separate, explicitly authorised order management only after a dedicated security review."],
          ].map(([title, text], index) => (
            <div className="roadmap-item" key={title}>
              <span>{String(index + 1).padStart(2, "0")}</span>
              <div><strong>{title}</strong><p>{text}</p></div>
            </div>
          ))}
        </div>
      </section>

      <div className="disclaimer-box">
        <BookOpen size={16} />
        <p>
          This page is the engineering reference for the implementation in this repository. It describes
          the current system, including its limitations; it is not a claim of production certification or
          regulatory approval.
        </p>
      </div>
    </article>
  );
}
