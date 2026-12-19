"""Consolidated financial health, net worth, ratios, allocation and planning.

This service combines the existing equity portfolio with mutual funds, other
assets, pension schemes and loans. It never executes trades and does not
double-count assets recorded in more than one module.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from datetime import datetime, timezone

from ..agents.llm import DISCLAIMER as LLM_DISCLAIMER
from ..agents.llm import generate
from ..config import DISCLAIMER, settings
from .assets import asset_summary
from .finance_math import future_value_lumpsum, future_value_sip, safe_json_load
from .fundamentals import cached_dividend_yield
from .insurance import insurance_summary
from .loans import loan_summary
from .mutual_funds import DEBT_CATEGORIES, EQUITY_CATEGORIES, portfolio_summary
from .portfolio import value_holdings
from .symbol_mapping import apply_equity_mappings_to_holdings, get_equity_mapping_dict
from .properties import property_summary
from .retirement import _age_guidance, build_retirement_plan, get_retirement_profile
from .risk import assess
from .ulip import ulip_summary

ASSET_GROUPS = {
    "Conservative": {"equity": 25, "debt": 30, "retirement": 25, "liquid": 10, "real_estate": 5, "other": 5},
    "Moderate": {"equity": 40, "debt": 25, "retirement": 22, "liquid": 6, "real_estate": 4, "other": 3},
    "Moderately Aggressive": {"equity": 52, "debt": 18, "retirement": 20, "liquid": 5, "real_estate": 3, "other": 2},
    "Aggressive": {"equity": 62, "debt": 14, "retirement": 17, "liquid": 4, "real_estate": 2, "other": 1},
}

HEALTH_DISCLAIMER = (
    "This financial health assessment is educational decision support based on values you supplied and "
    "guideline ranges from established financial-planning practice. Reference ranges are not regulatory "
    "limits. It is not personalised investment, tax or legal advice and it does not guarantee outcomes. "
    "Verify every figure with primary records and consult a SEBI-registered adviser and a tax professional."
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _f(value) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def format_inr(value: float | None) -> str:
    amount = int(round(float(value or 0)))
    sign = "-" if amount < 0 else ""
    digits = str(abs(amount))
    if len(digits) <= 3:
        grouped = digits
    else:
        last_three = digits[-3:]
        rest = digits[:-3]
        parts: list[str] = []
        while len(rest) > 2:
            parts.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.insert(0, rest)
        grouped = ",".join(parts + [last_three])
    return f"{sign}₹{grouped}"


def _estimate_stock_dividend_income(items: list[dict]) -> dict:
    default_yield = float(settings.equity_dividend_yield_default_pct or 0.0)
    total_market_value = 0.0
    covered_market_value = 0.0
    covered_annual_dividend = 0.0
    fallback_annual_dividend = 0.0
    priced_holdings = 0
    covered_holdings = 0
    for item in items or []:
        symbol = str(item.get("symbol") or "").strip().upper()
        exchange = str(item.get("exchange") or "NSE").strip().upper()
        market_value = _f(item.get("market_value"))
        if not symbol or symbol in {"NSE", "BSE"} or market_value <= 0:
            continue
        total_market_value += market_value
        priced_holdings += 1
        info = cached_dividend_yield(symbol, exchange) or {}
        yield_pct = info.get("dividend_yield_pct")
        if yield_pct is not None:
            covered_market_value += market_value
            covered_holdings += 1
            covered_annual_dividend += market_value * float(yield_pct) / 100
        else:
            fallback_annual_dividend += market_value * default_yield / 100
    estimated_annual = round(covered_annual_dividend + fallback_annual_dividend, 2)
    estimated_monthly = round(estimated_annual / 12, 2) if estimated_annual else 0.0
    return {
        "estimated_annual_dividend": estimated_annual,
        "estimated_monthly_dividend": estimated_monthly,
        "estimated_dividend_yield_pct": (
            round(estimated_annual / total_market_value * 100, 2)
            if total_market_value > 0 else 0.0
        ),
        "dividend_yield_coverage_pct": (
            round(covered_market_value / total_market_value * 100, 2)
            if total_market_value > 0 else 0.0
        ),
        "dividend_covered_holdings": covered_holdings,
        "dividend_priced_holdings": priced_holdings,
        "dividend_default_yield_pct": default_yield,
        "dividend_note": (
            "Rough estimate: market value x cached dividend yield where available, "
            f"with a {default_yield:.2f}% p.a. fallback for uncovered holdings. "
            "Dividends are not guaranteed and depend on company declarations."
        ),
    }


def _recommendation_clause(rec: dict) -> str:
    existing = str(rec.get("existing_investment") or "your plan").lower()
    action = str(rec.get("action") or "review").lower()
    current = rec.get("current_allocation")
    target = rec.get("recommended_allocation")
    if current and target:
        return f"{action} {existing} (currently {current}, target {target})"
    return f"{action} {existing}"


_ALLOCATION_ANALYSIS_CACHE: dict[str, tuple[float, dict]] = {}
ALLOCATION_ANALYSIS_TTL_SECONDS = 3600


def _status_tone_for_drift(
    current: float, target: float, group: str, emergency_months: float | None = None
) -> str:
    drift = current - target
    if group == "real_estate" and current > 50:
        return "Rebalance needed"
    if group == "liquid" and emergency_months is not None and emergency_months < 3:
        return "Rebalance needed"
    if abs(drift) > 10:
        return "Rebalance needed"
    if group == "liquid" and emergency_months is not None and emergency_months < 6:
        return "Review"
    if abs(drift) > 5:
        return "Review"
    return "On track"


def _adjustment_text(status: str, drift: float) -> str:
    if status == "On track":
        return "No proportion change is needed."
    if drift > 0:
        return f"Consider reducing this allocation by about {abs(drift):.1f} percentage points."
    if drift < 0:
        return f"Consider increasing this allocation by about {abs(drift):.1f} percentage points."
    return "Monitor this allocation closely."


def _parse_llm_json_object(text: str) -> dict | None:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        import re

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
    return parsed if isinstance(parsed, dict) else None


def _refine_allocation_with_llm(analysis: dict, context: dict) -> dict:
    cache_key = hashlib.sha256(
        json.dumps(context, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    now = time.time()
    cached = _ALLOCATION_ANALYSIS_CACHE.get(cache_key)
    if cached and now - cached[0] < ALLOCATION_ANALYSIS_TTL_SECONDS:
        return cached[1]

    system_prompt = (
        "You are an agentic financial-planning analyst reviewing an Indian investor's asset allocation "
        "against risk-profile target percentages and common industry prudence guidelines. Use ONLY the "
        "supplied JSON; never invent figures. Return ONLY valid JSON with keys: "
        '{"opinion": "one concise sentence with the common opinion", '
        '"bullets": [{"asset_class": "same asset_class as input", "status": "same status as input", '
        '"commentary": "one concise sentence using supplied proportions and stating whether/how much to adjust"}]}. '
        "Preserve the exact bullet count, order, asset_class, status and numeric values. When status is "
        "'Review' or 'Rebalance needed', explicitly state the approximate percentage-point adjustment. "
        "Mention mutual funds, fixed deposits, non-movable real estate, liquidity/emergency cover, "
        "retirement and gold/other alternatives where relevant. Keep language plain, educational and concise."
    )
    prompt = (
        "ALLOCATION_CONTEXT (JSON):\n"
        + json.dumps(context, default=str)[:9000]
        + "\n\nReturn the JSON object now."
    )
    result = generate(system_prompt, prompt)
    if result is None:
        return {
            **analysis,
            "used_llm": False,
            "provider": "deterministic",
            "llm_error": "No LLM provider is configured.",
        }
    if not result.text:
        return {
            **analysis,
            "used_llm": False,
            "provider": "deterministic",
            "llm_error": result.error or "LLM call failed.",
        }
    parsed = _parse_llm_json_object(result.text)
    if not parsed or not isinstance(parsed.get("bullets"), list):
        return {
            **analysis,
            "used_llm": False,
            "provider": "deterministic",
            "llm_error": "LLM response could not be parsed as JSON bullets.",
        }
    llm_bullets = parsed.get("bullets") or []
    if len(llm_bullets) != len(analysis["bullets"]):
        return {
            **analysis,
            "used_llm": False,
            "provider": "deterministic",
            "llm_error": "LLM response returned a different number of allocation bullets.",
        }
    merged_bullets = []
    for base_bullet, llm_bullet in zip(analysis["bullets"], llm_bullets):
        commentary = base_bullet["commentary"]
        if isinstance(llm_bullet, dict) and isinstance(llm_bullet.get("commentary"), str):
            candidate = llm_bullet["commentary"].strip()
            if candidate:
                commentary = candidate[:600]
        merged_bullets.append({**base_bullet, "commentary": commentary})
    opinion = analysis["opinion"]
    if isinstance(parsed.get("opinion"), str) and parsed["opinion"].strip():
        opinion = parsed["opinion"].strip()[:500]
    refined = {
        **analysis,
        "bullets": merged_bullets,
        "opinion": opinion,
        "used_llm": True,
        "provider": f"{result.provider}:{result.model}",
        "llm_error": None,
    }
    _ALLOCATION_ANALYSIS_CACHE[cache_key] = (now, refined)
    if len(_ALLOCATION_ANALYSIS_CACHE) > 128:
        oldest = sorted(_ALLOCATION_ANALYSIS_CACHE.items(), key=lambda item: item[1][0])[:32]
        for key, _ in oldest:
            _ALLOCATION_ANALYSIS_CACHE.pop(key, None)
    return refined


def _build_allocation_analysis(health: dict) -> dict:
    nw = health.get("net_worth") or {}
    total_assets = float(nw.get("total_assets") or 0.0)
    allocation = health.get("allocation") or {}
    comparison = {
        str(row.get("group")): row for row in (allocation.get("comparison") or [])
    }
    targets = (allocation.get("target") or {}).get("targets") or {}
    risk_category = (health.get("investor") or {}).get("risk_category") or "Moderate"
    asset_breakdown = health.get("asset_breakdown") or {}
    detailed = {
        str(item.get("name")): float(item.get("value") or 0.0)
        for item in (allocation.get("detailed") or [])
    }
    ratios = health.get("ratios") or []
    emergency_ratio = next((r for r in ratios if r.get("key") == "emergency_fund"), None)
    emergency_months = emergency_ratio.get("value") if emergency_ratio else None

    def pct_of_assets(value: float) -> float:
        return round(value / total_assets * 100, 2) if total_assets > 0 else 0.0

    def row_for(group: str) -> tuple[float, float, float]:
        row = comparison.get(group) or {}
        current = round(float(row.get("current_pct") or 0.0), 2)
        target = round(float(row.get("target_pct") or targets.get(group) or 0.0), 2)
        drift = round(float(row.get("drift_pct") if row.get("drift_pct") is not None else current - target), 1)
        return current, target, drift

    bullets: list[dict] = []

    def add_bullet(
        asset_class: str,
        group: str,
        commentary_builder,
        *,
        status_override: str | None = None,
        current_override: float | None = None,
        target_override: float | None = None,
        drift_override: float | None = None,
    ) -> None:
        current, target, drift = row_for(group)
        if current_override is not None:
            current = current_override
        if target_override is not None:
            target = target_override
        if drift_override is not None:
            drift = drift_override
        status = status_override or _status_tone_for_drift(
            current, target, group, emergency_months
        )
        if total_assets <= 0:
            status = "Review"
        base = {
            "asset_class": asset_class,
            "current_pct": round(current, 2),
            "target_pct": round(target, 2),
            "drift_pct": round(drift, 1),
            "status": status,
        }
        base["commentary"] = commentary_builder(current, target, drift, status)
        bullets.append(base)

    # 1. Equity & mutual funds.
    def equity_commentary(current, target, drift, status):
        if total_assets <= 0:
            return "No assets are recorded yet; add equity, mutual funds and other holdings to assess this proportion."
        equity_mf_pct = pct_of_assets(detailed.get("Equity mutual funds", 0.0))
        hybrid_mf_pct = pct_of_assets(detailed.get("Hybrid mutual funds", 0.0))
        total_mf = (
            detailed.get("Equity mutual funds", 0.0)
            + detailed.get("Hybrid mutual funds", 0.0)
            + detailed.get("Debt / liquid mutual funds", 0.0)
        )
        return (
            f"Equity-oriented assets are {current:.1f}% of total assets (direct equity "
            f"{pct_of_assets(asset_breakdown.get('equity', 0.0)):.1f}%; equity/hybrid mutual funds "
            f"{equity_mf_pct + hybrid_mf_pct:.1f}%; all mutual funds {pct_of_assets(total_mf):.1f}%) "
            f"against the {risk_category} guideline target of {target:.1f}%. "
            f"{_adjustment_text(status, drift)}"
        )

    add_bullet("Equity & mutual funds", "equity", equity_commentary)

    # 2. Debt & fixed deposits.
    def debt_commentary(current, target, drift, status):
        fd_pct = pct_of_assets(asset_breakdown.get("fixed_deposits", 0.0))
        return (
            f"Debt and fixed-income assets are {current:.1f}% of total assets against a {target:.1f}% "
            f"target, with fixed deposits alone at {fd_pct:.1f}% of assets. {_adjustment_text(status, drift)}"
        )

    add_bullet("Debt & fixed deposits", "debt", debt_commentary)

    # 3. Non-movable real estate.
    def real_estate_commentary(current, target, drift, status):
        return (
            f"Non-movable real-estate assets are {current:.1f}% of total assets versus a {target:.1f}% "
            f"target; industry prudence generally prefers keeping property at or below 50% of assets. "
            f"{_adjustment_text(status, drift)}"
        )

    add_bullet("Non-movable assets (real estate)", "real_estate", real_estate_commentary)

    # 4. Liquid assets & emergency fund.
    def liquid_commentary(current, target, drift, status):
        emergency_text = (
            f"{float(emergency_months):.1f} months of expenses"
            if emergency_months is not None else "an unavailable number of months of expenses"
        )
        extra = ""
        if emergency_months is not None and emergency_months < 6:
            extra = " Build liquid reserves toward the 6-month emergency-fund guideline."
        return (
            f"Liquid assets are {current:.1f}% of total assets against a {target:.1f}% target and cover "
            f"{emergency_text} versus the 6-month guideline. {_adjustment_text(status, drift)}{extra}"
        )

    add_bullet("Liquid assets & emergency fund", "liquid", liquid_commentary)

    # 5. Retirement / pension assets.
    def retirement_commentary(current, target, drift, status):
        return (
            f"Retirement and pension-linked assets are {current:.1f}% of total assets versus a "
            f"{target:.1f}% target. {_adjustment_text(status, drift)}"
        )

    add_bullet("Retirement & pension assets", "retirement", retirement_commentary)

    # 6. Gold & other alternatives.
    def other_commentary(current, target, drift, status):
        gold_value = float(asset_breakdown.get("gold", 0.0) or 0.0)
        gold_pct = pct_of_assets(gold_value)
        return (
            f"Gold is recorded separately at {format_inr(gold_value)} ({gold_pct:.1f}% of total assets), "
            f"and total gold, ULIP and other alternative holdings are {current:.1f}% versus a {target:.1f}% "
            f"target. {_adjustment_text(status, drift)}"
        )

    add_bullet("Gold & other alternatives", "other", other_commentary)

    needs_attention = [b for b in bullets if b["status"] != "On track"]
    if total_assets <= 0:
        opinion = (
            "No meaningful asset allocation is recorded yet; add your holdings so the mix can be compared "
            "with risk-profile and industry guideline proportions."
        )
    elif needs_attention:
        parts = [
            f"{b['asset_class'].lower()} {b['status'].lower()} "
            f"({b['current_pct']:.1f}% vs {b['target_pct']:.1f}% target, {b['drift_pct']:+.1f} pp)"
            for b in needs_attention
        ]
        opinion = (
            f"Overall, the asset mix is not yet fully aligned with the {risk_category} guideline: "
            + "; ".join(parts) + "."
        )
    else:
        opinion = (
            f"Overall, the asset proportions are broadly aligned with the {risk_category} guideline; "
            "continue periodic rebalancing as goals and market values change."
        )

    analysis = {
        "opinion": opinion,
        "bullets": bullets,
        "used_llm": False,
        "provider": "deterministic",
        "llm_error": None,
    }
    context = {
        "risk_category": risk_category,
        "total_assets": round(total_assets, 2),
        "target_allocation_pct": targets,
        "industry_guidelines": {
            "real_estate_cap_pct": 50,
            "emergency_fund_months": 6,
            "single_stock_cap_pct": 25,
        },
        "monthly_income": nw.get("monthly_income"),
        "spouse_monthly_income": nw.get("spouse_monthly_income"),
        "estimated_monthly_dividend": nw.get("estimated_monthly_dividend"),
        "gold_value": asset_breakdown.get("gold", 0.0),
        "bullets": bullets,
        "deterministic_opinion": opinion,
    }
    return _refine_allocation_with_llm(analysis, context)


def _build_executive_summary(health: dict) -> dict:
    nw = health.get("net_worth") or {}
    total_assets = float(nw.get("total_assets") or 0.0)
    liabilities = float(nw.get("total_liabilities") or 0.0)
    net_worth = float(nw.get("net_worth") or 0.0)
    financial_assets = float(nw.get("financial_assets") or 0.0)
    non_financial_assets = float(nw.get("non_financial_assets") or 0.0)
    if total_assets == 0 and liabilities == 0:
        s1 = (
            "No assets or liabilities are recorded yet, so the net worth position is currently ₹0 "
            "and this assessment is based on incomplete data."
        )
    else:
        s1 = (
            f"Your recorded total assets are {format_inr(total_assets)} against liabilities of "
            f"{format_inr(liabilities)}, giving a net worth of {format_inr(net_worth)}, split into "
            f"financial assets of {format_inr(financial_assets)} and non-financial assets of "
            f"{format_inr(non_financial_assets)}."
        )

    detailed = [
        item for item in (health.get("allocation", {}).get("detailed") or [])
        if (item.get("value") or 0) > 0
    ]
    detailed.sort(key=lambda item: item.get("value") or 0, reverse=True)
    gold_value = float((health.get("asset_breakdown") or {}).get("gold") or 0.0)
    gold_weight = round(gold_value / total_assets * 100, 2) if total_assets > 0 else 0.0
    non_gold_detailed = [
        item for item in detailed
        if str(item.get("name") or "").strip().lower() != "gold"
    ]
    if non_gold_detailed:
        top = non_gold_detailed[:2]
        parts = [
            f"{str(item.get('name') or 'asset').lower()} at {format_inr(item.get('value'))} "
            f"({float(item.get('weight_pct') or 0):.1f}%)"
            for item in top
        ]
        mix = (
            f"The asset mix is concentrated in {parts[0]}."
            if len(parts) == 1 else
            f"The largest asset components are {parts[0]} and {parts[1]}."
        )
        concentration = (health.get("equity") or {}).get("concentration") or {}
        top_stock = concentration.get("top_holding_pct")
        if concentration.get("holdings_count") and top_stock is not None:
            mix = mix[:-1] + f", with single-stock concentration at {float(top_stock):.1f}%."
        insurance_inv = (health.get("asset_breakdown") or {}).get("insurance_investments") or 0.0
        if insurance_inv > 0:
            mix = mix[:-1] + f", including insurance investment policies valued at {format_inr(insurance_inv)}."
        if gold_value > 0:
            mix = mix[:-1] + (
                f", while gold holdings are shown separately at {format_inr(gold_value)} "
                f"({gold_weight:.1f}% of total assets)."
            )
        s2 = mix
    elif gold_value > 0:
        s2 = (
            f"Gold holdings are shown separately at {format_inr(gold_value)} "
            f"({gold_weight:.1f}% of total assets)."
        )
    else:
        s2 = "No asset allocation components have been recorded yet."

    income = float(nw.get("monthly_income") or 0.0)
    expenses = float(nw.get("monthly_expenses") or 0.0)
    savings = float(nw.get("monthly_savings") or 0.0)
    emi = float(nw.get("monthly_emi") or 0.0)
    liquid_assets = float(nw.get("liquid_assets") or 0.0)
    ratios = health.get("ratios") or []
    emergency_ratio = next((r for r in ratios if r.get("key") == "emergency_fund"), None)
    emergency_months = emergency_ratio.get("value") if emergency_ratio else None
    own_income = float(nw.get("own_monthly_income") or 0.0)
    spouse_income = float(nw.get("spouse_monthly_income") or 0.0)
    monthly_dividend = float(nw.get("estimated_monthly_dividend") or 0.0)
    annual_dividend = float(nw.get("estimated_annual_dividend") or 0.0)
    dividend_yield = float(nw.get("estimated_dividend_yield_pct") or 0.0)
    if income > 0 or expenses > 0:
        income_label = f"monthly household income of {format_inr(income)}"
        breakdown = []
        if own_income > 0:
            breakdown.append(f"own income {format_inr(own_income)}")
        if spouse_income > 0:
            breakdown.append(f"spouse income {format_inr(spouse_income)}")
        if monthly_dividend > 0:
            breakdown.append(
                f"rough equity dividends of {format_inr(monthly_dividend)} per month "
                f"({format_inr(annual_dividend)} annual at about {dividend_yield:.2f}% per year)"
            )
        if breakdown:
            income_label += " (" + "; ".join(breakdown) + ")"
        s3_parts = [
            income_label,
            f"expenses of {format_inr(expenses)}",
            f"monthly savings of {format_inr(savings)}",
        ]
        if emi > 0:
            s3_parts.append(f"monthly EMI commitments of {format_inr(emi)}")
        s3 = "Your cash flow shows " + ", ".join(s3_parts) + "."
        if emergency_months is not None:
            s3 = s3[:-1] + (
                f", while liquid assets of {format_inr(liquid_assets)} cover "
                f"{float(emergency_months):.1f} months of expenses."
            )
        else:
            s3 = s3[:-1] + f", with liquid assets of {format_inr(liquid_assets)}."
    else:
        s3 = (
            f"Monthly income and expenses are not fully recorded yet; cash-flow and savings ratios "
            f"remain incomplete despite liquid assets of {format_inr(liquid_assets)}."
        )

    score = health.get("health_score")
    grade = health.get("health_grade") or "Unavailable"
    strong = [r["label"] for r in ratios if r.get("assessment") == "Healthy"][:2]
    weak = [r["label"] for r in ratios if r.get("assessment") in {"Needs Attention", "High Risk"}][:2]
    if score is not None:
        s4 = f"In our overall assessment, the financial health score is {float(score):.1f}/100 ({grade})"
    else:
        s4 = "In our overall assessment, a health score is unavailable because key inputs are incomplete"
    if strong:
        s4 += f", supported by healthy {', '.join(strong)}"
    if weak:
        s4 += f"; attention is needed on {', '.join(weak)}"
    s4 += "."

    retirement = health.get("retirement") or {}
    base = retirement.get("base_case")
    ret_inputs = retirement.get("inputs") or {}
    spouse_sensitivity = retirement.get("spouse_income") or {}
    spouse_monthly_at_retirement = float(
        ret_inputs.get("spouse_income_at_retirement_monthly")
        or spouse_sensitivity.get("monthly_income_at_retirement")
        or 0.0
    )
    spouse_continues = bool(ret_inputs.get("spouse_income_in_retirement"))
    spouse_configured = float(ret_inputs.get("spouse_monthly_income") or 0.0)
    spouse_duration_value = (
        ret_inputs.get("spouse_income_years_assumed")
        or spouse_sensitivity.get("duration_years")
        or ret_inputs.get("retirement_years")
    )
    spouse_duration_years = (
        int(spouse_duration_value)
        if spouse_continues and spouse_monthly_at_retirement > 0 and spouse_duration_value
        else None
    )
    spouse_summary_clause = ""
    if spouse_continues and spouse_monthly_at_retirement > 0:
        if ret_inputs.get("spouse_income_duration_years"):
            duration_text = f"for {spouse_duration_years} year(s) after retirement"
        else:
            duration_text = "through the full plan horizon"
        spouse_summary_clause = (
            f" after including non-guaranteed spouse income of "
            f"{format_inr(spouse_monthly_at_retirement)} per month {duration_text}"
        )
        required_without = spouse_sensitivity.get("required_corpus_without_spouse_income")
        if required_without:
            spouse_summary_clause += (
                f" (without that income the moderate requirement would be {format_inr(required_without)})"
            )
    elif spouse_configured > 0:
        spouse_summary_clause = (
            f" while recorded spouse income of {format_inr(spouse_configured)} per month is excluded "
            "because it is not assumed to continue after retirement"
        )
    if base:
        gap = float(base.get("corpus_gap") or 0.0)
        retirement_clause = (
            f"the base case projects a corpus of {format_inr(base.get('projected_corpus'))} "
            f"against a requirement of {format_inr(base.get('required_corpus'))}, "
            f"leaving a gap of {format_inr(gap)}{spouse_summary_clause}"
        )
    else:
        retirement_clause = (
            "a retirement profile is not yet complete, so corpus readiness could not be projected"
        )
    insurance_totals = (health.get("insurance") or {}).get("totals") or {}
    health_cover = float(insurance_totals.get("total_health_sum_insured") or 0.0)
    life_cover = float(insurance_totals.get("total_life_sum_insured") or 0.0)
    annual_premium = float(insurance_totals.get("total_annual_premium") or 0.0)
    insurance_clause = (
        f"insurance records show health cover of {format_inr(health_cover)}, life cover of "
        f"{format_inr(life_cover)} and annual premiums of {format_inr(annual_premium)}"
        if (health.get("insurance") or {}).get("count") else
        "no health or life insurance policies are recorded yet"
    )
    risk_category = health.get("investor", {}).get("risk_category", "Incomplete")
    s5 = (
        f"On retirement readiness, {retirement_clause}; your risk profile is {risk_category}, "
        f"and {insurance_clause}."
    )
    overall_summary = " ".join([s1, s2, s3, s4, s5])

    raw_recs = health.get("recommendations") or []
    recs = []
    seen_targets = set()
    for rec in raw_recs:
        target_key = str(rec.get("existing_investment") or "").strip().lower()
        if target_key and target_key in seen_targets:
            continue
        if target_key:
            seen_targets.add(target_key)
        recs.append(rec)
    if recs:
        first = _recommendation_clause(recs[0])
        sentence1 = f"The top priority is to {first}."
    else:
        sentence1 = "The top priority is to record complete income, expenses, assets and liabilities so the assessment can guide decisions."
    if len(recs) >= 3:
        sentence2 = f"Next, {_recommendation_clause(recs[1])} and {_recommendation_clause(recs[2])}."
    elif len(recs) == 2:
        sentence2 = f"Next, {_recommendation_clause(recs[1])}."
    else:
        sentence2 = "Next, update the plan as income, expenses, holdings and goals change so the assessment stays current."
    if spouse_continues and spouse_monthly_at_retirement > 0:
        spouse_duration_text = (
            f"for {spouse_duration_years} year(s) after retirement"
            if ret_inputs.get("spouse_income_duration_years") else
            "through the plan horizon"
        )
        sentence3 = (
            f"Treat the spouse/partner income of {format_inr(spouse_monthly_at_retirement)} per month "
            f"{spouse_duration_text} as non-guaranteed, keep a contingency plan without it, use fresh "
            "contributions for rebalancing where possible, and verify insurance, tax and return "
            "assumptions against primary documents before acting."
        )
    else:
        sentence3 = (
            "Use fresh contributions for rebalancing where possible, and verify insurance, tax and "
            "return assumptions against primary documents before acting."
        )
    recommendation = " ".join([sentence1, sentence2, sentence3])
    allocation_analysis = _build_allocation_analysis(health)
    return {
        "overall_summary": overall_summary,
        "recommendation": recommendation,
        "summary_sentences": len([part for part in overall_summary.split(". ") if part]),
        "recommendation_sentences": len([part for part in recommendation.split(". ") if part]),
        "allocation_bullets": allocation_analysis["bullets"],
        "allocation_opinion": allocation_analysis["opinion"],
        "allocation_used_llm": allocation_analysis["used_llm"],
        "allocation_provider": allocation_analysis["provider"],
        "allocation_llm_error": allocation_analysis["llm_error"],
        "gold": {
            "value": round(gold_value, 2),
            "weight_pct": gold_weight,
        },
        "basis": (
            "Deterministic analysis of the recorded financial, asset, insurance and retirement data"
            + (f", refined by LLM {allocation_analysis['provider']}" if allocation_analysis["used_llm"] else "")
            + "."
        ),
    }


def _load_investor_profile(conn, user_id: str) -> tuple[dict | None, dict | None]:
    row = conn.execute("SELECT * FROM profiles WHERE user_id=?", (user_id,)).fetchone()
    if not row:
        return None, None
    data = dict(row)
    data["goals"] = safe_json_load(data.pop("goals_json", "[]"), [])
    data["risk_answers"] = safe_json_load(data.pop("risk_answers_json", "{}"), {})
    data.pop("risk_rationale_json", None)
    return data, assess(data)


def _wealth_risk_category(assessment: dict | None) -> str:
    if not assessment or assessment.get("risk_category") in {None, "Incomplete"}:
        return "Incomplete"
    base = assessment["risk_category"]
    overall = assessment.get("overall_score") or 0
    if base == "Conservative":
        return "Conservative"
    if base == "Moderate":
        return "Moderately Aggressive" if overall >= 55 else "Moderate"
    return "Aggressive"


def _target_allocation(
    risk_category: str,
    age: int | None,
    years_to_retirement: float | None,
    emergency_months: float | None,
    emi_to_income_pct: float | None,
    real_estate_pct: float | None,
) -> dict:
    base = dict(ASSET_GROUPS.get(risk_category, ASSET_GROUPS["Moderate"]))
    notes = []
    if risk_category == "Incomplete":
        notes.append("Risk profile is incomplete; the Moderate target is shown as a neutral placeholder.")
    if (age is not None and age >= 55) or (years_to_retirement is not None and years_to_retirement <= 7):
        shift = min(10, base["equity"])
        base["equity"] -= shift
        base["debt"] += shift // 2
        base["retirement"] += shift - shift // 2
        notes.append("Equity reduced for age/retirement horizon.")
    if emergency_months is not None and emergency_months < settings.emergency_fund_months_min:
        shift = min(5, base["equity"])
        base["equity"] -= shift
        base["liquid"] += shift
        notes.append("Liquid allocation increased because the emergency fund is below the guideline.")
    if emi_to_income_pct is not None and emi_to_income_pct > 40:
        shift = min(5, base["equity"])
        base["equity"] -= shift
        base["debt"] += shift
        notes.append("Equity reduced because EMI commitments exceed 40% of income.")
    if real_estate_pct is not None and real_estate_pct > 50:
        excess = max(0, base["real_estate"] - 10)
        base["real_estate"] -= excess
        base["liquid"] += excess // 2
        base["debt"] += excess - excess // 2
        notes.append("Real-estate target capped because property is over 50% of assets.")
    total = sum(base.values()) or 1
    normalized = {key: round(value / total * 100, 1) for key, value in base.items()}
    return {"targets": normalized, "notes": notes}


def _ratio(
    key: str,
    label: str,
    value: float | None,
    unit: str,
    reference: str,
    assessment: str,
    explanation: str,
    action: str,
) -> dict:
    return {
        "key": key,
        "label": label,
        "value": round(value, 2) if value is not None else None,
        "unit": unit,
        "reference_range": reference,
        "assessment": assessment,
        "explanation": explanation,
        "recommended_action": action,
    }


def _rate(healthy_condition, attention_condition) -> str:
    if healthy_condition:
        return "Healthy"
    if attention_condition:
        return "Needs Attention"
    return "High Risk"


def _recommendation(
    existing: str,
    current: str,
    recommended: str,
    action: str,
    reason: str,
    tax_impact: str,
    exit_charges: str,
    priority: str,
    timeframe: str,
) -> dict:
    return {
        "existing_investment": existing,
        "current_allocation": current,
        "recommended_allocation": recommended,
        "action": action,
        "reason": reason,
        "tax_impact": tax_impact,
        "exit_charges": exit_charges,
        "priority": priority,
        "timeframe": timeframe,
    }


def build_financial_health(conn, user_id: str) -> dict:
    investor_profile, assessment = _load_investor_profile(conn, user_id)
    risk_3 = assessment["risk_category"] if assessment else None
    risk_4 = _wealth_risk_category(assessment)

    raw_holdings = [dict(row) for row in conn.execute(
        "SELECT * FROM holdings WHERE user_id=? ORDER BY symbol", (user_id,)
    ).fetchall()]
    holdings = apply_equity_mappings_to_holdings(raw_holdings, get_equity_mapping_dict(conn, user_id))
    valued = value_holdings(holdings)
    equity_value = valued["summary"].get("total_market_value") or 0.0
    equity_invested = valued["summary"].get("total_invested") or 0.0
    equity_pnl = valued["summary"].get("unrealized_pnl") or 0.0
    dividend_estimate = _estimate_stock_dividend_income(valued.get("items") or [])
    estimated_monthly_dividend = float(dividend_estimate["estimated_monthly_dividend"])

    mf = portfolio_summary(conn, user_id, risk_3)
    assets = asset_summary(conn, user_id)
    insurance = insurance_summary(conn, user_id)
    ulip = ulip_summary(conn, user_id)
    properties = property_summary(conn, user_id)
    retirement_result = build_retirement_plan(conn, user_id)
    retirement_profile = retirement_result.get("profile")
    retirement_plan = retirement_result.get("plan")
    module_inputs = retirement_result.get("module_inputs") or {}
    pensions = retirement_result.get("pensions") or []

    asset_totals = assets["totals"]
    savings_value = asset_totals.get("savings", 0.0)
    fd_value = round(asset_totals.get("fd", 0.0) + asset_totals.get("online_fd", 0.0), 2)
    pf_value = asset_totals.get("provident_fund", 0.0)
    legacy_ulip_value = round(asset_totals.get("ulip", 0.0), 2)
    structured_ulip_value = round(
        ulip["summary"].get("total_current_value", 0.0) or 0.0, 2
    )
    ulip_value = round(legacy_ulip_value + structured_ulip_value, 2)
    raw_legacy_real_estate = round(asset_totals.get("real_estate", 0.0), 2)
    property_value = properties["totals"].get("attributable_current_value", 0.0)
    # Properties is the authoritative real-estate module. When it has records,
    # legacy real_estate rows in Other Assets are normally the same assets that
    # were migrated (or re-entered) there; counting both was doubling net worth.
    legacy_real_estate_value = raw_legacy_real_estate if properties["count"] == 0 else 0.0
    real_estate_value = round(legacy_real_estate_value + property_value, 2)
    assets_without_real_estate = round(
        asset_totals.get("total_current_value", 0.0) - raw_legacy_real_estate, 2
    )
    gold_value = round(asset_totals.get("gold", 0.0), 2)
    other_value = round(
        asset_totals.get("other", 0.0)
        + asset_totals.get("unlisted_shares", 0.0)
        + asset_totals.get("hospital_investment", 0.0)
        + asset_totals.get("commercial_investment", 0.0),
        2,
    )
    pension_value = module_inputs.get("pension_balance", 0.0)
    insurance_investment_value = round(
        insurance["totals"].get("total_current_value", 0.0), 2
    )

    # Monthly cash-flow inputs. Spouse/partner income is household income too,
    # and rough equity dividends are included and highlighted separately.
    own_monthly_income = 0.0
    spouse_monthly_income = 0.0
    if retirement_profile:
        own_monthly_income = _f(retirement_profile.get("monthly_income")) or 0.0
        spouse_monthly_income = _f(retirement_profile.get("spouse_monthly_income")) or 0.0
        monthly_expenses = _f(retirement_profile.get("monthly_expenses"))
        cashflow_source = "retirement_profile"
    elif investor_profile:
        own_monthly_income = _f(investor_profile.get("annual_income")) / 12
        monthly_expenses = max(0.0, own_monthly_income - _f(investor_profile.get("investable_surplus")) / 12)
        cashflow_source = "investor_profile_estimate"
    else:
        monthly_expenses = 0.0
        cashflow_source = "unavailable"
    monthly_income = round(
        own_monthly_income + spouse_monthly_income + estimated_monthly_dividend, 2
    )
    monthly_savings = round(monthly_income - monthly_expenses, 2)

    # Mutual fund category splits.
    equity_mf = 0.0
    debt_mf = 0.0
    liquid_mf = 0.0
    hybrid_mf = 0.0
    small_cap_mf = 0.0
    other_mf = 0.0
    for fund in mf.get("funds", []):
        value = fund.get("current_value") or 0.0
        category = fund.get("category")
        if category in EQUITY_CATEGORIES:
            equity_mf += value
            if category in {"Small Cap", "Mid Cap"}:
                small_cap_mf += value
        elif category == "Liquid":
            liquid_mf += value
        elif category in DEBT_CATEGORIES:
            debt_mf += value
        elif category == "Hybrid":
            hybrid_mf += value
        else:
            other_mf += value

    total_assets = round(
        equity_value + (mf["summary"].get("current_value") or 0.0)
        + assets_without_real_estate + structured_ulip_value + pension_value
        + insurance_investment_value + real_estate_value,
        2,
    )
    financial_assets = round(max(0.0, total_assets - real_estate_value), 2)
    non_financial_assets = round(real_estate_value, 2)
    liquid_assets = round(savings_value + fd_value + liquid_mf, 2)

    # Loans require monthly income and total assets for ratios.
    age = int(retirement_profile["current_age"]) if retirement_profile else (int(investor_profile["age"]) if investor_profile else None)
    retirement_age = int(retirement_profile["retirement_age"]) if retirement_profile else ((age + 25) if age else 60)
    years_to_retirement = max(0.0, retirement_age - age) if age else None
    loans = loan_summary(
        conn, user_id,
        monthly_income=monthly_income or None,
        total_assets=total_assets or None,
        years_to_retirement=years_to_retirement,
    )
    total_liabilities = round(loans["summary"].get("total_outstanding") or 0.0, 2)
    monthly_emi = round(loans["summary"].get("total_monthly_emi") or 0.0, 2)
    net_worth = round(total_assets - total_liabilities, 2)
    annual_income = monthly_income * 12

    # Emergency fund & financial ratios.
    emergency_months = round(liquid_assets / monthly_expenses, 2) if monthly_expenses > 0 else None
    emi_to_income = round(monthly_emi / monthly_income * 100, 2) if monthly_income > 0 else None
    equity_total = equity_value + equity_mf + hybrid_mf * 0.5
    debt_total = debt_mf + fd_value + hybrid_mf * 0.5
    current_group_values = {
        "equity": round(equity_total, 2),
        "debt": round(debt_total, 2),
        "retirement": round(pf_value + pension_value, 2),
        "liquid": round(savings_value + liquid_mf, 2),
        "real_estate": round(real_estate_value, 2),
        "other": round(ulip_value + other_value + other_mf + insurance_investment_value + gold_value, 2),
    }
    total_for_pct = total_assets or 1
    current_group_pct = {key: round(value / total_for_pct * 100, 2) for key, value in current_group_values.items()}
    target = _target_allocation(
        risk_4, age, years_to_retirement, emergency_months, emi_to_income,
        current_group_pct.get("real_estate"),
    )
    allocation_comparison = [
        {
            "group": group,
            "current_value": current_group_values[group],
            "current_pct": current_group_pct[group],
            "target_pct": target["targets"].get(group),
            "drift_pct": round(current_group_pct[group] - (target["targets"].get(group) or 0), 1),
        }
        for group in ("equity", "debt", "retirement", "liquid", "real_estate", "other")
    ]

    detailed_allocation = [
        {"name": "Direct equity", "value": round(equity_value, 2)},
        {"name": "Equity mutual funds", "value": round(equity_mf, 2)},
        {"name": "Hybrid mutual funds", "value": round(hybrid_mf, 2)},
        {"name": "Debt / liquid mutual funds", "value": round(debt_mf + liquid_mf, 2)},
        {"name": "Post Office & Online Platform FDs", "value": round(fd_value, 2)},
        {"name": "Bank savings", "value": round(savings_value, 2)},
        {"name": "Provident funds", "value": round(pf_value, 2)},
        {"name": "ULIPs", "value": round(ulip_value, 2)},
        {"name": "Insurance investments", "value": round(insurance_investment_value, 2)},
        {"name": "Gold", "value": round(gold_value, 2)},
        {"name": "NPS & pension", "value": round(pension_value, 2)},
        {"name": "Real estate", "value": round(real_estate_value, 2)},
        {"name": "Other assets", "value": round(other_value + other_mf, 2)},
    ]
    for row in detailed_allocation:
        row["weight_pct"] = round(row["value"] / total_for_pct * 100, 2) if total_assets else 0.0

    # Ratio calculations.
    net_worth_ratio = round(net_worth / annual_income, 2) if annual_income > 0 else None
    debt_to_asset = round(total_liabilities / total_assets * 100, 2) if total_assets > 0 else None
    debt_to_income = round(total_liabilities / annual_income, 2) if annual_income > 0 else None
    savings_ratio = round(monthly_savings / monthly_income * 100, 2) if monthly_income > 0 else None
    equity_to_debt = round(equity_total / debt_total, 2) if debt_total > 0 else None
    financial_asset_pct = round(financial_assets / total_assets * 100, 2) if total_assets > 0 else None
    retirement_adequacy = None
    if retirement_plan:
        base_case = retirement_plan.get("base_case") or {}
        required = base_case.get("required_corpus") or 0
        projected = base_case.get("projected_corpus") or 0
        retirement_adequacy = round(projected / required * 100, 2) if required > 0 else 100.0
    passive_income_monthly = 0.0
    if properties["count"]:
        passive_income_monthly += (
            properties["totals"].get("attributable_net_annual_rental_income") or 0
        ) / 12
    for asset in assets.get("assets", []):
        analytics = asset.get("analytics") or {}
        if asset["asset_type"] == "real_estate":
            if legacy_real_estate_value:
                passive_income_monthly += (analytics.get("net_annual_rental_income") or 0) / 12
        if asset["asset_type"] in {"fd", "online_fd"}:
            passive_income_monthly += (asset.get("current_value") or 0) * ((analytics.get("interest_rate") or 0) / 100) / 12
    passive_income_monthly += module_inputs.get("pension_income_guaranteed", 0.0) + module_inputs.get("pension_income_variable", 0.0)
    passive_income_monthly += estimated_monthly_dividend
    passive_income_monthly = round(passive_income_monthly, 2)
    passive_coverage = round(passive_income_monthly / monthly_expenses * 100, 2) if monthly_expenses > 0 else None

    ratios = [
        _ratio(
            "net_worth_ratio", "Net worth ratio", net_worth_ratio, "x annual income",
            ">= 3x (guideline)", _rate(net_worth_ratio is not None and net_worth_ratio >= 3, net_worth_ratio is not None and net_worth_ratio >= 1) if net_worth_ratio is not None else "Unavailable",
            "Net worth divided by annual income. Higher values indicate stronger accumulated wealth relative to earnings.",
            "Increase savings rate, reduce high-interest debt and avoid lifestyle inflation.",
        ),
        _ratio(
            "debt_to_asset", "Debt-to-asset ratio", debt_to_asset, "%",
            "<= 40%", _rate(debt_to_asset is not None and debt_to_asset <= 40, debt_to_asset is not None and debt_to_asset <= 60) if debt_to_asset is not None else "Unavailable",
            "Total liabilities as a share of total assets. Very high values increase financial fragility.",
            "Prioritise high-interest loans and avoid new borrowing; build liquid reserves.",
        ),
        _ratio(
            "debt_to_income", "Debt-to-income ratio", debt_to_income, "x annual income",
            "<= 1.0x", _rate(debt_to_income is not None and debt_to_income <= 1, debt_to_income is not None and debt_to_income <= 2) if debt_to_income is not None else "Unavailable",
            "Total outstanding debt relative to annual income.",
            "Redirect bonuses and surplus cash flow to debt reduction.",
        ),
        _ratio(
            "emi_to_income", "EMI-to-income ratio", emi_to_income, "%",
            "<= 30% healthy; > 40% high risk", _rate(emi_to_income is not None and emi_to_income <= 30, emi_to_income is not None and emi_to_income <= 40) if emi_to_income is not None else "Unavailable",
            "Monthly EMI commitments as a share of monthly income.",
            "Refinance or restructure expensive loans; avoid new EMIs until the ratio improves.",
        ),
        _ratio(
            "savings_ratio", "Savings ratio", savings_ratio, "%",
            ">= 20%", _rate(savings_ratio is not None and savings_ratio >= 20, savings_ratio is not None and savings_ratio >= 10) if savings_ratio is not None else "Unavailable",
            "Share of monthly income saved (income minus expenses).",
            "Automate SIPs and increase savings by 1-2 percentage points every year.",
        ),
        _ratio(
            "emergency_fund", "Emergency fund coverage", emergency_months, "months of expenses",
            ">= 6 months", _rate(emergency_months is not None and emergency_months >= 6, emergency_months is not None and emergency_months >= 3) if emergency_months is not None else "Unavailable",
            "Liquid assets (savings, FDs and liquid funds) divided by monthly expenses.",
            "Build a liquid emergency fund covering 6 months of essential expenses before taking more risk.",
        ),
        _ratio(
            "equity_to_debt", "Equity-to-debt ratio", equity_to_debt, "x",
            "0.7x - 2.0x (rough guide)", _rate(equity_to_debt is not None and 0.7 <= equity_to_debt <= 2.0, equity_to_debt is not None and 0.4 <= equity_to_debt <= 3.0) if equity_to_debt is not None else "Unavailable",
            "Growth assets divided by debt-oriented assets. The right level depends on age, risk capacity and goals.",
            "Rebalance gradually toward the target allocation rather than reacting to short-term market moves.",
        ),
        _ratio(
            "financial_asset_ratio", "Financial assets / total assets", financial_asset_pct, "%",
            ">= 50%", _rate(financial_asset_pct is not None and financial_asset_pct >= 50, financial_asset_pct is not None and financial_asset_pct >= 30) if financial_asset_pct is not None else "Unavailable",
            "Share of assets held in financial instruments versus real estate and other non-financial assets.",
            "Improve liquidity by directing fresh savings to financial assets; avoid over-concentration in property.",
        ),
        _ratio(
            "retirement_adequacy", "Retirement corpus adequacy", retirement_adequacy, "% of required corpus",
            ">= 100% in the base scenario", _rate(retirement_adequacy is not None and retirement_adequacy >= 100, retirement_adequacy is not None and retirement_adequacy >= 70) if retirement_adequacy is not None else "Unavailable",
            "Projected retirement corpus divided by the estimated corpus required to fund the retirement income gap.",
            "Increase monthly retirement contributions or moderate retirement expenses; review assumptions annually.",
        ),
        _ratio(
            "passive_income", "Monthly passive income coverage", passive_coverage, "% of monthly expenses",
            ">= 50% pre-retirement; 100% at retirement", _rate(passive_coverage is not None and passive_coverage >= 50, passive_coverage is not None and passive_coverage >= 20) if passive_coverage is not None else "Unavailable",
            "Estimated monthly rent, pension, FD interest and rough equity dividends divided by monthly expenses. Variable pension, rent and dividends are not guaranteed.",
            "Build stable income sources and keep 2-3 years of expenses liquid near retirement.",
        ),
    ]
    score_map = {"Healthy": 100.0, "Needs Attention": 60.0, "High Risk": 25.0}
    scored = [score_map[r["assessment"]] for r in ratios if r["assessment"] in score_map]
    health_score = round(sum(scored) / len(scored), 1) if scored else None
    health_grade = (
        "Strong" if health_score is not None and health_score >= 80
        else "Fair" if health_score is not None and health_score >= 60
        else "Needs Attention" if health_score is not None else "Unavailable"
    )

    # 5-year and 10-year wealth projections (moderate assumption: blended current target return).
    target_equity = (target["targets"].get("equity") or 0) / 100
    expected_return = round(target_equity * settings.equity_return_pct + (1 - target_equity) * settings.debt_return_pct, 2)
    monthly_investable = max(0.0, monthly_savings)
    projections = {
        "expected_return_pct": expected_return,
        "monthly_investment": monthly_investable,
        "current_financial_assets": financial_assets,
        "five_year": round(
            future_value_lumpsum(financial_assets, 5, expected_return)
            + future_value_sip(monthly_investable, 5, expected_return), 2
        ),
        "ten_year": round(
            future_value_lumpsum(financial_assets, 10, expected_return)
            + future_value_sip(monthly_investable, 10, expected_return), 2
        ),
        "assumptions": (
            f"Existing financial assets compound at {expected_return:.1f}% p.a.; monthly savings are invested "
            "at the start of each month. Real estate is excluded from this projection. Actual returns vary."
        ),
    }

    # Recommendations.
    recommendations: list[dict] = []
    concentration = valued.get("concentration") or {}
    if (concentration.get("top_holding_pct") or 0) > 25:
        recommendations.append(_recommendation(
            "Largest single stock", f"{concentration['top_holding_pct']:.1f}% of portfolio", "<= 15-25% per stock",
            "Reduce", "Single-stock concentration can dominate portfolio outcomes.",
            "Equity LTCG/STCG may apply; verify holding period.", "Not applicable to listed equity.",
            "High", "3 months",
        ))
    sectors = valued.get("allocation", {}).get("by_sector") or []
    if sectors and (sectors[0].get("weight_pct") or 0) > 40:
        recommendations.append(_recommendation(
            f"Sector: {sectors[0].get('sector')}", f"{sectors[0]['weight_pct']:.1f}% of portfolio", "<= 40% per sector",
            "Reduce", "Sector concentration increases sensitivity to a single industry cycle.",
            "Equity LTCG/STCG may apply; verify.", "Not applicable to listed equity.", "High", "3 months",
        ))
    if total_assets and small_cap_mf / total_assets * 100 > 20:
        recommendations.append(_recommendation(
            "Mid/small-cap mutual funds", f"{small_cap_mf / total_assets * 100:.1f}% of total assets", "<= 20% of total assets",
            "Reduce", "Mid/small-cap funds are more volatile and less liquid in stress periods.",
            "Equity gains may be taxed on redemption; verify holding period.", "Check scheme exit load before switching.", "High", "6 months",
        ))
    for fund in mf.get("funds", []):
        if fund.get("overlaps"):
            recommendations.append(_recommendation(
                f"Mutual fund: {fund['scheme_name']}", f"₹{(fund.get('current_value') or 0):,.0f}", "Consolidate duplicate exposure",
                "Review", "Moving " + "; ".join(fund.get("overlaps") or [])[:2],
                "Redemption may trigger capital-gains tax; verify.", f"Exit load: {fund.get('exit_load_pct') if fund.get('exit_load_pct') is not None else 'check scheme document'}.",
                "Medium", "6 months",
            ))
        if fund.get("expense_flag"):
            recommendations.append(_recommendation(
                f"Mutual fund: {fund['scheme_name']}", f"Expense ratio {fund.get('expense_ratio')}%", "Lower-cost plan or scheme",
                "Switch/Review", "Expense ratio exceeds the configured plan threshold and drags long-term returns.",
                "Switching may trigger capital-gains tax; verify.", "Check exit load before switching.", "Medium", "6 months",
            ))
        if fund.get("action") in {"Review", "Reduce exposure"} and not fund.get("expense_flag"):
            recommendations.append(_recommendation(
                f"Mutual fund: {fund['scheme_name']}", f"₹{(fund.get('current_value') or 0):,.0f}", "Review or reduce after evidence check",
                "Review", "; ".join(fund.get("rationale") or [])[:2],
                "Redemption may trigger capital-gains tax; verify.", "Check exit load; stopping a SIP is not the same as redeeming units.",
                "Medium", "6 months",
            ))
    if total_assets and real_estate_value / total_assets * 100 > 50:
        recommendations.append(_recommendation(
            "Real estate", f"{real_estate_value / total_assets * 100:.1f}% of total assets", "<= 50% of total assets",
            "Review", "Property is illiquid and concentrated; rental yields and appreciation are not guaranteed.",
            "Capital-gains tax and stamp duty may apply on sale; verify.", "Brokerage and transaction costs apply.",
            "Medium", "1 year",
        ))
    if emergency_months is not None and emergency_months < settings.emergency_fund_months_min:
        recommendations.append(_recommendation(
            "Emergency fund", f"{emergency_months:.1f} months of expenses", f"{settings.emergency_fund_months_min:.0f} months of expenses",
            "Build", "Liquid reserves protect long-term investments from forced selling during income shocks.",
            "Interest on deposits is taxable at slab rates.", "Not applicable.", "High", "Immediate",
        ))
    if retirement_plan:
        base = retirement_plan.get("base_case") or {}
        if (base.get("corpus_gap") or 0) > 0:
            recommendations.append(_recommendation(
                "Retirement corpus", f"Projected ₹{(base.get('projected_corpus') or 0):,.0f} vs required ₹{(base.get('required_corpus') or 0):,.0f}",
                f"Invest an additional ~₹{(base.get('monthly_investment_required') or 0):,.0f} per month",
                "Invest more", "The base-scenario projection is below the estimated corpus needed for the retirement income gap.",
                "Tax treatment depends on the chosen retirement product.", "Exit rules depend on the product; verify.",
                "High", "Immediate",
            ))
    for rec in loans.get("recommendations", [])[:2]:
        recommendations.append(_recommendation(
            "Loan: " + (rec.get("action") or "Liability review"), f"₹{total_liabilities:,.0f} total outstanding",
            "Reduce high-cost debt / preserve liquidity", rec.get("action") or "Review",
            rec.get("reason") or "Loan rule triggered.", rec.get("tax_impact") or "Verify tax treatment.",
            "Prepayment/foreclosure charges as per loan terms.", rec.get("priority") or "Medium", rec.get("timeframe") or "6 months",
        ))
    if emergency_months is not None and emergency_months >= settings.emergency_fund_months_min:
        for row in allocation_comparison:
            if abs(row["drift_pct"]) >= 10:
                recommendations.append(_recommendation(
                    f"Allocation: {row['group']}", f"{row['current_pct']:.1f}%", f"{row['target_pct']:.1f}% target",
                    "Rebalance", f"Current allocation differs from the target by {row['drift_pct']:+.1f} percentage points.",
                    "Rebalancing may trigger capital-gains tax; use fresh contributions first.", "Check exit loads before switching funds.",
                    "Medium", "6 months",
                ))
    recommendations = [rec for rec in recommendations if rec]
    health_cover = insurance["totals"].get("total_sum_insured", 0.0)
    health_only_cover = insurance["totals"].get("total_health_sum_insured", 0.0)
    life_cover = insurance["totals"].get("total_life_sum_insured", 0.0)
    annual_premium = insurance["totals"].get("total_annual_premium", 0.0)
    if health_cover > 0:
        recommendations.append(_recommendation(
            "Insurance protection",
            f"{format_inr(health_cover)} sum insured across {insurance['count']} policy(ies) "
            f"({format_inr(health_only_cover)} health cover, {format_inr(life_cover)} life cover); "
            f"annual premium {format_inr(annual_premium)}",
            "Review health and life cover separately; keep health cover for medical benefits and evaluate life savings/term cover on coverage and returns",
            "Review",
            "Health insurance provides medical cover only (no investment return). Life insurance combines life cover with investments for ULIP/endowment/money-back/whole-life policies; verify assumed returns against the policy document.",
            "Premiums may qualify for deductions under the applicable tax regime; verify.", "Not applicable.", "Medium", "12 months",
        ))
    else:
        recommendations.append(_recommendation(
            "Health insurance protection", "Health cover not recorded", "Record provider, sum insured and premium",
            "Review", "Adequate health insurance protects the financial plan from medical shocks; ULIP sum assured is not a substitute for health cover.",
            "Premiums may qualify for deductions under the applicable tax regime; verify.", "Not applicable.", "High", "1 month",
        ))
    priority_rank = {"High": 0, "Medium": 1, "Low": 2}
    recommendations.sort(key=lambda item: priority_rank.get(item["priority"], 9))

    total_investments = round(
        equity_value + (mf["summary"].get("current_value") or 0.0)
        + fd_value + pf_value + ulip_value + pension_value + other_value
        + insurance_investment_value + gold_value,
        2,
    )

    result = {
        "as_of": _now(),
        "investor": {
            "name": None,
            "age": age,
            "retirement_age": retirement_age,
            "risk_category": risk_4,
            "risk_category_3level": risk_3,
            "tolerance_score": assessment.get("tolerance_score") if assessment else None,
            "capacity_score": assessment.get("capacity_score") if assessment else None,
            "overall_score": assessment.get("overall_score") if assessment else None,
            "profile_complete": bool(assessment and assessment.get("risk_category") != "Incomplete"),
            "goals": investor_profile.get("goals") if investor_profile else [],
            "cashflow_source": cashflow_source,
        },
        "net_worth": {
            "total_assets": total_assets,
            "total_liabilities": total_liabilities,
            "net_worth": net_worth,
            "financial_assets": financial_assets,
            "non_financial_assets": non_financial_assets,
            "liquid_assets": liquid_assets,
            "total_investments": total_investments,
            "monthly_income": round(monthly_income, 2),
            "own_monthly_income": round(own_monthly_income, 2),
            "spouse_monthly_income": round(spouse_monthly_income, 2),
            "estimated_monthly_dividend": round(estimated_monthly_dividend, 2),
            "estimated_annual_dividend": round(dividend_estimate["estimated_annual_dividend"], 2),
            "estimated_dividend_yield_pct": dividend_estimate["estimated_dividend_yield_pct"],
            "dividend_yield_coverage_pct": dividend_estimate["dividend_yield_coverage_pct"],
            "dividend_covered_holdings": dividend_estimate["dividend_covered_holdings"],
            "dividend_priced_holdings": dividend_estimate["dividend_priced_holdings"],
            "dividend_default_yield_pct": dividend_estimate["dividend_default_yield_pct"],
            "dividend_note": dividend_estimate["dividend_note"],
            "monthly_expenses": round(monthly_expenses, 2),
            "monthly_savings": monthly_savings,
            "monthly_emi": monthly_emi,
            "monthly_passive_income": passive_income_monthly,
        },
        "asset_breakdown": {
            "equity": round(equity_value, 2),
            "equity_invested": round(equity_invested, 2),
            "equity_unrealized_pnl": round(equity_pnl, 2),
            "mutual_funds": round(mf["summary"].get("current_value") or 0.0, 2),
            "fixed_deposits": round(fd_value, 2),
            "post_office_fd": round(asset_totals.get("fd", 0.0), 2),
            "online_platform_fd": round(asset_totals.get("online_fd", 0.0), 2),
            "bank_savings": round(savings_value, 2),
            "provident_funds": round(pf_value, 2),
            "ulips": round(ulip_value, 2),
            "insurance_investments": round(insurance_investment_value, 2),
            "gold": round(gold_value, 2),
            "pension": round(pension_value, 2),
            "real_estate": round(real_estate_value, 2),
            "properties_attributable": round(property_value, 2),
            "other_real_estate_assets": round(legacy_real_estate_value, 2),
            "other_assets": round(other_value + other_mf, 2),
        },
        "allocation": {
            "detailed": detailed_allocation,
            "grouped_current": current_group_pct,
            "target": target,
            "comparison": allocation_comparison,
        },
        "ratios": ratios,
        "health_score": health_score,
        "health_grade": health_grade,
        "recommendations": recommendations,
        "age_guidance": retirement_plan.get("age_guidance") if retirement_plan else _age_guidance(age or 30, retirement_age),
        "retirement": {
            "profile_complete": bool(retirement_profile),
            "base_case": (retirement_plan or {}).get("base_case"),
            "scenarios": (retirement_plan or {}).get("scenarios"),
            "inputs": (retirement_plan or {}).get("inputs"),
            "spouse_income": (retirement_plan or {}).get("spouse_income"),
            "current_retirement_savings": retirement_plan.get("inputs", {}).get("current_retirement_savings") if retirement_plan else round(pf_value + pension_value, 2),
            "monthly_pension_income": round(module_inputs.get("pension_income_guaranteed", 0) + module_inputs.get("pension_income_variable", 0), 2),
            "guaranteed_monthly_pension": module_inputs.get("pension_income_guaranteed", 0),
            "variable_monthly_pension": module_inputs.get("pension_income_variable", 0),
        },
        "projections": projections,
        "mutual_funds": mf,
        "assets": assets,
        "insurance": insurance,
        "ulip": ulip,
        "properties": properties,
        "loans": loans,
        "pensions": pensions,
        "equity": {
            "summary": valued.get("summary"),
            "items": valued.get("items"),
            "allocation": valued.get("allocation"),
            "concentration": valued.get("concentration"),
            "data_status": valued.get("data_status"),
        },
        "data_sources": {
            "equity": "User holdings + labelled market quotes",
            "mutual_funds": "User holdings + MFAPI/AMFI NAV history where a scheme code exists",
            "assets": "User-entered asset records",
            "insurance": "User-entered insurance policies; protection cover excluded from net worth, insurance investment policy current values included",
            "properties": "User-entered property records and valuation history",
            "loans": "User-entered loan records",
            "retirement": "User-entered retirement profile and pension schemes",
            "reference_rates": {
                "ppf_pct": settings.ppf_rate_pct,
                "epf_pct": settings.epf_rate_pct,
                "fd_reference_pct": settings.fd_reference_rate_pct,
                "inflation_pct": settings.inflation_pct,
                "equity_return_pct": settings.equity_return_pct,
                "debt_return_pct": settings.debt_return_pct,
                "life_insurance_return_pct": settings.life_insurance_return_pct,
                "equity_dividend_yield_default_pct": settings.equity_dividend_yield_default_pct,
            },
        },
        "notes": [
            "Property values use the user's attributable share (current value x ownership percentage). Property appreciation is not guaranteed.",
            "Real estate uses the Properties module whenever it contains records. Legacy real-estate rows in Other Assets are then excluded from net worth to avoid double counting; without any property records they are used as a fallback.",
            "Property totals use linked Loans records where present; manual property loans are informative fallback amounts.",
            "EPF/PPF/VPF and pension balances recorded in their modules are included automatically in retirement savings.",
            "Protection-only insurance policies (health/term) are recorded for coverage and premiums and are not counted as investable assets. Insurance investment policies (ULIP/endowment/money-back/annuity) include their current value in net worth; do not record the same policy again under Other Assets.",
            "Monthly income includes own income, spouse/partner monthly income and a rough equity dividend estimate. Equity dividends use cached dividend yields where available and a configured fallback yield otherwise; they are not guaranteed.",
            "Monthly expenses should include EMI outflows; if they do not, savings and savings-ratio figures will be overstated.",
            "Reference ranges are financial-planning guidelines, not regulatory limits.",
            "Mutual-fund benchmark and peer-average comparisons require a licensed dataset and are left unavailable.",
        ],
        "disclaimer": HEALTH_DISCLAIMER,
    }
    result["executive_summary"] = _build_executive_summary(result)
    return result


def create_snapshot(conn, user_id: str) -> dict:
    health = build_financial_health(conn, user_id)
    snapshot = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "as_of": health["as_of"],
        "net_worth": health["net_worth"]["net_worth"],
        "total_assets": health["net_worth"]["total_assets"],
        "total_liabilities": health["net_worth"]["total_liabilities"],
        "total_investments": health["net_worth"]["total_investments"],
        "data": {
            "health_score": health["health_score"],
            "allocation": health["allocation"]["detailed"],
            "ratios": {r["key"]: r["value"] for r in health["ratios"]},
        },
        "created_at": _now(),
    }
    conn.execute(
        """INSERT INTO wealth_snapshots
           (id,user_id,as_of,net_worth,total_assets,total_liabilities,total_investments,data_json,created_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (
            snapshot["id"], user_id, snapshot["as_of"], snapshot["net_worth"],
            snapshot["total_assets"], snapshot["total_liabilities"], snapshot["total_investments"],
            json.dumps(snapshot["data"]), snapshot["created_at"],
        ),
    )
    conn.commit()
    return snapshot


