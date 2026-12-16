"""Offline-friendly ChromaDB vector index for annual-report chunks.

The embedding function is a deterministic hashed bag-of-words/bigram vector. This
avoids downloading embedding models or sending report text to a third party. It is
intentionally lightweight; swap in a proper financial embedding model for production.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import threading

from ..config import settings

logger = logging.getLogger("investwise.vector")

try:
    import chromadb
    from chromadb.config import Settings as ChromaSettings

    CHROMA_AVAILABLE = True
except Exception:  # pragma: no cover - optional dependency
    chromadb = None
    ChromaSettings = None
    CHROMA_AVAILABLE = False

COLLECTION_NAME = "annual_report_chunks"
DIMENSIONS = 384
_LOCK = threading.Lock()
_CLIENT = None
_COLLECTION = None


def available() -> bool:
    return CHROMA_AVAILABLE


def _tokens(text: str) -> list[str]:
    words = [w for w in re.findall(r"[a-z0-9]{3,}", text.lower())]
    bigrams = [f"{words[i]}_{words[i + 1]}" for i in range(len(words) - 1)]
    return words + bigrams


def embed(text: str) -> list[float]:
    vector = [0.0] * DIMENSIONS
    tokens = _tokens(text)
    if not tokens:
        return vector
    counts: dict[str, int] = {}
    for token in tokens:
        counts[token] = counts.get(token, 0) + 1
    for token, count in counts.items():
        digest = hashlib.sha1(token.encode()).digest()
        index = int.from_bytes(digest[:4], "big") % DIMENSIONS
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vector[index] += sign * (1.0 + math.log(count))
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


def _get_collection():
    global _CLIENT, _COLLECTION
    if not CHROMA_AVAILABLE:
        return None
    with _LOCK:
        if _COLLECTION is not None:
            return _COLLECTION
        try:
            path = settings.data_dir / "chroma"
            path.mkdir(parents=True, exist_ok=True)
            _CLIENT = chromadb.PersistentClient(
                path=str(path),
                settings=ChromaSettings(anonymized_telemetry=False, allow_reset=True),
            )
            _COLLECTION = _CLIENT.get_or_create_collection(
                name=COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"},
            )
            return _COLLECTION
        except Exception as exc:  # pragma: no cover - environment dependent
            logger.warning("ChromaDB unavailable; using keyword fallback: %s", exc)
            _COLLECTION = None
            return None


def index_chunks(
    user_id: str,
    report_id: str,
    symbol: str,
    financial_year: str,
    exchange: str,
    chunks: list[dict],
    source_url: str | None = None,
) -> bool:
    collection = _get_collection()
    if collection is None or not chunks:
        return False
    try:
        with _LOCK:
            try:
                collection.delete(where={"report_id": report_id})
            except Exception:
                pass
            ids = [f"{report_id}:{chunk['chunk_index']}" for chunk in chunks]
            documents = [chunk["text"] for chunk in chunks]
            embeddings = [embed(chunk["text"]) for chunk in chunks]
            metadatas = [
                {
                    "user_id": user_id,
                    "report_id": report_id,
                    "symbol": symbol,
                    "exchange": exchange,
                    "financial_year": financial_year,
                    "page": int(chunk.get("page") or 0),
                    "chunk_index": int(chunk["chunk_index"]),
                    "section": str(chunk.get("section") or "general"),
                    "source_url": source_url or "",
                }
                for chunk in chunks
            ]
            collection.upsert(
                ids=ids, documents=documents, embeddings=embeddings, metadatas=metadatas
            )
        return True
    except Exception as exc:  # pragma: no cover - environment dependent
        logger.warning("Could not index report %s in Chroma: %s", report_id, exc)
        return False


def delete_chunks(report_id: str) -> None:
    collection = _get_collection()
    if collection is None:
        return
    try:
        with _LOCK:
            collection.delete(where={"report_id": report_id})
    except Exception as exc:  # pragma: no cover
        logger.warning("Could not delete vectors for %s: %s", report_id, exc)


def search(
    user_id: str,
    query: str,
    symbol: str | None = None,
    limit: int = 6,
    min_similarity: float = 0.04,
    latest_by_symbol: dict[str, str] | None = None,
    latest_boost: float = 1.0,
    max_chars: int = 900,
    candidate_multiplier: int = 3,
) -> list[dict]:
    collection = _get_collection()
    if collection is None or not query.strip():
        return []
    where: dict = {"user_id": user_id}
    if symbol:
        where = {"$and": [{"user_id": user_id}, {"symbol": symbol}]}
    try:
        with _LOCK:
            result = collection.query(
                query_embeddings=[embed(query)],
                n_results=max(limit, limit * candidate_multiplier),
                where=where,
                include=["documents", "metadatas", "distances"],
            )
        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]
        latest_by_symbol = latest_by_symbol or {}
        hits = []
        for document, metadata, distance in zip(documents, metadatas, distances):
            similarity = 1.0 - float(distance)
            if similarity < min_similarity:
                continue
            symbol_key = metadata.get("symbol")
            is_latest = (
                bool(latest_by_symbol)
                and metadata.get("financial_year") == latest_by_symbol.get(symbol_key)
            )
            score = similarity * (latest_boost if is_latest else 1.0)
            hits.append(
                {
                    "score": round(score, 4),
                    "similarity": round(similarity, 4),
                    "is_latest": is_latest,
                    "text": document[:max_chars],
                    "page": metadata.get("page"),
                    "chunk_index": metadata.get("chunk_index"),
                    "report_id": metadata.get("report_id"),
                    "symbol": symbol_key,
                    "financial_year": metadata.get("financial_year"),
                    "section": metadata.get("section") or "general",
                    "source_url": metadata.get("source_url") or None,
                    "citation": (
                        f"{symbol_key} {metadata.get('financial_year')} "
                        f"annual report, page {metadata.get('page')}"
                    ),
                }
            )
        hits.sort(key=lambda item: item["score"], reverse=True)
        return hits[:limit]
    except Exception as exc:  # pragma: no cover - environment dependent
        logger.warning("Chroma query failed; keyword fallback will be used: %s", exc)
        return []


def stats() -> dict:
    collection = _get_collection()
    if collection is None:
        return {"available": False, "backend": "keyword_fallback", "chunks": 0}
    try:
        return {
            "available": True,
            "backend": "chromadb",
            "chunks": collection.count(),
            "embedding": "deterministic hashed bag-of-words (offline)",
        }
    except Exception:
        return {"available": False, "backend": "keyword_fallback", "chunks": 0}
