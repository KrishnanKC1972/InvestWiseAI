"""Long-Term Industry Outlook & Top Companies.

Six strategic Indian-market themes are evaluated with a transparent five-factor
industry score. Within each theme the top listed companies are ranked from the
same provider fundamentals and labelled quotes used by the Long-Term 30 screen.
Financial fields are provider data; thematic commentary is distinguishable from
those fields and never substitutes for missing numbers.
"""

from __future__ import annotations

import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError, as_completed
from datetime import datetime, timezone
from pathlib import Path

from ..agents.llm import generate
from ..config import BACKEND_DIR, settings
from .fundamentals import get_fundamentals
from .long_term import score_candidate
from .market_data import get_quote, iso

_LOCK = threading.Lock()
_BUILD_LOCK = threading.Lock()
_MEMORY: dict = {"result": None, "at": 0.0}
CACHE_PATH = settings.cache_root / "long_term_industry.json"
FACTOR_WEIGHTS = {
    "policy_support": 0.20,
    "demand_runway": 0.25,
    "technology_adoption": 0.20,
    "infrastructure_domestic": 0.20,
    "global_opportunity": 0.15,
}
DISCLAIMER = (
    "This is an educational research view of industries and listed companies, not personalised "
    "investment advice, a recommendation to buy or sell, or a guarantee of returns. Industry themes "
    "are thematic interpretations, not company guidance. Financial figures come from provider data "
    "and may be delayed, incomplete or aggregated; verify with the latest audited filing and a "
    "SEBI-registered adviser before investing. Past performance and industry growth do not guarantee returns."
)
ANALYSIS_DISCLOSURE = (
    "Actual financial data: market capitalisation, price, growth, ROE, ROCE, debt/equity, cash flow and "
    "data freshness come from the configured market/fundamentals providers and are labelled with source "
    "and period where available. AI/rule-based interpretation: business overview, competitive advantage, "
    "future growth opportunities, key business risks and long-term outlook are thematic or rule-derived "
    "commentary (optionally LLM-assisted for industry themes) and are kept separate from actual financial "
    "figures. Missing figures are shown as unavailable and are never estimated or invented."
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _f(value) -> float | None:
    try:
        if value is None or value == "":
            return None
        number = float(value)
        return None if number != number else number
    except (TypeError, ValueError):
        return None


def load_industries(path: Path | None = None) -> dict:
    raw_path = path or settings.long_term_industries_path
    candidates = [
        Path(raw_path),
        BACKEND_DIR / "app" / "defaults" / "long_term_industries.json",
    ]
    path = next((candidate for candidate in candidates if candidate.exists()), None)
    if path is None:
        return {"industries": [], "methodology": ""}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"industries": [], "methodology": ""}


def _industry_score(factors: dict) -> float:
    total = 0.0
    available_weight = 0.0
    for key, weight in FACTOR_WEIGHTS.items():
        value = _f(factors.get(key))
        if value is not None:
            total += value * weight
            available_weight += weight
    return round(total / available_weight, 1) if available_weight else 0.0


def _ebitda_growth(fundamentals: dict) -> float | None:
    trends = [row for row in (fundamentals.get("trends") or []) if _f(row.get("ebitda_crore")) is not None]
    if len(trends) < 2:
        return None
    first = _f(trends[0].get("ebitda_crore"))
    last = _f(trends[-1].get("ebitda_crore"))
    if first is None or last is None or first <= 0 or last <= 0:
        return None
    years = max(1, len(trends) - 1)
    try:
        return round(((last / first) ** (1 / years) - 1) * 100, 2)
    except (ValueError, ZeroDivisionError):
        return None