def list_snapshots(conn, user_id: str, limit: int = 24) -> list[dict]:
    rows = conn.execute(
        """SELECT id, as_of, net_worth, total_assets, total_liabilities, total_investments,
                  data_json, created_at FROM wealth_snapshots
           WHERE user_id=? ORDER BY created_at DESC LIMIT ?""",
        (user_id, limit),
    ).fetchall()
    output = []
    for row in rows:
        item = dict(row)
        item["data"] = safe_json_load(item.pop("data_json", "{}"), {})
        output.append(item)
    return output


AI_SYSTEM_PROMPT = """You are InvestWise AI's financial planning assistant for Indian investors.
Use ONLY the supplied FINANCIAL_CONTEXT. Never invent figures, returns, tax rates or dates.
Explain the net worth, health ratios, key risks, retirement readiness and top recommendations in plain language.
Separate what is guaranteed (e.g. stated pension) from what is estimated (projected returns).
Do not give personalised investment advice, price targets, or promises of returns. Do not execute trades.
If the context is incomplete, say what is missing. End with the financial-risk disclaimer.
"""


def deterministic_ai_summary(health: dict) -> str:
    nw = health["net_worth"]
    lines = [
        f"**Net worth:** ₹{nw['net_worth']:,.0f} (assets ₹{nw['total_assets']:,.0f} minus liabilities ₹{nw['total_liabilities']:,.0f}).",
        f"**Health score:** {health['health_score'] if health['health_score'] is not None else 'unavailable'} ({health['health_grade']}).",
        f"**Risk classification:** {health['investor']['risk_category']}.",
    ]
    weak = [r for r in health["ratios"] if r["assessment"] in {"Needs Attention", "High Risk"}]
    if weak:
        lines.append("**Priority ratios:** " + "; ".join(
            f"{r['label']} {r['value']} {r['unit']} ({r['assessment']})" for r in weak[:4] if r["value"] is not None
        ) + ".")
    if health["recommendations"]:
        lines.append("**Top actions:**")
        for rec in health["recommendations"][:5]:
            lines.append(f"- [{rec['priority']}] {rec['action']} — {rec['reason']}")
    base = health["retirement"].get("base_case")
    if base:
        lines.append(
            f"**Retirement base case:** projected corpus ₹{base['projected_corpus']:,.0f} vs required "
            f"₹{base['required_corpus']:,.0f}; monthly investment gap ₹{base['monthly_investment_required']:,.0f}."
        )
    else:
        lines.append("**Retirement:** complete the retirement profile to see corpus projections.")
    lines.append("")
    lines.append(f"_{DISCLAIMER}_")
    return "\n".join(lines)


