from __future__ import annotations

import hashlib
import re
import threading
from datetime import datetime, timezone
from typing import Iterable

from ..config import settings
from .demo_data import DEMO_NEWS, DEMO_SOURCE
from .market_data import iso, yahoo_symbol
from .symbols import resolve_symbol

try:
    import yfinance as yf
except Exception:  # pragma: no cover
    yf = None

_LOCK = threading.Lock()
_MEMORY: dict[str, tuple[datetime, dict]] = {}

NEGATIVE_HIGH = {
    "fraud", "investigation", "probe", "default", "insolvency", "bankruptcy", "downgrade",
    "penalty", "ban", "resignation", "ceo exit", "auditor", "going concern", "recall",
    "lawsuit", "class action", "regulatory action", "search operation", "money laundering",
}
NEGATIVE = {
    "loss", "decline", "fall", "drop", "miss", "weak", "pressure", "layoff", "slump",
    "concern", "risk", "cut", "lower", "negative", "disappoint", "delay", "recall",
    "competition", "margin pressure", "downgrade", "provision", "impairment",
}
POSITIVE_HIGH = {
    "record profit", "order win", "major contract", "approval", "upgrade", "bonus issue",
    "stock split", "dividend", "acquisition", "partnership", "expansion",
}
POSITIVE = {
    "beat", "growth", "profit", "rise", "gain", "surge", "strong", "positive", "win",
    "approval", "upgrade", "dividend", "expansion", "recovery", "improve",
}
CATEGORY_KEYWORDS = {
    "earnings": ["earnings", "profit", "revenue", "quarter", "q1", "q2", "q3", "q4", "results"],
    "regulatory": ["regulator", "sebi", "rbi", "penalty", "approval", "compliance", "probe", "investigation"],
    "governance": ["board", "auditor", "resignation", "governance", "related party"],
    "m&a": ["merger", "acquisition", "takeover", "stake", "demerger", "restructuring"],
    "guidance": ["guidance", "outlook", "forecast", "target"],
    "dividend": ["dividend", "buyback", "bonus", "split"],
    "regulatory_action": ["ban", "penalty", "show cause", "search operation"],
}


def _contains(text: str, words: Iterable[str]) -> list[str]:
    return sorted({word for word in words if word in text})


def classify_news(title: str, summary: str = "") -> dict:
    text = f"{title} {summary}".lower()
    high_negative = _contains(text, NEGATIVE_HIGH)
    high_positive = _contains(text, POSITIVE_HIGH)
    negative = _contains(text, NEGATIVE)
    positive = _contains(text, POSITIVE)

    if high_negative or (len(negative) >= 2 and len(negative) > len(positive)):
        sentiment = "negative"
        severity = "high" if high_negative or len(negative) >= 3 else "medium"
        matched = high_negative or negative
    elif high_positive or (len(positive) > len(negative) and positive):
        sentiment = "positive"
        severity = "high" if high_positive else "low" if len(positive) == 1 else "medium"
        matched = high_positive or positive
    else:
        sentiment = "neutral"
        severity = "medium" if negative or positive else "low"
        matched = negative or positive

    category = "general"
    for name, words in CATEGORY_KEYWORDS.items():
        if any(word in text for word in words):
            category = name
            break

    if sentiment == "negative":
        impact = (
            "Potentially negative for the holding. Review the original disclosure and assess "
            "whether the issue is one-off or structural before changing your position."
        )
    elif sentiment == "positive":
        impact = (
            "Potentially supportive for the holding, but a single headline is not an investment "
            "case. Validate the details and financial impact in the primary source."
        )
    else:
        impact = (
            "Unclear directional impact. Monitor for confirmation from the company or a regulator."
        )
    return {
        "sentiment": sentiment,
        "severity": severity,
        "category": category,
        "impact": impact,
        "matched_keywords": matched[:6],
    }


def _fingerprint(title: str) -> str:
    words = re.sub(r"[^a-z0-9 ]", " ", title.lower()).split()
    return " ".join(sorted(set(words)))


def _parse_date(value) -> str:
    if not value:
        return iso()
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value, tz=timezone.utc).isoformat()
        except (OSError, ValueError):
            return iso()
    raw = str(value).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(raw)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.isoformat()
    except ValueError:
        return iso()


def _demo_items(symbol: str) -> list[dict]:
    items = []
    for raw in DEMO_NEWS:
        if raw["symbol"] != symbol:
            continue
        classification = classify_news(raw["title"], raw["summary"])
        items.append(
            {
                "symbol": symbol,
                "title": raw["title"],
                "summary": raw["summary"],
                "published_at": raw["published_at"],
                "source": f"{raw['source']} (illustrative)",
                "url": raw.get("url"),
                "sentiment": raw.get("sentiment", classification["sentiment"]),
                "severity": raw.get("severity", classification["severity"]),
                "category": raw.get("category", classification["category"]),
                "impact": classification["impact"],
                "is_demo": True,
                "data_type": "illustrative_demo",
                "source_note": DEMO_SOURCE,
            }
        )
    return items


