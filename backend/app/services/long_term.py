"""Long-term fundamental screening ("Top 30" across market-cap buckets).

The screen is intentionally evidence-first:

* the universe is a curated list of NSE symbols (no metrics are hardcoded);
* every metric is fetched from the configured provider and cached;
* market-cap buckets are derived from provider full market cap (validate against
  the latest AMFI large/mid/small-cap list);
* governance, FII/DII splits and industry P/E are marked unavailable when the
  provider does not supply them rather than estimated;
* fair value is a transparent model output, not a price target.

The result is a research shortlist, never personalised advice or an order.
"""

from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError, as_completed
from datetime import datetime, timezone
from pathlib import Path

from ..config import BACKEND_DIR, settings
from .analysis import analyse_stock_risk
from .fundamentals import get_fundamentals
from .market_data import get_quote, iso

_LOCK = threading.Lock()
_BUILD_LOCK = threading.Lock()
_MEMORY: dict = {"result": None, "at": 0.0}

CACHE_PATH = settings.cache_root / "long_term.json"
DISCLAIMER = (
    "This is an educational research shortlist based on provider data, not personalised "
    "investment advice, a recommendation to buy or sell, or a guarantee of returns. Fair value "
    "and entry prices are transparent model outputs with assumptions, not price targets. Verify "
    "every figure against the latest audited filing and consult a SEBI-registered adviser."
)
METHODOLOGY = (
    "Deterministic weighted screen: revenue/profit/EPS growth, ROE, ROCE, leverage, margin "
    "trend, cash flow, promoter and institutional holding, and valuation (model fair value). "
    "Governance is flagged but not scored because it requires annual-report review. Scores are "
    "normalised by available evidence; holdings below the coverage threshold are excluded."
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_universe(path: Path | None = None) -> list[dict]:
    raw_path = path or settings.long_term_universe_path
    candidates = [
        Path(raw_path),
        BACKEND_DIR / "app" / "defaults" / "long_term_universe.json",
        BACKEND_DIR / "data" / "long_term_universe.json",
    ]
    path = next((candidate for candidate in candidates if candidate.exists()), None)
    if path is None:
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    entries = raw.get("symbols", raw if isinstance(raw, list) else [])
    output = []
    seen = set()
    for item in entries:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("symbol") or "").strip().upper()
        if not symbol or symbol in seen:
            continue
        seen.add(symbol)
        output.append(
            {
                "symbol": symbol,
                "exchange": str(item.get("exchange") or "NSE").upper(),
                "sector": item.get("sector"),
            }
        )
    return output


def market_cap_bucket(crore: float | None) -> str | None:
    if crore is None:
        return None
    if crore >= settings.long_term_large_cap_crore:
        return "large"
    if crore >= settings.long_term_mid_cap_crore:
        return "mid"
    if crore >= settings.long_term_small_cap_crore:
        return "small"
    return "micro"


def _tier(value: float | None, tiers: list[tuple[float, int]]) -> int | None:
    if value is None:
        return None
    for threshold, points in tiers:
        if value >= threshold:
            return points
    return 0


def _fair_value(values: dict, roe: float | None, growth: float | None):
    eps = values.get("eps")
    if eps is None or eps <= 0:
        return None, None, None
    anchor = 18.0
    if roe is not None:
        anchor += max(-6.0, min(8.0, (roe - 15) * 0.4))
    if growth is not None:
        anchor += max(-4.0, min(6.0, (growth - 10) * 0.2))
    fair_pe = max(10.0, min(32.0, anchor))
    fair = eps * fair_pe
    return round(fair, 2), round(fair * 0.85, 2), round(fair_pe, 2)