def build_ai_plan(conn, user_id: str, use_llm: bool = True) -> dict:
    health = build_financial_health(conn, user_id)
    summary = deterministic_ai_summary(health)
    context = {
        "investor": health["investor"],
        "net_worth": health["net_worth"],
        "assets": health["asset_breakdown"],
        "ratios": [
            {k: r[k] for k in ("label", "value", "unit", "assessment", "recommended_action")}
            for r in health["ratios"]
        ],
        "health_score": health["health_score"],
        "health_grade": health["health_grade"],
        "recommendations": health["recommendations"][:8],
        "retirement_base_case": health["retirement"].get("base_case"),
        "age_guidance": health["age_guidance"],
        "notes": health["notes"],
        "reference_rates": health["data_sources"]["reference_rates"],
    }
    result = None
    if use_llm:
        prompt = (
            "FINANCIAL_CONTEXT (JSON):\n" + json.dumps(context, default=str)[:13000]
            + "\n\nWrite a concise financial-planning commentary with sections: position, strengths, risks, "
              "retirement readiness, and next 1/3/5-year priorities. Cite the numbers exactly as given."
        )
        result = generate(AI_SYSTEM_PROMPT, prompt)
    if result and result.text:
        commentary = result.text.rstrip()
        if LLM_DISCLAIMER not in commentary:
            commentary += f"\n\n_{LLM_DISCLAIMER}_"
        return {
            "used_llm": True,
            "provider": f"{result.provider}:{result.model}",
            "commentary": commentary,
            "deterministic_summary": summary,
            "disclaimer": HEALTH_DISCLAIMER,
        }
    return {
        "used_llm": False,
        "provider": "deterministic",
        "commentary": summary,
        "deterministic_summary": summary,
        "llm_error": result.error if result else None,
        "disclaimer": HEALTH_DISCLAIMER,
    }
