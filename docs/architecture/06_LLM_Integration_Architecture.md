# 06 — LLM Integration Architecture

## 1. LLM provider layer

All LLM calls route through `backend/app/agents/llm.py`. The central function is `generate(system, user) -> LLMResult | None`. It reads provider settings from `backend/app/config.py`.

| Attribute | Implemented details |
|---|---|
| Providers | Gemini (`generativelanguage.googleapis.com`), Groq (`api.groq.com/openai/v1`), OpenRouter (`openrouter.ai/api/v1`), OpenAI-compatible (`OPENAI_BASE_URL`) |
| Configured chain | `LLM_PRIMARY_PROVIDER` then `LLM_FALLBACK_ORDER` when `LLM_ENABLE_FALLBACK=true`; defaults: primary `gemini`, fallback `gemini,groq,openrouter`; keys are required for actual calls |
| Model selection | `provider_model()` maps `GEMINI_MODEL`/`LLM_MODEL` (default `gemini-2.5-flash`), `GROQ_MODEL`, `OPENROUTER_MODEL`, `OPENAI_MODEL` |
| Invocation | Synchronous `httpx.post(..., timeout=45)` for all providers |
| Gemini request | `systemInstruction` + user content, `temperature=settings.temperature` (default 0.2), `maxOutputTokens=1600` |
| OpenAI-compatible request | `messages` system+user, `temperature=settings.temperature`, `max_tokens=1600` |
| Streaming | Not implemented; responses are buffered JSON/text |
| Rate limits/cooldown | `_COOLDOWN` per provider; quota/429 sets cooldown using Retry-After or `LLM_QUOTA_COOLDOWN_SECONDS`; capped by `LLM_MAX_QUOTA_COOLDOWN_SECONDS` |
| Retries | `_call_provider` loops `max(1, llm_max_retries + 1)` attempts (default 2 retries -> 3 attempts); exponential backoff `LLM_RETRY_BASE_SECONDS` to `LLM_RETRY_MAX_SECONDS`; Gemini/OpenAI-compatible transient network/server errors retryable |
| Fallback behavior | `generate` tries chain providers; auth/bad-request stop according to config; returns `LLMResult(None, error, attempts)` if all fail; `None` only when LLM disabled/none |
| Token limits/context | No token counting or truncation except call-site prompt/context truncation (e.g., advisory 14,000 chars, AgenticRAG passages, wealth context ~9,000 chars); no cost accounting |
| JSON/structured output | Enforced only by prompt instructions + local JSON extraction/validation in `gold_rate._parse_llm_json`, `wealth._parse_llm_json_object`, etc.; no provider-native schema/JSON mode |
| Available providers visibility | `available_providers()` reports configured/keys/cooldown/models through `/api/system/status` |

## 2. LLM integration architecture diagram

```mermaid
flowchart TB
  subgraph CallSites["LLM Call Sites"]
    Advisory["advisory.py compose"]
    Rag["agentic_rag.py _synthesise"]
    Alloc["wealth.py _refine_allocation_with_llm"]
    AIPlan["wealth.py build_ai_plan"]
    Gold["gold_rate.py _resolve_base_rate"]
  end

  subgraph Shared["Shared LLM Adapter — agents/llm.py"]
    Gen["generate(system, user)"]
    Chain["Provider chain + key check + cooldown"]
    Retry["Retry/backoff + error classification"]
  end

  subgraph Providers["External Providers"]
    Gemini["Gemini API"]
    Groq["Groq API"]
    OpenRouter["OpenRouter API"]
    OpenAI["OpenAI-compatible API"]
  end

  Advisory --> Gen
  Rag --> Gen
  Alloc --> Gen
  AIPlan --> Gen
  Gold --> Gen
  Gen --> Chain --> Retry
  Retry --> Gemini
  Retry --> Groq
  Retry --> OpenRouter
  Retry --> OpenAI
```

## 3. Call-site details

| Call site | Source location | Prompt construction | LLM role | Fallback |
|---|---|---|---|---|
| Advisory chat compose | `agents/advisory.py::build_graph → compose` | `llm.SYSTEM_PROMPT` + question + recent conversation + JSON tool context truncated to 14,000 chars | Explain/cite/compare grounded tool context | `deterministic_answer(state)` + citations/disclaimer and LLM failure note |
| AgenticRAG synthesis | `services/agentic_rag.py::_synthesise` / `ask` | `REPORT_SYSTEM_PROMPT` with numbered passages/question/symbol | Answer from passages with bracketed citations | `_deterministic_answer(...)` extractive answer |
| Allocation analysis | `services/wealth.py::_build_allocation_analysis → _refine_allocation_with_llm` | Dedicated agentic financial allocation system prompt + JSON allocation context (targets, guidelines, computed bullets) | Refine opinion/bullet commentary, preserve computed numbers/status | Deterministic computed opinion/bullets; marked `used_llm=false` with `llm_error` |
| AI plan commentary | `services/wealth.py::build_ai_plan` | `AI_SYSTEM_PROMPT` + health JSON context truncated to 13,000 chars | Plain-language financial planning commentary | `deterministic_ai_summary` |
| Gold rate extraction | `services/gold_rate.py::_resolve_base_rate` | `GOLD_SYSTEM_PROMPT` + live/fallback quote JSON context | Extract/format 24K rate and note; no hallucinated numbers preferred by prompt, validated range 1000–100000 | Live XAU/USD+USD/INR quote, then configured `GOLD_RATE_24K_DEFAULT_INR` |

## 4. Model-use segmentation

| Purpose | LLM/embedding usage |
|---|---|
| Reasoning / final response | Configured chat/reasoning provider via `generate()` at advisory and AgenticRAG/w wealth/gold call sites; temperature default 0.2 |
| Agent execution | Advisory LangGraph orchestration itself is deterministic Python; LLM only composes final wording. No LLM tool-selection model is used. |
| Summarization | Optional LLM for AI plan/allocation commentary; deterministic summaries exist |
| Classification | Risk/news/fundamentals classification is deterministic Python; LLMs are not used for classification |
| Embedding generation | Deterministic local hashed bag-of-words/bigram vectors (`vector_store.embed`, 384 dims); no external embedding API/model |
| Retrieval | Deterministic vector search plus SQLite keyword scoring; no LLM-based reranker |
| Gold extraction | Optional LLM extraction with live quote context and deterministic quote fallback |

## 5. Context window and prompt safety notes

- Call sites truncate context by character count rather than tokens; production should use token-aware budgets and prompt versioning.
- Prompts instruct the LLM to use only supplied context and treat retrieved document text as untrusted data. This is prompt-level defense, not a formal content firewall.
- Structured output is parsed defensively (JSON extraction, range validation, bullet count checks) and falls back deterministically on malformed output.
- No provider-native JSON schema or streaming/budget controls are configured.