def _scenarios(eps: float | None, eps_cagr: float | None, fair_pe: float | None):
    if eps is None or eps <= 0 or fair_pe is None:
        return None

    def value(growth_pct: float, exit_pe: float) -> float:
        growth = max(-20.0, min(35.0, growth_pct)) / 100
        future_eps = eps * ((1 + growth) ** 5)
        return round((future_eps * exit_pe) / (1.12 ** 5), 2)

    base_growth = eps_cagr if eps_cagr is not None else 8.0
    return {
        "optimistic": {
            "value": value(base_growth + 5, fair_pe * 1.1),
            "assumptions": f"EPS CAGR {base_growth + 5:.1f}% for 5 years; exit P/E {fair_pe * 1.1:.1f}x; 12% discount.",
        },
        "base": {
            "value": value(base_growth, fair_pe),
            "assumptions": f"EPS CAGR {base_growth:.1f}% for 5 years; exit P/E {fair_pe:.1f}x; 12% discount.",
        },
        "pessimistic": {
            "value": value(max(0.0, base_growth - 5), fair_pe * 0.8),
            "assumptions": f"EPS CAGR {max(0.0, base_growth - 5):.1f}% for 5 years; exit P/E {fair_pe * 0.8:.1f}x; 12% discount.",
        },
    }