def _live_items(symbol: str) -> list[dict]:
    if yf is None:
        raise RuntimeError("yfinance is not installed")
    raw_items = yf.Ticker(yahoo_symbol(symbol)).news or []
    output = []
    for raw in raw_items:
        content = raw.get("content", raw) if isinstance(raw, dict) else {}
        title = content.get("title") or raw.get("title") if isinstance(raw, dict) else None
        if not title:
            continue
        summary = content.get("summary") or content.get("description") or ""
        provider = content.get("provider") or {}
        source = provider.get("displayName") if isinstance(provider, dict) else None
        canonical = content.get("canonicalUrl") or {}
        url = canonical.get("url") if isinstance(canonical, dict) else None
        if not url and isinstance(raw, dict):
            url = raw.get("link")
        published = (
            content.get("pubDate") or content.get("displayTime") or content.get("providerPublishTime")
        )
        classification = classify_news(title, summary or "")
        output.append(
            {
                "symbol": symbol,
                "title": title.strip(),
                "summary": (summary or "").strip()[:1200],
                "published_at": _parse_date(published),
                "source": source or "Yahoo Finance news feed",
                "url": url,
                "sentiment": classification["sentiment"],
                "severity": classification["severity"],
                "category": classification["category"],
                "impact": classification["impact"],
                "is_demo": False,
                "data_type": "provider_news",
                "source_note": "Headline data from a third-party feed; verify with the original publisher.",
            }
        )
    return output


def _dedupe(items: list[dict]) -> list[dict]:
    seen_titles: set[str] = set()
    seen_urls: set[str] = set()
    result = []
    for item in sorted(items, key=lambda x: x.get("published_at", ""), reverse=True):
        url = (item.get("url") or "").split("?")[0]
        fp = _fingerprint(item.get("title", ""))
        if url and url in seen_urls:
            continue
        if fp and fp in seen_titles:
            continue
        if url:
            seen_urls.add(url)
        if fp:
            seen_titles.add(fp)
        result.append(item)
    return result


def get_news(symbol: str, force: bool = False) -> dict:
    resolution = resolve_symbol(symbol)
    if resolution["status"] != "ok" and not resolution["is_resolved"]:
        return {
            "symbol": resolution["symbol"],
            "items": [],
            "count": 0,
            "negative_count": 0,
            "high_severity_count": 0,
            "source": "No news source available",
            "data_type": "unavailable",
            "status": "symbol_changed",
            "symbol_status": resolution["status"],
            "successors": resolution["successors"],
            "note": resolution["note"] or "Symbol changed and has no direct news feed.",
            "fetched_at": iso(),
            "deduplicated": True,
        }
    symbol = resolution["symbol"].upper()
    key = f"news:{symbol}:{settings.news_provider}"
    now = datetime.now(timezone.utc)
    if not force:
        with _LOCK:
            cached = _MEMORY.get(key)
            if cached and (now - cached[0]).total_seconds() <= settings.news_cache_seconds:
                return cached[1]

    provider = settings.news_provider
    items: list[dict] = []
    status = "ok"
    note = None
    if provider == "demo":
        items = _demo_items(symbol)
        if not items:
            note = "No illustrative news is available for this symbol."
    elif provider == "disabled":
        status = "unavailable"
        note = "News provider is disabled."
    else:
        try:
            items = _live_items(symbol)
            if not items:
                note = "The news provider returned no recent articles for this symbol."
        except Exception as exc:
            status = "unavailable"
            note = f"News provider unavailable: {str(exc)[:180]}"
    items = _dedupe(items)
    result = {
        "symbol": symbol,
        "items": items,
        "count": len(items),
        "negative_count": sum(1 for i in items if i["sentiment"] == "negative"),
        "high_severity_count": sum(1 for i in items if i["severity"] == "high"),
        "source": "Yahoo Finance news feed" if provider != "demo" else DEMO_SOURCE,
        "data_type": "provider_news" if provider != "demo" else "illustrative_demo",
        "status": status,
        "note": note,
        "fetched_at": iso(),
        "deduplicated": True,
    }
    with _LOCK:
        _MEMORY[key] = (now, result)
    return result


def get_portfolio_news(symbols: list[str]) -> dict:
    all_items: list[dict] = []
    per_symbol = []
    for symbol in symbols:
        payload = get_news(symbol)
        all_items.extend(payload["items"])
        per_symbol.append(
            {
                "symbol": symbol,
                "count": payload["count"],
                "negative_count": payload["negative_count"],
                "high_severity_count": payload["high_severity_count"],
                "status": payload["status"],
            }
        )
    deduped = _dedupe(all_items)
    immediate = [
        item for item in deduped
        if item["sentiment"] == "negative" and item["severity"] in {"high", "medium"}
    ]
    return {
        "items": deduped,
        "count": len(deduped),
        "negative_count": sum(1 for i in deduped if i["sentiment"] == "negative"),
        "immediate_review": immediate,
        "immediate_review_count": len(immediate),
        "per_symbol": per_symbol,
        "fetched_at": iso(),
        "note": (
            "Headlines are deduplicated and keyword-classified. Negative headlines are not treated "
            "as verified facts; open the source link before acting."
        ),
    }
