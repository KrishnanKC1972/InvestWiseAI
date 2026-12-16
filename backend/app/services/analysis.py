from __future__ import annotations

from typing import Any

from ..config import DISCLAIMER
from .fundamentals import METRIC_LABELS, get_fundamentals
from .market_data import get_quote, get_sector, iso
from .news import get_news

SEVERITY_WEIGHT = {"high": 22, "medium": 11, "low": 5, "monitor": 0}

LABEL_MEANINGS = {
    "Buy candidate": "Fundamentals, valuation and investor suitability warrant further consideration (not an order).",
    "Hold": "The existing holding remains broadly consistent with the available evidence and profile.",
    "Review": "Material risks, data gaps or deterioration require reassessment before acting.",
    "Avoid / watchlist": "Significant concerns make the stock unsuitable under the current assessment.",
}


def _risk(
    risk_id: str,
    category: str,
    description: str,
    severity: str,
    evidence: str,
    source: str,
    period: str | None,
    impact: str,
    monitoring: str,
) -> dict:
    return {
        "id": risk_id,
        "category": category,
        "description": description,
        "severity": severity,
        "evidence": evidence,
        "source": source,
        "period": period,
        "potential_impact": impact,
        "monitoring_action": monitoring,
    }


def analyse_stock_risk(
    symbol: str,
    exchange: str = "NSE",
    weight_pct: float | None = None,
    fundamentals: dict | None = None,
    news: dict | None = None,
    quote: dict | None = None,
) -> dict:
    fundamentals = fundamentals or get_fundamentals(symbol, exchange)
    news = news or get_news(symbol)
    quote = quote or get_quote(symbol, exchange)
    values = fundamentals.get("values") or {}
    sector = fundamentals.get("sector") or get_sector(symbol)
    is_financial = sector == "Financial Services"
    source = fundamentals.get("source")
    period = fundamentals.get("period")
    risks: list[dict] = []

    data_type = fundamentals.get("data_type")
    values_present = any(value is not None for value in values.values())
    data_usable = (
        data_type in {"provider_aggregated", "licensed_provider", "user_supplied"}
        and values_present
    )
    if not data_usable:
        # Never report "Low" risk when there is no verified financial data.
        if weight_pct is not None and weight_pct > 15:
            risks.append(_risk(
                "concentration", "Portfolio concentration", "The holding is large relative to the portfolio.",
                "high" if weight_pct > 25 else "medium",
                f"The stock is {weight_pct:.1f}% of portfolio market value.",
                "Calculated from your holdings", iso()[:10],
                "Stock-specific events can dominate portfolio outcomes.",
                "Set a position limit consistent with your risk capacity and rebalance deliberately.",
            ))
        severe = [i for i in news.get("items", []) if i.get("sentiment") == "negative"]
        if severe:
            top = max(severe, key=lambda x: {"high": 3, "medium": 2, "low": 1}.get(x["severity"], 0))
            risks.append(_risk(
                "news_negative", "Recent negative news", "Recent negative coverage requires verification.",
                "high" if top["severity"] == "high" else "medium",
                top["title"], top.get("source") or "News provider", top.get("published_at"),
                top.get("impact"),
                "Open the original article or exchange filing; check whether the issue is material and one-off.",
            ))
        issue = (
            f"Fundamentals data type is '{data_type}' and usable values present is {values_present}."
        )
        risks.append(_risk(
            "data_unavailable", "Data quality",
            "Financial risk cannot be scored because verified fundamentals are unavailable.",
            "monitor", issue, source or "No fundamentals source", period,
            "The true risk could be materially different from what the partial data suggests.",
            "Connect a licensed data provider or upload the annual report, then re-run the analysis.",
        ))
        return {
            "symbol": symbol.upper(),
            "company_name": fundamentals.get("company_name", symbol.upper()),
            "sector": sector,
            "risk_score": None,
            "risk_classification": "Unknown",
            "risks": risks,
            "risk_categories": sorted({r["category"] for r in risks if r["severity"] != "monitor"}),
            "caveats": ["Risk classification is Unknown because verified fundamentals are unavailable."],
            "data_quality": {
                "status": "insufficient",
                "issues": [issue],
                "fundamentals_data_type": data_type,
                "quote_ok": quote.get("price") is not None and quote.get("data_type") != "unavailable",
                "symbol_status": quote.get("symbol_status", "ok"),
            },
            "data_freshness": {
                "fundamentals_period": period,
                "fundamentals_source": source,
                "fundamentals_data_type": data_type,
                "quote_as_of": quote.get("as_of"),
                "quote_data_type": quote.get("data_type"),
                "news_fetched_at": news.get("fetched_at"),
                "news_data_type": news.get("data_type"),
            },
            "disclaimer": DISCLAIMER,
        }

    de = values.get("debt_to_equity")
    if not is_financial and de is not None:
        if de >= 2.0:
            risks.append(_risk(
                "leverage", "Debt and liquidity", "Leverage is elevated for a non-financial company.",
                "high", f"Debt/equity is {de:.2f}x (threshold: 2.0x).", source, period,
                "Higher refinancing and interest-rate sensitivity can amplify drawdowns.",
                "Track net debt, maturity profile and interest cost each quarter.",
            ))
        elif de >= 1.0:
            risks.append(_risk(
                "leverage", "Debt and liquidity", "Leverage is moderate and should be monitored.",
                "medium", f"Debt/equity is {de:.2f}x (threshold: 1.0x).", source, period,
                "Rising rates or weaker cash flow could pressure coverage.",
                "Review debt maturity and covenant disclosures in the annual report.",
            ))
    coverage = values.get("interest_coverage")
    if not is_financial and coverage is not None:
        if coverage < 2:
            risks.append(_risk(
                "interest_coverage", "Debt and liquidity", "Interest coverage is weak.",
                "high", f"EBIT covers interest {coverage:.2f}x (below 2.0x).", source, period,
                "A profit downturn could impair debt servicing capacity.",
                "Check interest expense, EBIT trend and refinancing needs.",
            ))
        elif coverage < 4:
            risks.append(_risk(
                "interest_coverage", "Debt and liquidity", "Interest coverage is below a comfortable buffer.",
                "medium", f"EBIT covers interest {coverage:.2f}x (below 4.0x).", source, period,
                "Less headroom if operating profit falls.",
                "Monitor quarterly EBIT and finance costs.",
            ))
    current_ratio = values.get("current_ratio")
    if not is_financial and current_ratio is not None and current_ratio < 1.2:
        risks.append(_risk(
            "liquidity", "Debt and liquidity", "Short-term liquidity buffer is thin.",
            "high" if current_ratio < 1 else "medium",
            f"Current ratio is {current_ratio:.2f}x.", source, period,
            "Working-capital stress could force costly short-term borrowing.",
            "Review current assets/liabilities and cash-flow seasonality.",
        ))

    pe = values.get("pe")
    pb = values.get("pb")
    pe_high, pe_medium = (45, 30) if is_financial else (50, 35)
    pb_high, pb_medium = (5, 3) if is_financial else (20, 12)
    if pe is not None and pe > pe_high:
        risks.append(_risk(
            "valuation_pe", "Valuation", "The earnings multiple is high in absolute terms.",
            "high" if pe > pe_high * 1.4 else "medium",
            f"P/E is {pe:.1f}x. A high multiple requires sustained earnings delivery.",
            source, period,
            "De-rating risk if growth disappoints or rates rise.",
            "Compare with sector peers and the company's own historical multiple.",
        ))
    elif pe is not None and pe > pe_medium:
        risks.append(_risk(
            "valuation_pe", "Valuation", "Valuation is above a moderate absolute threshold.",
            "medium", f"P/E is {pe:.1f}x (above {pe_medium}x).", source, period,
            "Limited margin of safety if estimates are cut.",
            "Track forward earnings revisions and valuation versus peers.",
        ))
    if pb is not None and pb > pb_high:
        risks.append(_risk(
            "valuation_pb", "Valuation", "Price-to-book is very high.",
            "high" if pb > pb_high * 1.6 else "medium", f"P/B is {pb:.1f}x.", source, period,
            "Book-value support is weak if profitability deteriorates.",
            "Assess ROE sustainability and asset quality.",
        ))

    roe = values.get("roe")
    roce = values.get("roce")
    if roe is not None and roe < 10:
        risks.append(_risk(
            "profitability_roe", "Financial performance", "Return on equity is below the cost-of-equity zone.",
            "high" if roe < 6 else "medium", f"ROE is {roe:.1f}% (below 10%).", source, period,
            "Weak compounding reduces the case for holding at the current valuation.",
            "Track net margin, asset turnover and leverage drivers of ROE.",
        ))
    if roce is not None and roce < 10:
        risks.append(_risk(
            "profitability_roce", "Financial performance", "Return on capital employed is weak.",
            "high" if roce < 7 else "medium", f"ROCE is {roce:.1f}% (below 10%).", source, period,
            "Capital allocation may be destroying value after the cost of capital.",
            "Review segment returns and capital expenditure discipline.",
        ))

    growth = values.get("revenue_growth")
    if growth is not None:
        if growth < 0:
            risks.append(_risk(
                "revenue_decline", "Earnings deterioration", "Revenue declined year on year.",
                "high", f"Revenue growth is {growth:.1f}%.", source, period,
                "Earnings and valuation can compress together if the decline persists.",
                "Check the next quarterly revenue trend and management guidance.",
            ))
        elif growth < 5:
            risks.append(_risk(
                "revenue_slowdown", "Earnings deterioration", "Revenue growth is slow.",
                "medium", f"Revenue growth is {growth:.1f}% (below 5%).", source, period,
                "Low growth limits operating leverage and upside surprises.",
                "Compare with sector growth and the company's guidance.",
            ))

    fcf = values.get("fcf")
    if fcf is not None and fcf < 0:
        risks.append(_risk(
            "negative_fcf", "Cash flow", "Free cash flow is negative.",
            "high", f"Free cash flow is INR {fcf:,.0f} crore.", source, period,
            "Cash burn may require debt or equity funding.",
            "Track operating cash flow, capex and funding requirements.",
        ))

    if weight_pct is not None and weight_pct > 15:
        risks.append(_risk(
            "concentration", "Portfolio concentration", "The holding is large relative to the portfolio.",
            "high" if weight_pct > 25 else "medium",
            f"The stock is {weight_pct:.1f}% of portfolio market value.", "Calculated from your holdings", iso()[:10],
            "Stock-specific events can dominate portfolio outcomes.",
            "Set a position limit consistent with your risk capacity and rebalance deliberately.",
        ))

    severe_news = [i for i in news.get("items", []) if i.get("sentiment") == "negative"]
    if severe_news:
        top = max(severe_news, key=lambda x: {"high": 3, "medium": 2, "low": 1}.get(x["severity"], 0))
        risks.append(_risk(
            "news_negative", "Recent negative news", "Recent negative coverage requires verification.",
            "high" if top["severity"] == "high" else "medium",
            top["title"], top.get("source") or "News provider", top.get("published_at"),
            top.get("impact"),
            "Open the original article or exchange filing; check whether the issue is material and one-off.",
        ))

    def _first_negative(categories: set[str]) -> dict | None:
        for item in severe_news:
            if (item.get("category") or "").lower() in categories:
                return item
        return None

    governance = _first_negative({"governance", "fraud", "accounting", "related_party"})
    if governance:
        risks.append(_risk(
            "governance_news", "Governance",
            "A governance-related negative headline requires primary-source verification.",
            "high" if governance.get("severity") == "high" else "medium",
            governance.get("title"), governance.get("source") or "News provider",
            governance.get("published_at"),
            governance.get("impact") or "Governance concerns can damage valuation and investor confidence.",
            "Read the exchange filing, auditor observations and related-party disclosures before acting.",
        ))
    regulatory = _first_negative({"regulatory", "regulation", "sebi", "compliance", "litigation"})
    if regulatory:
        risks.append(_risk(
            "regulatory_news", "Regulatory",
            "A regulatory development could change the company's operating environment.",
            "high" if regulatory.get("severity") == "high" else "medium",
            regulatory.get("title"), regulatory.get("source") or "News provider",
            regulatory.get("published_at"),
            regulatory.get("impact") or "Regulatory action can affect costs, approvals or penalties.",
            "Track the final order or disclosure and quantify the financial impact if disclosed.",
        ))
    guidance = _first_negative({"guidance", "outlook"})
    if guidance:
        risks.append(_risk(
            "guidance_change", "Earnings deterioration",
            "Negative guidance/outlook commentary may signal weaker forward earnings.",
            "high" if guidance.get("severity") == "high" else "medium",
            guidance.get("title"), guidance.get("source") or "News provider",
            guidance.get("published_at"),
            guidance.get("impact") or "Estimate cuts can compress the valuation multiple.",
            "Compare guidance with the latest filing and consensus estimates where available.",
        ))

    beta = values.get("beta")
    if beta is not None and beta > 1.5:
        risks.append(_risk(
            "market_sensitivity", "Industry and macroeconomic",
            "High market beta implies amplified sensitivity to index and macro moves.",
            "medium", f"Beta is {beta:.2f} (above 1.5).",
            source or "Provider beta estimate", period,
            "Drawdowns may be larger than the broad market during risk-off periods.",
            "Size the position for its higher volatility and monitor index-level stress.",
        ))

    if len(risks) == 0:
        risks.append(_risk(
            "no_material_metric_risk", "Financial performance",
            "No threshold-based financial risk was triggered by the available metrics.",
            "low", "All available thresholds are within the configured moderate range.", source, period,
            "Risk is not eliminated; missing qualitative risks are not assessed here.",
            "Review annual report risk disclosures, governance and regulatory updates.",
        ))

    if not governance:
        risks.append(_risk(
            "governance_monitoring", "Governance",
            "Governance risk cannot be verified from price or ratio data alone when no governance news is available.",
            "monitor", "Requires the latest annual report, auditor observations and exchange disclosures.",
            "Annual report / exchange filings (not yet reviewed)", None,
            "Unverified governance issues could be material if they exist.",
            "Upload the latest annual report and review auditor qualifications and related-party disclosures.",
        ))
    risks.append(_risk(
        "business_monitoring", "Business and operational",
        "Company-specific operational risk requires primary-source review.",
        "monitor", "Customer concentration, key-person, supply-chain and execution risks are not observable in ratios.",
        source, period,
        "Operational disruption can affect earnings even when financial ratios look acceptable.",
        "Review management commentary, segment performance and business risk disclosures in the annual report.",
    ))
    risks.append(_risk(
        "macro_monitoring", "Industry and macroeconomic",
        "Sector and macro exposure is not scored from market data alone.",
        "monitor", f"The stock is classified in {sector}; no sector-cycle or macro dataset is configured.",
        "Sector classification (provider)", None,
        "Demand cycles, regulation, commodity prices or rates can affect the holding.",
        "Monitor sector indicators, regulatory changes and management guidance relevant to the industry.",
    ))

    score = min(100, sum(SEVERITY_WEIGHT.get(r["severity"], 0) for r in risks))
    if score < 25:
        classification = "Low"
    elif score < 50:
        classification = "Medium"
    elif score < 75:
        classification = "High"
    else:
        classification = "Critical"
    return {
        "symbol": symbol.upper(),
        "company_name": fundamentals.get("company_name", symbol.upper()),
        "sector": sector,
        "risk_score": score,
        "risk_classification": classification,
        "risks": risks,
        "risk_categories": sorted({r["category"] for r in risks if r["severity"] != "monitor"}),
        "caveats": (
            [
                "Bank/NBFC metrics: leverage, interest coverage and current ratio are not scored. "
                "Review NIM, gross NPA, capital adequacy and liquidity coverage from filings."
            ]
            if is_financial
            else []
        ),
        "data_freshness": {
            "fundamentals_period": period,
            "fundamentals_source": source,
            "fundamentals_data_type": fundamentals.get("data_type"),
            "quote_as_of": quote.get("as_of"),
            "quote_data_type": quote.get("data_type"),
            "news_fetched_at": news.get("fetched_at"),
            "news_data_type": news.get("data_type"),
        },
        "disclaimer": DISCLAIMER,
    }