def score_candidate(entry: dict, fundamentals: dict, quote: dict) -> dict:
    symbol = entry["symbol"]
    exchange = entry.get("exchange", "NSE")
    values = fundamentals.get("values") or {}
    data_type = fundamentals.get("data_type")
    verified = data_type in {"provider_aggregated", "licensed_provider", "user_supplied"} and any(
        value is not None for value in values.values()
    )
    sector = fundamentals.get("sector") or entry.get("sector") or "Unclassified"
    is_financial = sector == "Financial Services"
    cagr = fundamentals.get("cagr") or {}
    market_cap_crore = fundamentals.get("market_cap_crore")
    price = quote.get("price")
    if market_cap_crore is None and price is not None and fundamentals.get("shares_outstanding"):
        market_cap_crore = round(price * fundamentals["shares_outstanding"] / 10_000_000, 2)
    bucket = market_cap_bucket(market_cap_crore)

    base = {
        "symbol": symbol,
        "company_name": fundamentals.get("company_name") or symbol,
        "exchange": exchange,
        "sector": sector,
        "industry": fundamentals.get("industry") or sector,
        "market_cap_crore": market_cap_crore,
        "category": bucket,
        "price": price,
        "quote_data_type": quote.get("data_type"),
        "quote_as_of": quote.get("as_of"),
        "fundamentals_data_type": data_type,
        "period": fundamentals.get("period"),
        "source": fundamentals.get("source"),
        "eligible": False,
        "issues": [],
        "score": None,
        "data_coverage_pct": 0,
        "score_components": [],
    }

    if bucket == "micro":
        base["issues"].append("Below the small-cap floor in the configured bucket; excluded from the screen.")
        return base
    if bucket is None:
        base["issues"].append("Market capitalisation is unavailable; cannot validate the AMFI bucket.")
        return base
    if not verified:
        base["issues"].append("Verified fundamentals are unavailable or illustrative.")
        return base
    if price is None:
        base["issues"].append("No validated market price; valuation cannot be assessed.")
        return base

    rev_growth = cagr.get("revenue_3y")
    if rev_growth is None:
        rev_growth = cagr.get("revenue_5y")
    profit_growth = cagr.get("profit_3y")
    if profit_growth is None:
        profit_growth = cagr.get("profit_5y")
    eps_growth = cagr.get("eps_3y")
    roe = values.get("roe")
    roce = values.get("roce")
    de = values.get("debt_to_equity")
    cfo = values.get("cfo")
    fcf = values.get("fcf")
    pe = values.get("pe")
    pb = values.get("pb")
    margin_trend = (fundamentals.get("margin_trend") or {}).get("direction")
    promoter = fundamentals.get("promoter_holding_pct")
    institutional = fundamentals.get("institutional_holding_pct")

    fair, entry_price, fair_pe = _fair_value(values, roe, eps_growth or rev_growth)
    valuation_status = "Unavailable"
    valuation_gap = None
    if fair is not None and price:
        valuation_gap = round((fair - price) / price * 100, 2)
        valuation_status = (
            "Undervalued" if valuation_gap >= 15 else "Overvalued" if valuation_gap <= -10 else "Fair"
        )

    components: list[dict] = []

    def add(key, label, maximum, points, detail):
        if points is None:
            components.append({"key": key, "label": label, "max": maximum, "points": None, "detail": detail})
            return
        components.append({"key": key, "label": label, "max": maximum, "points": points, "detail": detail})

    add(
        "revenue_growth", "Revenue growth (3y CAGR)", 10,
        _tier(rev_growth, [(15, 10), (10, 7), (5, 4), (0, 2)]),
        f"{rev_growth:.1f}%" if rev_growth is not None else "unavailable",
    )
    add(
        "profit_growth", "Profit growth (3y CAGR)", 10,
        _tier(profit_growth, [(15, 10), (10, 7), (5, 4), (0, 2)]),
        f"{profit_growth:.1f}%" if profit_growth is not None else "unavailable",
    )
    add(
        "roe", "ROE", 12,
        _tier(roe, [(20, 12), (15, 10), (10, 5), (0, 2)]),
        f"{roe:.1f}%" if roe is not None else "unavailable",
    )
    add(
        "roce", "ROCE", 10,
        _tier(roce, [(20, 10), (15, 8), (10, 4), (0, 1)]),
        f"{roce:.1f}%" if roce is not None else "unavailable",
    )
    if is_financial:
        add("debt_to_equity", "Debt / equity", 8, None, "not meaningful for lenders; excluded")
    else:
        add(
            "debt_to_equity", "Debt / equity", 8,
            _tier(de, [(0.5, 8), (1.0, 5), (1.5, 2)]) if de is not None else None,
            f"{de:.2f}x" if de is not None else "unavailable",
        )
    add(
        "eps_growth", "EPS growth (3y CAGR)", 8,
        _tier(eps_growth, [(15, 8), (10, 6), (5, 3), (0, 1)]),
        f"{eps_growth:.1f}%" if eps_growth is not None else "unavailable",
    )
    add(
        "margin_trend", "Operating-margin trend", 6,
        {"improving": 6, "stable": 3, "declining": 0}.get(margin_trend) if margin_trend else None,
        margin_trend or "unavailable",
    )
    cash_points = None
    if cfo is not None or fcf is not None:
        cash_points = 6 if (cfo is not None and cfo > 0 and fcf is not None and fcf > 0) else 3 if (cfo is not None and cfo > 0) else 0
    add(
        "cash_flow", "Operating & free cash flow", 6, cash_points,
        f"CFO {cfo:,.0f} cr / FCF {fcf:,.0f} cr" if cfo is not None and fcf is not None else "unavailable",
    )
    add(
        "promoter", "Promoter holding (proxy)", 5,
        _tier(promoter, [(50, 5), (40, 3), (25, 1)]) if promoter is not None else None,
        f"{promoter:.1f}%" if promoter is not None else "unavailable",
    )
    add(
        "institutional", "Institutional holding (proxy)", 5,
        _tier(institutional, [(20, 5), (10, 3), (0.1, 1)]) if institutional is not None else None,
        f"{institutional:.1f}%" if institutional is not None else "unavailable",
    )
    if fair is not None and price:
        if valuation_gap >= 20:
            val_points = 10
        elif valuation_gap >= 5:
            val_points = 8
        elif valuation_gap >= -5:
            val_points = 5
        elif valuation_gap >= -15:
            val_points = 2
        else:
            val_points = 0
        val_detail = f"{valuation_status} ({valuation_gap:+.1f}% vs fair value)"
    elif pe is not None:
        val_points = 8 if pe <= 15 else 5 if pe <= 25 else 2 if pe <= 35 else 0
        val_detail = f"absolute P/E {pe:.1f}x (fair value unavailable)"
    else:
        val_points = None
        val_detail = "unavailable"
    add("valuation", "Valuation vs model fair value", 10, val_points, val_detail)

    available = [c for c in components if c["points"] is not None]
    possible = sum(c["max"] for c in available)
    earned = sum(c["points"] for c in available)
    score = round(earned / possible * 100, 1) if possible else None
    coverage = round(possible / 90 * 100, 1)

    risk = analyse_stock_risk(
        symbol, exchange, None, fundamentals, {"items": []},
        {**quote, "symbol_status": quote.get("symbol_status", "ok")},
    )
    risk_class = risk.get("risk_classification", "Unknown")
    risk_level = {
        "Low": "Low", "Medium": "Moderate", "High": "High", "Critical": "High", "Unknown": "High",
    }.get(risk_class, "High")
    key_risks = [
        f"{r['category']}: {r['description']}" for r in risk.get("risks", [])
        if r.get("severity") in {"high", "medium"}
    ][:3]
    if not key_risks:
        key_risks = list(risk.get("caveats") or [])[:3] or ["Review the latest annual report and quarterly results."]

    positive = sorted(
        [c for c in available if c["points"] > 0], key=lambda c: c["points"], reverse=True
    )[:3]
    rationale = [f"{c['label']}: {c['detail']}" for c in positive] or ["No differentiated positive factor was identified."]
    governance_concern = any(
        r.get("category") in {"Governance", "Regulatory"} and r.get("severity") in {"high", "medium"}
        for r in risk.get("risks", [])
    )
    governance_status = "concern" if governance_concern else "not_assessed"

    if risk_level == "High" and (score or 0) < 80:
        view = "Avoid"
    elif (score or 0) >= 78 and coverage >= 65 and valuation_status in {"Undervalued", "Fair"}:
        view = "Strong Buy"
    elif (score or 0) >= 65 and coverage >= 55 and valuation_status != "Overvalued":
        view = "Buy"
    elif (score or 0) >= 50:
        view = "Hold"
    else:
        view = "Avoid"

    highlight = None
    if valuation_status == "Undervalued" and view in {"Strong Buy", "Buy"}:
        highlight = "undervalued"
    elif margin_trend == "declining" or (profit_growth is not None and profit_growth < 0) or risk_level == "High":
        highlight = "deteriorating"
    elif governance_concern:
        highlight = "governance"

    timing = "Wait for a correction toward the entry zone."
    buy_now = False
    if entry_price is not None and price is not None:
        if price <= entry_price:
            timing = "Staggered accumulation now: price is at or below the entry zone."
            buy_now = True
        elif price <= (fair or price):
            timing = "Accumulate on dips; current price is above the entry zone but below fair value."

    base.update(
        {
            "eligible": coverage >= 55,
            "issues": [] if coverage >= 55 else ["Insufficient metric coverage for a long-term view."],
            "market_cap_crore": market_cap_crore,
            "category": bucket,
            "score": score,
            "data_coverage_pct": coverage,
            "risk_level": risk_level,
            "risk_classification": risk_class,
            "risk_score": risk.get("risk_score"),
            "governance_status": governance_status,
            "highlight": highlight,
            "investment_view": view,
            "rationale": rationale,
            "key_risks": key_risks,
            "score_components": components,
            "revenue_growth_3y": cagr.get("revenue_3y"),
            "revenue_growth_5y": cagr.get("revenue_5y"),
            "profit_growth_3y": cagr.get("profit_3y"),
            "profit_growth_5y": cagr.get("profit_5y"),
            "eps_growth_3y": cagr.get("eps_3y"),
            "roe": roe,
            "roce": roce,
            "debt_to_equity": de,
            "operating_margin": values.get("operating_margin"),
            "net_margin": values.get("net_margin"),
            "cfo": cfo,
            "fcf": fcf,
            "pe": pe,
            "pb": pb,
            "industry_pe": None,
            "promoter_holding_pct": promoter,
            "institutional_holding_pct": institutional,
            "fii_dii_note": "Provider institutional proxy; split FII/DII requires the shareholding filing.",
            "fair_value": fair,
            "entry_price": entry_price,
            "fair_pe": fair_pe,
            "valuation_status": valuation_status,
            "valuation_gap_pct": valuation_gap,
            "scenarios": _scenarios(values.get("eps"), eps_growth, fair_pe),
            "strategy": {
                "suggested_entry_price": entry_price,
                "timing": timing,
                "buy_immediately": buy_now,
                "accumulation": "Stagger across 3-6 months (3-4 tranches) unless valuation is deeply discounted.",
                "holding_period": "5-10 years",
                "quarterly_monitoring": [
                    "Revenue and profit growth versus the 3-year CAGR trend",
                    "ROE/ROCE and operating-margin direction",
                    "Debt, interest coverage and operating/free cash flow",
                    "Promoter/institutional holding changes and pledging",
                    "Governance, auditor and regulatory disclosures",
                ],
                "downside_scenarios": key_risks,
            },
        }
    )
    return base


