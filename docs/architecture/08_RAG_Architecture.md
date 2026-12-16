# 08 — RAG and Knowledge Management Architecture

## 1. Overview

AgenticRAG is implemented in `backend/app/services/agentic_rag.py`, `vector_store.py`, and `reports.py`. It is a hybrid document-intelligence pipeline: deterministic ingestion/planning/ranking plus optional LLM synthesis. Retrieved passages are treated as untrusted data and queries are always user-scoped.

## 2. Complete RAG workflow diagram

```mermaid
flowchart TB
  subgraph Ingest["Ingestion & knowledge management"]
    Manifest["Official report manifest / request entries"] --> Sync["sync_symbol_reports"]
    Upload["POST /api/reports/{symbol}/upload"] --> Save["save_report"]
    Fetch["POST /api/reports/{symbol}/fetch"] --> Download["download_report"]
    Sync --> Download
    Download --> Checks["Allowlist / redirect / size / %PDF / SHA-256 / retries"]
    Upload --> Save
    Checks --> Save
    Save --> Store["SQLite reports + local PDF cache"]
    Save --> Extract["_extract_pdf (pypdf)"]
    Extract --> Chunks["_chunks: page-wise 1200 chars, overlap 180, section tag"]
    Chunks --> ChunkRows[("report_chunks")]
    Chunks --> Embed["vector_store.embed: deterministic hashed 384-dim vectors"]
    Embed --> Chroma[("ChromaDB annual_report_chunks")]
  end

  subgraph Query["Query workflow"]
    Q["User question + optional symbol"] --> Plan["_plan_queries: rule-based expansion + section hints"]
    Plan --> Vector["vector_store.search (user_id/symbol filter, cosine, latest-FY boost)"]
    Vector -->|no hits / unavailable| Keyword["_keyword_passages (SQLite scoring)"]
    Vector --> Merge["_merge_passages: dedupe + score"]
    Keyword --> Merge
    Merge --> Context["Top passages + citations + trace"]
    Context --> Synth["_synthesise: REPORT_SYSTEM_PROMPT + numbered passages"]
    Synth -->|LLM unavailable/error| Deterministic["_deterministic_answer extractive fallback"]
    Synth --> Answer["Grounded answer + citations"]
    Deterministic --> Answer
  end
```

## 3. Ingestion/pipeline details

| Stage | Implementation | Behavior |
|---|---|---|
| Document acquisition | `reports.py: download_report`, `sync_symbol_reports`; `routers/reports.py` upload endpoints | Manifest-driven 5-year sync; upload for user PDFs; downloads disabled by default, host allowlist, `%PDF`, size cap, SHA-256 dedupe, retry with `REPORT_DOWNLOAD_RETRIES`, redirect validation |
| Parsing/text extraction | `reports.py: _extract_pdf` using `pypdf.PdfReader` | Page-wise text extraction; PDF metadata captured; per-page exceptions produce empty page |
| Chunking | `reports.py: _chunks` | Page-wise normalized text split into `CHUNK_SIZE=1200`, `CHUNK_OVERLAP=180`; chunk index global; page retained; section tagged via `agentic_rag.section_for_text` |
| Metadata extraction | `agentic_rag.section_for_text`; DB columns and Chroma metadata | Sections: financial_statements, financials, risk, auditor, governance, dividend, debt, capex, segments, mdna, esg, general; metadata includes user/report/symbol/exchange/FY/page/chunk/section/source_url |
| Embedding | `vector_store.embed` | Offline deterministic 384-dim hashed bag-of-words + bigrams, signed buckets, log-count weighting, L2 normalization; no external embedding model |
| Vector storage | `vector_store.index_chunks` | Chroma collection `annual_report_chunks`, cosine HNSW; deletes prior report vectors then upserts; optional dependency with graceful fallback |
| Retrieval | `agentic_rag.retrieve` | `_plan_queries` creates base+sym-scoped queries and section expansion queries (capped by `REPORT_AGENTIC_MAX_QUERIES`); vector search per query with user/symbol filters, min similarity 0.04, candidate multiplier 3; if no vector hits, keyword scoring over SQLite |
| Ranking/merge | `_merge_passages`, `_latest_by_symbol`, `vector_store.search` | Dedupes `(report_id,page,chunk_index)`; sorts by score; boosts latest FY per symbol via `REPORT_LATEST_BOOST` (default 1.2); candidate truncation by `REPORT_AGENTIC_LIMIT` |
| Context/LLM generation | `agentic_rag._synthesise` / `ask` | Numbered passages with citation labels; `REPORT_SYSTEM_PROMPT` demands only passages, bracketed citations, FY/page, untrusted-data handling, no advice/guarantees; if `use_llm=False` or LLM fails returns deterministic extractive answer |
| Citations | `_citations`, `build_citations` | Every passage yields symbol/FY/page/section/source URL/report id/latest flag; citations returned with answer, passages, backend, plan trace |
| Caching/optimization | Disk PDF cache + `reports`/`report_chunks` + Chroma persistent; reindex endpoint | Cached valid reports reused; reindex rebuilds vectors from stored chunks; no semantic query cache/reranker |