def _get(values: dict, key: str) -> float | None:
    value = values.get(key)
    return float(value) if isinstance(value, (int, float)) else None


def build_recommendation(
    symbol: str,
    exchange: str = "NSE",
    profile_category: str | None = None,
    weight_pct: float | None = None,
    fundamentals: dict | None = None,
    risk: dict | None = None,
    news: dict | None = None,
    quote: dict | None = None,
) -> dict:
    fundamentals = fundamentals or get_fundamentals(symbol, exchange)
    news = news or get_news(symbol)
    quote = quote or get_quote(symbol, exchange)
    risk = risk or analyse_stock_risk(symbol, exchange, weight_pct, fundamentals, news, quote)
    values = fundamentals.get("values") or {}
    score = 50
    reasons: list[str] = []
    evidence: list[str] = []
    monitoring: list[str] = []
    score_components: list[dict] = []
    is_financial = (fundamentals.get("sector") or "") == "Financial Services"

    def adjust(points: int, reason: str):
        nonlocal score
        score += points
        reasons.append(reason)
        score_components.append({"points": points, "reason": reason})

    growth = _get(values, "revenue_growth")
    if growth is not None:
        evidence.append(f"Revenue growth {growth:.1f}%")
        if growth >= 15:
            adjust(10, "Revenue growth is strong.")
        elif growth >= 8:
            adjust(5, "Revenue growth is healthy.")
        elif growth < 0:
            adjust(-12, "Revenue is contracting year on year.")
        elif growth < 5:
            adjust(-4, "Revenue growth is sluggish.")

    roe = _get(values, "roe")
    if roe is not None:
        evidence.append(f"ROE {roe:.1f}%")
        if is_financial:
            if roe >= 16:
                adjust(12, "Return on equity is strong for a lender.")
            elif roe >= 12:
                adjust(6, "Return on equity is adequate for a lender.")
            elif roe < 9:
                adjust(-10, "Return on equity is weak for a lender.")
        elif roe >= 20:
            adjust(12, "Return on equity is high.")
        elif roe >= 14:
            adjust(6, "Return on equity is adequate.")
        elif roe < 10:
            adjust(-10, "Return on equity is weak.")

    roce = _get(values, "roce")
    if roce is not None and not is_financial:
        evidence.append(f"ROCE {roce:.1f}%")
        if roce >= 20:
            adjust(10, "Return on capital employed is strong.")
        elif roce >= 12:
            adjust(5, "Return on capital employed is acceptable.")
        elif roce < 8:
            adjust(-10, "Return on capital employed is weak.")

    pe = _get(values, "pe")
    if pe is not None:
        evidence.append(f"P/E {pe:.1f}x")
        if is_financial:
            if pe < 12:
                adjust(8, "Earnings multiple is modest for a lender.")
            elif pe < 20:
                adjust(4, "Earnings multiple is reasonable for a lender.")
            elif pe > 40:
                adjust(-10, "Lender earnings multiple is elevated; execution must be strong.")
            elif pe > 30:
                adjust(-5, "Lender valuation is above a moderate level.")
        elif pe < 15:
            adjust(8, "Earnings multiple is modest in absolute terms.")
        elif pe < 25:
            adjust(4, "Earnings multiple is reasonable in absolute terms.")
        elif pe > 50:
            adjust(-10, "Earnings multiple is elevated; execution must be strong.")
        elif pe > 35:
            adjust(-5, "Earnings multiple is above a moderate level.")

    pb = _get(values, "pb")
    if pb is not None:
        evidence.append(f"P/B {pb:.2f}x")
        if is_financial:
            if pb < 1.5:
                adjust(5, "Price-to-book is modest for a lender.")
            elif pb > 4:
                adjust(-8, "Price-to-book is rich for a lender; book-value support is weaker.")
            elif pb > 3:
                adjust(-4, "Price-to-book is above a moderate level for a lender.")
        elif pb > 12:
            adjust(-6, "Price-to-book is very high.")
        elif pb > 8:
            adjust(-3, "Price-to-book is elevated.")

    de = _get(values, "debt_to_equity")
    if de is not None and not is_financial:
        evidence.append(f"Debt/equity {de:.2f}x")
        if de < 0.5:
            adjust(6, "Balance sheet leverage is low.")
        elif de >= 2:
            adjust(-10, "Leverage is high.")
        elif de >= 1.2:
            adjust(-5, "Leverage is above a conservative level.")

    coverage = _get(values, "interest_coverage")
    if coverage is not None and not is_financial:
        evidence.append(f"Interest coverage {coverage:.1f}x")
        if coverage >= 6:
            adjust(5, "Interest coverage is comfortable.")
        elif coverage < 2:
            adjust(-10, "Interest coverage is weak.")

    fcf = _get(values, "fcf")
    if fcf is not None:
        evidence.append(f"Free cash flow INR {fcf:,.0f} crore")
        if fcf > 0:
            adjust(5, "Free cash flow is positive.")
        else:
            adjust(-6, "Free cash flow is negative.")

    margin = _get(values, "operating_margin") or _get(values, "net_margin")
    if margin is not None:
        evidence.append(f"Operating/net margin {margin:.1f}%")
        if margin >= 20:
            adjust(5, "Profitability margin is high.")
        elif margin < 8:
            adjust(-6, "Profitability margin is thin.")

    risk_score = risk.get("risk_score")
    if risk_score is not None and risk_score >= 70:
        adjust(-12, "Aggregated stock risk is very high.")
    elif risk_score is not None and risk_score >= 50:
        adjust(-6, "Aggregated stock risk is elevated.")

    negative = [i for i in news.get("items", []) if i["sentiment"] == "negative"]
    positive = [i for i in news.get("items", []) if i["sentiment"] == "positive"]
    if any(i["severity"] == "high" for i in negative):
        adjust(-12, "A high-severity negative headline requires verification.")
        monitoring.append("Verify the high-severity negative news against the original disclosure.")
    elif len(negative) >= 2:
        adjust(-5, "Multiple negative headlines warrant a review.")
    elif positive and not negative:
        adjust(2, "Recent coverage is net positive (small weight only).")
    if positive:
        monitoring.append("Track confirmation of positive developments in filings; do not act on headlines alone.")

    if weight_pct is not None and weight_pct > 25:
        adjust(-8, "The position is oversized relative to the portfolio.")
        monitoring.append("Reduce single-stock concentration below the 25% guideline if risk capacity is limited.")

    data_type = fundamentals.get("data_type")
    available_metrics = list(fundamentals.get("available") or [])
    available = len(available_metrics)
    quote_ok = quote.get("price") is not None and quote.get("data_type") not in {"unavailable"}
    fundamentals_verified = data_type in {"provider_aggregated", "licensed_provider", "user_supplied"}
    issues: list[str] = []
    if not quote_ok:
        issues.append("No validated market price is available for this symbol.")
    if data_type == "illustrative_demo":
        issues.append("Fundamentals are illustrative demo data, not company-reported figures.")
    elif data_type == "unavailable":
        issues.append("Fundamental data is unavailable from the configured provider.")
    elif not fundamentals_verified:
        issues.append(f"Fundamentals data type '{data_type}' is not a verified source.")
    if fundamentals_verified and not ({"pe", "roe"} & set(available_metrics)):
        issues.append("Neither P/E nor ROE is available, so valuation and profitability cannot be assessed.")

    if issues:
        data_quality_status = "insufficient"
    elif available < 8:
        data_quality_status = "partial"
    else:
        data_quality_status = "verified"

    if data_quality_status == "insufficient":
        classification = "Review"
        confidence = "low"
        reasons.insert(0, "No research classification is issued: " + " ".join(issues))
        monitoring.append(
            "Update the holding symbol or connect a licensed Indian market-data provider, then re-run the analysis."
        )
    else:
        if available >= 12:
            confidence = "medium"
        else:
            confidence = "low"
        if not ({"pe", "roe"} <= set(available_metrics)):
            confidence = "low"

        if score >= 72 and (risk_score or 100) < 50 and confidence != "low":
            classification = "Buy candidate"
        elif score >= 58 and (risk_score or 0) < 65:
            classification = "Hold"
        elif score >= 42:
            classification = "Review"
        else:
            classification = "Avoid / watchlist"

        if confidence == "low" and classification == "Buy candidate":
            classification = "Review"
        if data_quality_status == "partial" and classification == "Buy candidate":
            classification = "Review"

    if is_financial and classification in {"Buy candidate", "Avoid / watchlist"}:
        note = (
            "Bank/NBFC-specific metrics (NIM, gross NPA, capital adequacy, liquidity coverage) "
            "are not available from this provider, so a high-conviction label is not issued."
        )
        reasons.insert(0, note)
        issues.append(note)
        monitoring.append(
            "Review the bank's NIM, GNPA, capital adequacy and liquidity coverage from the latest filing."
        )
        classification = "Review"
        if data_quality_status == "verified":
            data_quality_status = "partial"

    if quote.get("status") == "symbol_changed":
        successors = ", ".join(quote.get("successors") or []) or "unknown successors"
        monitoring.append(
            f"The old symbol no longer trades. Successor symbols: {successors}. Update the holding before relying on this analysis."
        )

    suitability = "Complete your risk profile to assess suitability."
    if data_quality_status == "insufficient":
        suitability = "Cannot assess suitability until verified price and fundamental data are available."
    elif profile_category == "Conservative":
        if (risk.get("risk_score") or 0) >= 50 or (pe is not None and pe > 40):
            suitability = "Weak fit: this stock's risk or valuation profile is not aligned with a Conservative mandate."
        else:
            suitability = "Possible fit only as a small, diversified allocation after emergency-fund needs are met."
    elif profile_category == "Moderate":
        if (risk.get("risk_score") or 0) >= 75:
            suitability = "Poor fit: Critical stock risk exceeds a Moderate mandate."
        elif (risk.get("risk_score") or 0) >= 50:
            suitability = "Partial fit: consider only a limited satellite allocation within a diversified portfolio."
        else:
            suitability = "Reasonable fit within a diversified Moderate allocation, subject to position sizing."
    elif profile_category == "Aggressive":
        suitability = "Can fit an Aggressive mandate, but concentration and liquidity still need explicit limits."
    elif not profile_category or profile_category == "Incomplete":
        monitoring.append("Answer the risk questionnaire before making any allocation decision.")

    monitoring.extend(
        [
            "Re-check revenue growth, margins and leverage at each quarterly result.",
            "Read the latest annual report's auditor observations and related-party disclosures.",
            "Review the recommendation if price falls more than 15% without a fundamental change.",
        ]
    )

    if not reasons:
        reasons.append("Insufficient verified data for a differentiated assessment.")

    next_steps = list(dict.fromkeys(monitoring))[:6]
    risk_text = (
        f"{risk['risk_classification']} ({risk['risk_score']}/100)"
        if risk.get("risk_score") is not None
        else risk["risk_classification"]
    )
    if data_quality_status == "insufficient":
        summary = "Data is insufficient for a research label. " + " ".join(issues)
    else:
        lead = reasons[0] if reasons else "No differentiated signal."
        summary = (
            f"{classification}: {lead} Aggregated stock risk is {risk_text}. "
            "This is a research classification, not an instruction to trade."
        )

    return {
        "symbol": symbol.upper(),
        "company_name": fundamentals.get("company_name", symbol.upper()),
        "sector": fundamentals.get("sector"),
        "classification": classification,
        "classification_meaning": LABEL_MEANINGS.get(classification, ""),
        "summary": summary,
        "score": max(0, min(100, score)),
        "score_components": score_components,
        "confidence": confidence,
        "rationale": reasons,
        "data_quality": {
            "status": data_quality_status,
            "issues": issues,
            "quote_ok": quote_ok,
            "fundamentals_verified": fundamentals_verified,
            "fundamentals_data_type": data_type,
            "available_metric_count": available,
            "symbol_status": quote.get("symbol_status", "ok"),
            "successors": quote.get("successors", []),
        },
        "fundamental_analysis": {
            "evidence": evidence,
            "period": fundamentals.get("period"),
            "source": fundamentals.get("source"),
            "data_type": data_type,
            "available_metrics": fundamentals.get("available", []),
            "missing_metrics": fundamentals.get("missing", []),
        },
        "valuation_analysis": {
            "pe": pe,
            "pb": _get(values, "pb"),
            "dividend_yield": _get(values, "dividend_yield"),
            "note": (
                "Absolute multiples only; a peer and history comparison is required before treating "
                "a stock as cheap or expensive."
            ),
        },
        "risk_analysis": {
            "score": risk["risk_score"],
            "classification": risk["risk_classification"],
            "categories": risk["risk_categories"],
        },
        "news_impact": {
            "negative_count": len(negative),
            "positive_count": len(positive),
            "note": "News affects confidence and review priority, never the recommendation on its own.",
        },
        "investor_suitability": suitability,
        "monitoring_conditions": list(dict.fromkeys(monitoring)),
        "next_steps": next_steps,
        "caveats": list(risk.get("caveats", [])) + (
            [
                "Financial-sector ratios should be compared with sector-specific metrics "
                "(net interest margin, gross NPA, capital adequacy, liquidity coverage)."
            ]
            if is_financial
            else []
        ),
        "data_freshness": {
            "fundamentals_period": fundamentals.get("period"),
            "fundamentals_fetched_at": fundamentals.get("fetched_at"),
            "fundamentals_data_type": data_type,
            "quote_as_of": quote.get("as_of"),
            "quote_data_type": quote.get("data_type"),
            "quote_is_stale": quote.get("is_stale"),
            "quote_is_simulated": quote.get("is_simulated"),
            "news_fetched_at": news.get("fetched_at"),
        },
        "sources": list(
            dict.fromkeys(
                [
                    fundamentals.get("source") or "No fundamentals source",
                    quote.get("source") or "No quote source",
                    news.get("source") or "No news source",
                ]
            )
        ),
        "disclaimer": DISCLAIMER,
        "is_research_classification": data_quality_status != "insufficient",
        "trade_execution": "disabled",
    }


def build_stock_analysis(
    symbol: str,
    exchange: str = "NSE",
    profile_category: str | None = None,
    weight_pct: float | None = None,
) -> dict:
    fundamentals = get_fundamentals(symbol, exchange)
    news = get_news(symbol)
    quote = get_quote(symbol, exchange)
    risk = analyse_stock_risk(symbol, exchange, weight_pct, fundamentals, news, quote)
    recommendation = build_recommendation(
        symbol, exchange, profile_category, weight_pct, fundamentals, risk, news, quote
    )
    return {
        "symbol": symbol.upper(),
        "exchange": exchange,
        "company_name": fundamentals.get("company_name"),
        "sector": fundamentals.get("sector"),
        "symbol_status": quote.get("symbol_status", "ok"),
        "successors": quote.get("successors", []),
        "quote": quote,
        "fundamentals": fundamentals,
        "risk": risk,
        "recommendation": recommendation,
        "data_quality": recommendation.get("data_quality"),
        "news": news,
        "disclaimer": DISCLAIMER,
    }


def metric_labels() -> dict:
    return METRIC_LABELS