def _fetch_candidate(entry: dict) -> dict:
    try:
        fundamentals = get_fundamentals(entry["symbol"], entry.get("exchange", "NSE"))
        quote = get_quote(entry["symbol"], entry.get("exchange", "NSE"))
        return score_candidate(entry, fundamentals, quote)
    except Exception as exc:
        return {
            "symbol": entry["symbol"],
            "company_name": entry["symbol"],
            "exchange": entry.get("exchange", "NSE"),
            "sector": entry.get("sector") or "Unclassified",
            "eligible": False,
            "issues": [f"Could not score: {str(exc)[:160]}"],
            "score": None,
            "data_coverage_pct": 0,
            "category": None,
        }


def _cache_path() -> Path:
    return CACHE_PATH


def _load_cache(force: bool) -> dict | None:
    if force:
        return None
    with _LOCK:
        if _MEMORY["result"] and time.time() - _MEMORY["at"] <= settings.long_term_cache_seconds:
            return _MEMORY["result"]
    path = _cache_path()
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        generated = datetime.fromisoformat(data.get("generated_at", ""))
        if generated.tzinfo is None:
            generated = generated.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - generated).total_seconds()
        if age <= settings.long_term_cache_seconds:
            with _LOCK:
                _MEMORY["result"] = data
                _MEMORY["at"] = time.time()
            return data
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    return None


