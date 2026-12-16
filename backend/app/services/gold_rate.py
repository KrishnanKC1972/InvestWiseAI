"""Current gold rate lookup for the gold asset calculator.

Primary path asks the configured LLM to extract the 24K rate, supplying a live
XAU/USD and USD/INR market quote as source context when available. If the LLM is
not configured or fails, the live quote is used directly; if live lookup also
fails, a clearly-labelled configurable fallback rate is returned.
"""

from __future__ import annotations

import json
import re
import time
from datetime import date, datetime, timezone

import httpx

from ..agents.llm import generate
from ..config import settings

TROY_OUNCE_GRAMS = 31.1034768
_BASE_CACHE: dict = {"timestamp": 0.0, "payload": None}

GOLD_SYSTEM_PROMPT = """You extract current gold market rates for an Indian financial planning app.
Return ONLY valid JSON with exactly these keys:
{"rate_24k_per_gram": number, "rate_date": "YYYY-MM-DD", "source": string, "note": string}
Do not wrap the JSON in markdown. Use the supplied MARKET_QUOTE as authoritative when present.
"""


def _fetch_live_24k_rate() -> dict | None:
    try:
        gold_response = httpx.get("https://api.gold-api.com/price/XAU", timeout=8)
        gold_response.raise_for_status()
        fx_response = httpx.get("https://open.er-api.com/v6/latest/USD", timeout=8)
        fx_response.raise_for_status()
        gold = gold_response.json() or {}
        fx = fx_response.json() or {}
        usd_per_ounce = float(gold.get("price"))
        usd_inr = float((fx.get("rates") or {}).get("INR"))
        if usd_per_ounce <= 0 or usd_inr <= 0:
            return None
        rate_24k = round(usd_per_ounce * usd_inr / TROY_OUNCE_GRAMS, 2)
        if not (1000 <= rate_24k <= 100000):
            return None
        updated = str(gold.get("updatedAt") or "")[:10]
        rate_date = updated if re.match(r"^\d{4}-\d{2}-\d{2}$", updated) else date.today().isoformat()
        return {
            "rate_24k_per_gram": rate_24k,
            "rate_date": rate_date,
            "source": "Live XAU/USD via gold-api.com + USD/INR via open.er-api.com",
            "note": (
                "International 24K spot gold converted to INR per gram. Indian retail/bullion "
                "prices can differ due to import duty, GST, making charges and local premiums."
            ),
            "is_fallback": False,
        }
    except Exception:
        return None


def _parse_llm_json(text: str) -> dict | None:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(cleaned[start:end + 1])
    except (TypeError, ValueError, json.JSONDecodeError):
        return None
    try:
        rate = float(parsed.get("rate_24k_per_gram"))
    except (TypeError, ValueError):
        return None
    if not (1000 <= rate <= 100000):
        return None
    return {
        "rate_24k_per_gram": round(rate, 2),
        "rate_date": str(parsed.get("rate_date") or date.today().isoformat())[:10],
        "source": str(parsed.get("source") or "LLM market extraction")[:200],
        "note": str(parsed.get("note") or "")[:400],
    }


def _resolve_base_rate(force: bool = False) -> dict:
    now = time.time()
    cached = _BASE_CACHE.get("payload")
    if (
        not force
        and cached
        and now - float(_BASE_CACHE.get("timestamp") or 0.0) < settings.gold_rate_cache_seconds
    ):
        return cached

    live = _fetch_live_24k_rate()
    today = date.today().isoformat()
    if live:
        base = dict(live)
    else:
        fallback_rate = round(float(settings.gold_rate_24k_default_inr or 12000.0), 2)
        base = {
            "rate_24k_per_gram": fallback_rate,
            "rate_date": today,
            "source": "Configured fallback reference rate (GOLD_RATE_24K_DEFAULT_INR)",
            "note": (
                "Live market quote and LLM were unavailable; using the configured fallback 24K rate. "
                "Enter your local bullion rate for precision."
            ),
            "is_fallback": True,
        }

    llm_used = False
    llm_provider = None
    llm_error = None
    prompt = (
        f"Today is {today}. Extract the current 24-karat gold market rate in India in INR per gram "
        "using the MARKET_QUOTE as the authoritative source when present. Return ONLY the JSON object.\n"
        f"MARKET_QUOTE (JSON): {json.dumps(base, default=str)}"
    )
    result = generate(GOLD_SYSTEM_PROMPT, prompt)
    if result and result.text:
        parsed = _parse_llm_json(result.text)
        if parsed:
            llm_used = True
            llm_provider = f"{result.provider}:{result.model}"
            base = {
                **base,
                "rate_24k_per_gram": parsed["rate_24k_per_gram"],
                "rate_date": parsed.get("rate_date") or base.get("rate_date") or today,
                "source": f"LLM {llm_provider} — {parsed.get('source') or base.get('source')}",
                "note": parsed.get("note") or base.get("note"),
            }
        else:
            llm_error = "LLM response could not be parsed as a gold-rate JSON object."
    elif result is None:
        llm_error = "No LLM provider is configured."
    else:
        llm_error = result.error or "LLM call failed."

    base["used_llm"] = llm_used
    base["llm_provider"] = llm_provider
    base["llm_error"] = llm_error
    _BASE_CACHE["timestamp"] = now
    _BASE_CACHE["payload"] = base
    return base


def get_gold_rate(carat: int, force: bool = False) -> dict:
    carat = int(carat)
    if carat < 1 or carat > 24:
        raise ValueError("carat must be between 1 and 24")
    base = _resolve_base_rate(force=force)
    rate_24k = float(base.get("rate_24k_per_gram") or 0.0)
    purity_factor = carat / 24.0
    rate_per_gram = round(rate_24k * purity_factor, 2)
    return {
        "carat": carat,
        "purity_pct": round(purity_factor * 100, 2),
        "rate_24k_per_gram": round(rate_24k, 2),
        "rate_per_gram": rate_per_gram,
        "rate_date": base.get("rate_date") or date.today().isoformat(),
        "source": base.get("source") or "Market reference",
        "note": base.get("note") or "",
        "used_llm": bool(base.get("used_llm")),
        "llm_provider": base.get("llm_provider"),
        "llm_error": base.get("llm_error"),
        "is_fallback": bool(base.get("is_fallback")),
        "as_of": datetime.now(timezone.utc).isoformat(),
    }