def _fetch_company(entry: dict) -> dict:
    symbol = entry["symbol"]
    exchange = entry.get("exchange", "NSE")
    try:
        fundamentals = get_fundamentals(symbol, exchange)
        quote = get_quote(symbol, exchange)
        candidate = score_candidate(entry, fundamentals, quote)
        candidate["ebitda_growth_pct"] = _ebitda_growth(fundamentals)
        values = fundamentals.get("values") or {}
        candidate["cfo"] = _f(values.get("cfo"))
        candidate["fcf"] = _f(values.get("fcf"))
        candidate["operating_margin"] = _f(values.get("operating_margin"))
        candidate["net_margin"] = _f(values.get("net_margin"))
        candidate["period"] = fundamentals.get("period")
        candidate["source"] = fundamentals.get("source")
        candidate["fundamentals_source"] = fundamentals.get("source")
        candidate["quote_source"] = quote.get("source")
        candidate["quote_as_of"] = quote.get("as_of")
        candidate["quote_data_type"] = quote.get("data_type")
        candidate["fundamentals_data_type"] = fundamentals.get("data_type")
        candidate["data_quality"] = candidate.get("data_quality") or {
            "status": "verified" if candidate.get("eligible") else "insufficient",
            "issues": candidate.get("issues") or [],
        }
        candidate["industry_label"] = entry.get("industry") or candidate.get("sector") or entry.get("sector")
        return candidate
    except Exception as exc:  # noqa: BLE001
        return {
            "symbol": symbol,
            "company_name": symbol,
            "exchange": exchange,
            "sector": entry.get("sector") or "Unclassified",
            "industry_label": entry.get("industry") or entry.get("sector") or "Unclassified",
            "eligible": False,
            "issues": [f"Could not fetch provider data: {str(exc)[:160]}"],
            "score": None,
            "data_coverage_pct": 0,
            "data_quality": {"status": "insufficient", "issues": [f"Provider error: {str(exc)[:160]}"]},
        }


def _outlook(candidate: dict) -> tuple[str, str]:
    if not candidate.get("eligible") or candidate.get("score") is None:
        return "Neutral", "Insufficient verified financial data for a positive or negative classification; shown for reference only."
    score = _f(candidate.get("score")) or 0.0
    view = candidate.get("investment_view") or ""
    valuation = candidate.get("valuation_status") or "Unavailable"
    risk = candidate.get("risk_level") or "High"
    if view in {"Strong Buy", "Buy"} and score >= 60 and valuation != "Overvalued" and risk != "High":
        return "Positive", f"Fundamental score {score:.1f}/100 with {view.lower()} research view; valuation is {valuation.lower()} and risk is {str(risk).lower()}."
    if view in {"Strong Buy", "Buy", "Hold"} and score >= 45 and risk != "High":
        return "Neutral", f"Fundamental score {score:.1f}/100; balanced valuation/risk profile warrants monitoring rather than a positive label."
    return "Negative", f"Fundamental score {score:.1f}/100 with {view.lower() or 'weak'} research view, {str(valuation).lower()} valuation or elevated risk."


def _financial_strength(candidate: dict) -> str:
    roe = _f(candidate.get("roe"))
    roce = _f(candidate.get("roce"))
    debt = _f(candidate.get("debt_to_equity"))
    cfo = _f(candidate.get("cfo"))
    fcf = _f(candidate.get("fcf"))
    risk = candidate.get("risk_level")
    if roe is None and debt is None:
        return "Unavailable: profitability/debt data is missing."
    strong = (
        (roe is not None and roe >= 15)
        and (debt is None or debt <= 1.0)
        and (cfo is None or cfo > 0)
        and (fcf is None or fcf > 0)
        and risk != "High"
    )
    adequate = (roe is None or roe >= 10) and (debt is None or debt <= 2.0)
    grade = "Strong" if strong else "Adequate" if adequate else "Weak / Review"
    parts = [
        f"ROE {roe:.1f}%" if roe is not None else "ROE unavailable",
        f"ROCE {roce:.1f}%" if roce is not None else "ROCE unavailable",
        f"Debt/equity {debt:.2f}x" if debt is not None else "Debt/equity unavailable",
        f"CFO {'positive' if (cfo or 0) > 0 else 'negative/unavailable'}" if cfo is not None else "CFO unavailable",
    ]
    return f"{grade}: " + "; ".join(parts) + "."


def _business_overview(candidate: dict, theme: dict, entry: dict) -> str:
    name = candidate.get("company_name") or entry["symbol"]
    sector = candidate.get("sector") or entry.get("sector") or "Unclassified"
    sub_industry = entry.get("industry") or candidate.get("industry_label") or sector
    return (
        f"{name} is a listed Indian company in the {theme.get('name')} theme, operating in {sector} "
        f"({sub_industry}). {theme.get('description', '')} This thematic overview is contextual and "
        "is not a substitute for the company's annual report or filings."
    )