def _save_cache(result: dict) -> None:
    with _LOCK:
        _MEMORY["result"] = result
        _MEMORY["at"] = time.time()
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    except OSError:
        pass


def build_screen(force: bool = False, universe: list[dict] | None = None) -> dict:
    cache_allowed = universe is None
    cached = _load_cache(force) if cache_allowed else None
    if cached is not None:
        return cached

    entries = universe if universe is not None else load_universe()
    if not entries:
        return {
            "generated_at": _now(),
            "universe_size": 0,
            "categories": {"large": [], "mid": [], "small": []},
            "data_status": {"note": "The long-term universe file is missing or empty."},
            "methodology": METHODOLOGY,
            "disclaimer": DISCLAIMER,
        }

    candidates: list[dict] = []
    timed_out = False
    timeout_seconds = max(5, int(settings.long_term_build_timeout_seconds))
    with _BUILD_LOCK:
        cached = _load_cache(force=False) if cache_allowed and not force else None
        if cached is not None:
            return cached
        workers = max(1, min(settings.long_term_max_workers, len(entries)))
        pool = ThreadPoolExecutor(max_workers=workers)
        futures = [pool.submit(_fetch_candidate, entry) for entry in entries]
        try:
            for future in as_completed(futures, timeout=timeout_seconds):
                try:
                    candidates.append(future.result())
                except Exception as exc:
                    candidates.append({
                        "symbol": "?",
                        "company_name": "?",
                        "exchange": "NSE",
                        "eligible": False,
                        "issues": [f"Could not score: {str(exc)[:160]}"],
                        "score": None,
                        "data_coverage_pct": 0,
                        "category": None,
                    })
        except FuturesTimeoutError:
            timed_out = True
        finally:
            for future in futures:
                if not future.done():
                    future.cancel()
            # Never block the HTTP request on slow provider calls that already timed out.
            pool.shutdown(wait=False, cancel_futures=True)

    buckets: dict[str, list[dict]] = {"large": [], "mid": [], "small": []}
    for candidate in candidates:
        if not candidate.get("eligible"):
            continue
        bucket = candidate.get("category")
        if bucket in buckets:
            buckets[bucket].append(candidate)

    selection_notes: dict[str, str | None] = {}
    for key, items in buckets.items():
        qualified = [i for i in items if i.get("investment_view") != "Avoid"]
        qualified.sort(
            key=lambda item: (
                item.get("score") or 0,
                item.get("data_coverage_pct") or 0,
                item.get("roe") or 0,
            ),
            reverse=True,
        )
        buckets[key] = qualified[: settings.long_term_per_category]
        if len(buckets[key]) < settings.long_term_per_category:
            selection_notes[key] = (
                f"Only {len(buckets[key])} of {settings.long_term_per_category} qualified under the "
                "current data coverage and valuation thresholds. Expand the universe or refresh after "
                "new filings."
            )
        else:
            selection_notes[key] = None

    verified = sum(1 for c in candidates if c.get("fundamentals_data_type") == "provider_aggregated")
    insufficient = sum(1 for c in candidates if not c.get("eligible"))
    result = {
        "generated_at": _now(),
        "as_of": iso(),
        "universe_size": len(entries),
        "scored_count": len(candidates),
        "categories": {
            "large": buckets["large"],
            "mid": buckets["mid"],
            "small": buckets["small"],
        },
        "counts": {
            "large": len(buckets["large"]),
            "mid": len(buckets["mid"]),
            "small": len(buckets["small"]),
        },
        "selected_total": len(buckets["large"]) + len(buckets["mid"]) + len(buckets["small"]),
        "selection_notes": selection_notes,
        "data_status": {
            "verified_candidates": verified,
            "insufficient_or_excluded": insufficient,
            "screened_count": len(candidates),
            "timed_out": timed_out,
            "build_timeout_seconds": timeout_seconds,
            "market_provider": settings.market_provider,
            "fundamentals_provider": settings.fundamentals_provider,
            "large_cap_threshold_crore": settings.long_term_large_cap_crore,
            "mid_cap_threshold_crore": settings.long_term_mid_cap_crore,
            "small_cap_floor_crore": settings.long_term_small_cap_crore,
            "notes": [
                "Market-cap buckets use the current provider full market cap; validate against the latest AMFI list.",
                "Governance is flagged but not scored; review the annual report and auditor observations.",
                "Fair value is a transparent model (EPS x quality/growth-adjusted P/E), not a price target.",
                "FII/DII split and industry P/E require additional licensed datasets and are left unavailable.",
                *(
                    [f"Screening hit the {timeout_seconds}s time budget after {len(candidates)} of {len(entries)} symbols; refresh again to complete the universe."]
                    if timed_out else []
                ),
                *(
                    [f"Processed {len(candidates)} of {len(entries)} symbols in the build; cached provider data makes the next refresh faster."]
                    if len(candidates) < len(entries) and not timed_out else []
                ),
            ],
        },
        "methodology": METHODOLOGY,
        "disclaimer": DISCLAIMER,
    }
    # Do not cache an incomplete/time-limited screen for the full 6-hour TTL.
    if cache_allowed and not timed_out:
        _save_cache(result)
    return result