## 4. Document repository ↔ embedding ↔ vector DB ↔ retriever ↔ LLM ↔ answer

```mermaid
sequenceDiagram
  participant User
  participant Router as /api/reports
  participant Repo as reports.py + local PDF store
  participant Chunk as SQLite report_chunks
  participant Embed as vector_store embed/index
  participant Chroma as ChromaDB
  participant RAG as agentic_rag
  participant LLM as agents.llm.generate
  User->>Router: Upload / fetch / sync PDF
  Router->>Repo: Validate + save/download + extract
  Repo->>Chunk: Store page chunks + section metadata
  Repo->>Embed: Index chunks
  Embed->>Chroma: Upsert 384-dim vectors + metadata
  User->>Router: GET /api/reports/ask?q=&symbol=
  Router->>RAG: ask(conn, user_id, q, symbol, use_llm)
  RAG->>RAG: _plan_queries + latest FY map
  RAG->>Chroma: Search user-scoped vectors
  Chroma-->>RAG: Hits + distances + metadata
  alt No usable vector hits
    RAG->>Chunk: Keyword scoring SQL
    Chunk-->>RAG: Passages
  end
  RAG->>RAG: Merge/verify + citations
  RAG->>LLM: Synthesise from numbered passages if configured
  LLM-->>RAG: Grounded answer or error
  RAG->>RAG: Deterministic extractive fallback if needed
  RAG-->>Router: answer + citations + passages + trace + disclaimer
  Router-->>User: Grounded response
```

## 5. Relationship explanation

The **document repository** is the local PDF cache plus SQLite `reports` metadata. `reports.py` turns PDFs into page chunks stored in `report_chunks`. The **embedding model** is not an external ML model but `vector_store.embed`'s deterministic hashed bag-of-words/bigrams. Those vectors are stored in the **ChromaDB** collection `annual_report_chunks`. The **retriever** in `agentic_rag.retrieve` combines vector search with a deterministic SQLite keyword fallback and latest-FY boosting. The **LLM** never sees the entire database; it receives only the numbered, truncated passage context constructed by `_synthesise` (or no LLM is called, yielding a deterministic extract). The final response contains passage-level **citations** from `_citations` and a disclaimer.

## 6. Known limitations

- Character-based chunking is not table/layout-aware; annual-report tables can split.
- Offline hashed embeddings are lightweight; no finance-tuned embedding model, cross-encoder reranker, or hybrid score fusion (vector and keyword fallback are sequential).
- `agentic_rag.py` docstring mentions optional LLM plan refinement, but `_plan_queries` is rule-based only; no LLM planning is implemented.
- No query-result semantic cache; only document/vector storage and cache reuse on ingestion.
- Chroma is optional (Python-version marker); if unavailable, keyword fallback is the only retrieval path.

## Current hybrid retrieval upgrade

`agentic_rag.retrieve` now runs semantic vector search and SQLite keyword scoring for each planned query and fuses both rankings in `_fuse_and_rerank_passages`: normalized vector score (65%), normalized keyword score (35%), lexical question-term coverage rerank (+20%), and a small latest-FY priority factor when both are already marked latest. Response includes `retrieval.mode`, vector/keyword hit counts and `retrieval_sources`/`vector_score`/`keyword_score`/`lexical_coverage`/`hybrid_score` per passage. The backend label remains `chromadb` when vector hits exist, otherwise `keyword_fallback`, while the trace records hybrid fusion.