def _competitive_advantage(candidate: dict) -> str:
    parts: list[str] = []
    bucket = str(candidate.get("category") or "").lower()
    if bucket == "large":
        parts.append("Scale and market position supported by a large-cap market capitalisation")
    elif bucket == "mid":
        parts.append("Established mid-cap franchise with room to scale")
    elif bucket == "small":
        parts.append("Niche or emerging small-cap positioning; execution and liquidity need monitoring")
    roe = _f(candidate.get("roe"))
    roce = _f(candidate.get("roce"))
    if roe is not None and roce is not None and roe >= 15 and roce >= 15:
        parts.append(f"high returns on capital (ROE {roe:.1f}%, ROCE {roce:.1f}%)")
    elif roe is not None and roe < 10:
        parts.append("returns on equity are below the 15% quality preference and need improvement")
    margin = _f(candidate.get("operating_margin"))
    if margin is not None:
        parts.append(f"operating margin {margin:.1f}%")
    score = _f(candidate.get("score"))
    if score is not None:
        parts.append(f"fundamental screen score {score:.1f}/100")
    return "; ".join(parts[:4]) + "." if parts else "Advantage not assessed from available data; review annual report and competitive disclosures."


def _future_opportunities(candidate: dict, theme: dict) -> str:
    drivers = "; ".join((theme.get("growth_drivers") or [])[:2])
    rev = _f(candidate.get("revenue_growth_3y"))
    profit = _f(candidate.get("profit_growth_3y"))
    actual = []
    if rev is not None:
        actual.append(f"revenue 3Y CAGR {rev:.1f}%")
    if profit is not None:
        actual.append(f"profit 3Y CAGR {profit:.1f}%")
    growth_text = (" Observed provider growth: " + ", ".join(actual) + ".") if actual else " Provider growth metrics are unavailable."
    return f"Theme opportunities: {drivers or 'long-term domestic demand and execution.'}{growth_text}"


def _key_risks(candidate: dict, theme: dict) -> list[str]:
    risks = [str(item) for item in (candidate.get("key_risks") or []) if item]
    if candidate.get("symbol_status") not in (None, "ok"):
        risks.append(f"Symbol status: {candidate.get('symbol_status')}")
    for risk in (theme.get("risks") or [])[:2]:
        if risk not in risks:
            risks.append(risk)
    return risks[:5]


def _llm_industry_commentary(industries: list[dict]) -> dict[str, dict]:
    """Optional LLM refinement for industry outlook; deterministic scores remain authoritative."""
    if settings.llm_provider in {"none", "disabled", ""} and settings.llm_primary_provider in {"none", "disabled", ""}:
        return {}
    chain = settings.llm_provider_chain()
    if not any(settings.provider_key(provider) for provider in chain):
        return {}
    prompt = (
        "Evaluate these Indian-market long-term industries using only the supplied structured factors. "
        "Return strict JSON object keyed by industry id with fields outlook (Positive/Neutral/Negative) "
        "and ai_rationale (1-2 sentences, no invented numbers). Industries:\n"
        + json.dumps([
            {
                "id": item.get("id"), "name": item.get("name"),
                "evaluation_factors": item.get("evaluation_factors"),
                "policy_drivers": item.get("policy_drivers"),
                "growth_drivers": item.get("growth_drivers"),
                "risks": item.get("risks"),
            }
            for item in industries
        ], ensure_ascii=False)
    )
    result = generate(
        "You are a cautious Indian equity research assistant. Evaluate industries, never invent facts, "
        "and return only valid JSON.",
        prompt,
    )
    if result is None or not result.text:
        return {}
    text = result.text.strip()
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return {}
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError:
        return {}
    output = {}
    for item in industries:
        entry = parsed.get(item.get("id"))
        if isinstance(entry, dict):
            output[item["id"]] = {
                "outlook": entry.get("outlook") if entry.get("outlook") in {"Positive", "Neutral", "Negative"} else item.get("outlook"),
                "ai_rationale": str(entry.get("ai_rationale") or "").strip()[:600],
                "provider": f"{result.provider}:{result.model}",
            }
    return output


