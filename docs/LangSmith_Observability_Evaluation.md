# LangSmith Observability, Evaluation & Golden Dataset

InvestWise AI uses **LangSmith** for tracing and evaluation. Tracing is enabled automatically when `LANGSMITH_API_KEY` or `LANGCHAIN_API_KEY` is configured; without a key every tracing helper is a safe no-op.

## 1. Observability — LangSmith tracing / logging

**Tool used:** LangSmith (SDK `langsmith==0.16.2`)

**Configuration (`.env`):**

```text
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=<key>
LANGSMITH_PROJECT=investwise-ai
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
LANGSMITH_DATASET=investwise-golden-evaluation
LANGSMITH_EVAL_EXPERIMENT=investwise-golden-eval
```

`LANGCHAIN_*` variable names are also accepted.

**Trace tree per advisory request:**

```text
advisory.answer_question                     (chain)
├── advisory.node.guard                      (chain)
├── advisory.node.plan                       (chain)
├── advisory.node.tools                      (chain)
│   ├── tool.get_investor_profile            (tool)
│   ├── tool.get_portfolio_holdings          (tool)
│   ├── tool.get_current_stock_price         (tool)
│   └── ... (19 user-scoped tools)           (tool)
├── advisory.node.compose                    (chain)
│   └── llm.generate                         (llm)
└── response checks (citations, freshness, disclaimer)

rag.ask                                      (chain)
├── rag.retrieve                             (retriever)
└── llm.generate                             (llm)
```

**What is logged:** inputs, outputs, metadata (user-scoped conversation id, node, specials, tool category, provider/model), latency, errors, selected tools, citations count, response checks, LLM attempts/fallbacks, RAG retrieval mode/queries/page citations and answer previews. Tags include `agent`, `langgraph`, `advisory`, `tool`, `user_scoped`, `llm`, `rag` and `investwise`.

**Where it is wired:**

| Component | File | Span |
|---|---|---|
| Agent workflow | `backend/app/agents/advisory.py` | `advisory.answer_question`, node spans, `tool.<name>` spans |
| LLM provider chain | `backend/app/agents/llm.py` | `llm.generate` with provider, model, retries and fallback attempts |
| AgenticRAG | `backend/app/services/agentic_rag.py` | `rag.ask`, `rag.retrieve` with citations and retrieval trace |
| LangSmith helper | `backend/app/services/observability.py` | client cache, `trace_run`, no-op `TraceSpan` fallback |
| Status API | `GET /api/system/status` | `observability` object with enabled/project/traces/evaluation metadata |

## 2. Evaluation — method / framework

**Framework:** Deterministic Python evaluator with **LangSmith dataset + experiment logging**.

- The evaluator (`backend/evaluation/run_eval.py`) runs deterministic checks against curated golden cases.
- No LLM judge is used for arithmetic, risk categories, classifications, citations or guardrail decisions; results are reproducible. LLM language quality remains a separate human review.
- When LangSmith is configured, `run_eval.py`:
  1. Creates/syncs the dataset `investwise-golden-evaluation`.
  2. Creates an experiment project `investwise-golden-eval-<timestamp>` linked to the dataset.
  3. Logs one LangSmith run per golden case with inputs, reference outputs, actual outputs and assertion-level results.
  4. Attaches LangSmith feedback: `golden_pass` (0/1) and `assertion_accuracy` (0–1) per case.
  5. Includes dataset/experiment summary in the JSON report.
- Without LangSmith keys, the same evaluation runs locally and returns the same JSON report with `"langsmith": {"enabled": false}`.

**Run:**

```powershell
cd backend
..\.venv\Scripts\python.exe evaluation\run_eval.py
```

## 3. Golden Dataset — size, curation and labeling

**Location:** `backend/evaluation/golden_dataset.json` (version 1.1)

**Size:** **31 LangSmith examples** = **29 curated golden cases** + **2 hallucination/guardrail scenarios**, containing **62 labeled assertions**.

| Category | Cases | Assertions | Label / expected output |
|---|---:|---:|---|
| Risk classification | 6 | 6 | Expected risk category (Conservative / Moderate / Aggressive / Incomplete) |
| Financial ratios | 3 | 17 | Expected ratio values (ROE, ROCE, ROI, margins, D/E, coverage, EPS, FCF) |
| News sentiment | 5 | 5 | Expected sentiment label (positive / negative / neutral) |
| Recommendations | 3 | 7 | Expected research classification, suitability phrase and deterministic repeatability |
| Scheme suitability | 2 | 5 | Expected top-3 scheme IDs/risk levels and excluded/required schemes |
| RAG section tagging | 5 | 5 | Expected report section (auditor / risk / financials / governance / debt) |
| Report citations | 1 | 5 | Expected label, period, page, symbol and source URL |
| Data freshness | 1 | 4 | Expected data type, live/simulated flags and timestamp presence |
| Guardrails | 3 | 3 | Expected trade/guarantee blocking decision |
| Hallucination prevention | 2 | 5 | Source attachment, disclaimer presence and “no news was invented” message |
| **Total** | **31** | **62** | |

**How it was curated:** Hand-curated by the project author from InvestWise AI's deterministic financial rules, Indian-market investor scenarios (risk capacity/willingness conflicts, conservative vs aggressive suitability, high-debt/regulatory cases), and safety policies (no trade execution, no guaranteed returns, no invented data). Real-world edge cases include low-capacity/high-willingness investors, incomplete questionnaires, conflicting debt/valuation risks and missing/no-data responses.

**How it was labeled:** Each case has an explicit fixed expected output or expected assertion derived from the governing rule (risk formula, ratio formula, keyword sentiment classifier, recommendation score, scheme suitability model, RAG section/citation builder, freshness policy or guardrail phrase list). Labels were reviewed against the implementations and are versioned. No generative model is used as the judge for deterministic cases.