def _load_cache(force: bool) -> dict | None:
    if force:
        return None
    with _LOCK:
        if _MEMORY["result"] and time.time() - _MEMORY["at"] <= settings.long_term_industry_cache_seconds:
            return _MEMORY["result"]
    path = CACHE_PATH
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        generated = datetime.fromisoformat(data.get("generated_at", ""))
        if generated.tzinfo is None:
            generated = generated.replace(tzinfo=timezone.utc)
        if (datetime.now(timezone.utc) - generated).total_seconds() <= settings.long_term_industry_cache_seconds:
            with _LOCK:
                _MEMORY.update({"result": data, "at": time.time()})
            return data
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    return None


def _save_cache(result: dict) -> None:
    with _LOCK:
        _MEMORY.update({"result": result, "at": time.time()})
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    except OSError:
        pass


def build_industry_outlook(force: bool = False) -> dict:
    cached = _load_cache(force)
    if cached is not None:
        return cached
    raw = load_industries()
    industries = [item for item in (raw.get("industries") or []) if isinstance(item, dict)]
    if not industries:
        return {
            "generated_at": _now(),
            "as_of": iso(),
            "industries": [],
            "industry_count": 0,
            "company_count": 0,
            "methodology": raw.get("methodology", ""),
            "data_status": {"notes": ["The long-term industry universe file is missing or empty."]},
            "analysis_disclosure": ANALYSIS_DISCLOSURE,
            "disclaimer": DISCLAIMER,
        }
    unique_entries: dict[tuple[str, str], dict] = {}
    for theme in industries:
        for entry in theme.get("symbols") or []:
            symbol = str(entry.get("symbol") or "").strip().upper()
            if not symbol:
                continue
            exchange = str(entry.get("exchange") or "NSE").upper()
            unique_entries.setdefault((symbol, exchange), {
                "symbol": symbol,
                "exchange": exchange,
                "sector": entry.get("sector"),
                "industry": entry.get("industry"),
            })
    timeout_seconds = max(10, int(settings.long_term_industry_timeout_seconds))
    candidates_by_key: dict[tuple[str, str], dict] = {}
    timed_out = False
    with _BUILD_LOCK:
        workers = max(1, min(settings.long_term_industry_max_workers, len(unique_entries)))
        pool = ThreadPoolExecutor(max_workers=workers)
        futures = {
            pool.submit(_fetch_company, entry): key
            for key, entry in unique_entries.items()
        }
        try:
            for future in as_completed(futures, timeout=timeout_seconds):
                key = futures[future]
                try:
                    candidates_by_key[key] = future.result()
                except Exception as exc:  # noqa: BLE001
                    candidates_by_key[key] = {
                        "symbol": key[0], "company_name": key[0], "exchange": key[1],
                        "eligible": False, "issues": [f"Could not score: {str(exc)[:160]}"],
                        "score": None, "data_coverage_pct": 0,
                    }
        except FuturesTimeoutError:
            timed_out = True
        finally:
            for future in futures:
                if not future.done():
                    future.cancel()
            pool.shutdown(wait=False, cancel_futures=True)

    llm_commentary = _llm_industry_commentary(industries) if not timed_out else {}
    scored_themes = []
    for theme in industries:
        factors = theme.get("evaluation_factors") or {}
        score = _industry_score(factors)
        theme_copy = {**theme, "selection_score": score}
        scored_themes.append(theme_copy)
    scored_themes.sort(key=lambda item: item.get("selection_score") or 0, reverse=True)
    selected_themes = scored_themes[:6]
    output_industries = []
    verified_total = 0
    unavailable_total = 0
    for rank, theme in enumerate(selected_themes, start=1):
        companies = []
        for entry in theme.get("symbols") or []:
            symbol = str(entry.get("symbol") or "").strip().upper()
            exchange = str(entry.get("exchange") or "NSE").upper()
            candidate = candidates_by_key.get((symbol, exchange))
            if not candidate:
                continue
            outlook, outlook_note = _outlook(candidate)
            is_verified = bool(candidate.get("eligible"))
            verified_total += 1 if is_verified else 0
            unavailable_total += 0 if is_verified else 1
            companies.append({
                "symbol": candidate.get("symbol") or symbol,
                "exchange": exchange,
                "company_name": candidate.get("company_name") or symbol,
                "market_cap_crore": candidate.get("market_cap_crore"),
                "cap_classification": candidate.get("category"),
                "current_price": candidate.get("price"),
                "sector": candidate.get("sector") or entry.get("sector"),
                "industry": entry.get("industry") or candidate.get("industry_label"),
                "business_overview": _business_overview(candidate, theme, entry),
                "revenue_growth": candidate.get("revenue_growth_3y"),
                "ebitda_growth": candidate.get("ebitda_growth_pct"),
                "roe": candidate.get("roe"),
                "roce": candidate.get("roce"),
                "debt_to_equity": candidate.get("debt_to_equity"),
                "profitability_financial_strength": _financial_strength(candidate),
                "competitive_advantage": _competitive_advantage(candidate),
                "future_growth_opportunities": _future_opportunities(candidate, theme),
                "key_business_risks": _key_risks(candidate, theme),
                "long_term_outlook": outlook,
                "outlook_note": outlook_note,
                "fundamental_score": candidate.get("score"),
                "data_coverage_pct": candidate.get("data_coverage_pct", 0),
                "valuation_status": candidate.get("valuation_status"),
                "risk_level": candidate.get("risk_level"),
                "period": candidate.get("period"),
                "source": candidate.get("source"),
                "fundamentals_source": candidate.get("fundamentals_source"),
                "quote_source": candidate.get("quote_source"),
                "quote_as_of": candidate.get("quote_as_of"),
                "fundamentals_data_type": candidate.get("fundamentals_data_type"),
                "quote_data_type": candidate.get("quote_data_type"),
                "data_quality": candidate.get("data_quality"),
                "eligible": candidate.get("eligible"),
                "issues": candidate.get("issues") or [],
            })
        companies.sort(
            key=lambda item: (
                1 if item.get("eligible") else 0,
                item.get("fundamental_score") if item.get("fundamental_score") is not None else -1,
                _f(item.get("roe")) if _f(item.get("roe")) is not None else -999,
            ),
            reverse=True,
        )
        top_companies = companies[: settings.long_term_industry_top_companies]
        for company_rank, company in enumerate(top_companies, start=1):
            company["rank"] = company_rank
        commentary = llm_commentary.get(theme.get("id") or "") or {}
        output_industries.append({
            "id": theme.get("id"),
            "rank": rank,
            "name": theme.get("name"),
            "short_name": theme.get("short_name") or theme.get("name"),
            "description": theme.get("description"),
            "outlook": commentary.get("outlook") or theme.get("outlook") or "Positive",
            "evaluation_factors": theme.get("evaluation_factors") or {},
            "selection_score": theme.get("selection_score"),
            "policy_drivers": theme.get("policy_drivers") or [],
            "growth_drivers": theme.get("growth_drivers") or [],
            "risks": theme.get("risks") or [],
            "ai_rationale": commentary.get("ai_rationale"),
            "analysis_provider": commentary.get("provider") or "Deterministic rule-based evaluation",
            "companies": top_companies,
            "company_count": len(top_companies),
        })
    result = {
        "generated_at": _now(),
        "as_of": iso(),
        "last_updated_date": _now()[:10],
        "industry_count": len(output_industries),
        "company_count": sum(item["company_count"] for item in output_industries),
        "industries": output_industries,
        "methodology": raw.get("methodology", ""),
        "analysis_disclosure": ANALYSIS_DISCLOSURE,
        "data_status": {
            "financial_provider": settings.fundamentals_provider,
            "market_provider": settings.market_provider,
            "verified_companies": verified_total,
            "unavailable_or_partial_companies": unavailable_total,
            "timed_out": timed_out,
            "timeout_seconds": timeout_seconds,
            "notes": [
                "Industry evaluation uses transparent five-factor scores: policy support, demand runway, technology adoption, infrastructure/domestic opportunity and global opportunity.",
                "Company ranking uses provider fundamentals and labelled market data: growth, returns on capital, leverage, cash flow, valuation and risk; market capitalisation alone is not used.",
                "Industry themes are contextual interpretations; a promising industry does not automatically make every company a positive investment.",
                "Data is cached and refreshed periodically; use Refresh to re-evaluate using the latest available provider data.",
                *(
                    [f"Build completed {len(candidates_by_key)} of {len(unique_entries)} symbols within the {timeout_seconds}s time budget; refresh again to complete."]
                    if timed_out else []
                ),
            ],
        },
        "disclaimer": DISCLAIMER,
    }
    if not timed_out:
        _save_cache(result)
    return result