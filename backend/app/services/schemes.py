from __future__ import annotations

from .demo_data import SCHEMES

RETURN_BOUNDS = {
    "bank_fd": (5.5, 7.5),
    "rd": (5.5, 7.2),
    "gsec": (6.0, 7.3),
    "tbill": (5.8, 6.8),
    "debt_fund": (6.0, 8.0),
    "equity_fund": (8.0, 14.0),
    "elss": (8.0, 14.0),
    "liquid_fund": (5.5, 6.8),
}

RISK_ORDER = {"Low": 0, "Low to moderate": 1, "Moderate": 2, "High": 3}


def _score_scheme(scheme: dict, risk_category: str | None, horizon_years: float | None, liquidity_need: str | None) -> tuple[int, list[str], list[str]]:
    score = 50
    reasons: list[str] = []
    warnings: list[str] = []
    risk_level = scheme["risk_level"]
    risk_rank = RISK_ORDER.get(risk_level, 2)
    if risk_category == "Conservative":
        if risk_rank >= 3:
            score -= 35
            warnings.append("Equity-linked products can suffer large drawdowns; not aligned with a Conservative classification.")
        elif risk_rank == 0:
            score += 18
            reasons.append("Capital protection characteristics align with a Conservative classification.")
        if "guaranteed" in scheme["return_type"].lower():
            score += 8
            reasons.append("Contractual/guaranteed return terms reduce outcome uncertainty (issuer risk still applies).")
    elif risk_category == "Moderate":
        if risk_rank >= 3:
            score -= 12
            warnings.append("High-volatility product; suitable only as a limited satellite allocation.")
        elif risk_rank == 1:
            score += 12
            reasons.append("Risk level fits a Moderate allocation.")
        if "market-linked" in scheme["return_type"].lower():
            score += 4
            reasons.append("Market-linked returns may support long-term growth within a diversified mix.")
    elif risk_category == "Aggressive":
        if risk_rank == 3:
            score += 8
            reasons.append("Growth-oriented risk profile matches an Aggressive mandate, subject to diversification.")
        elif risk_rank == 0:
            score -= 4
            warnings.append("Very low risk may be too conservative for the stated long-term mandate, but liquidity needs still matter.")
    else:
        warnings.append("Complete your risk profile for a suitability-aware comparison.")
        if risk_rank >= 3:
            score -= 8

    minimum = scheme.get("min_horizon_years", 0)
    if horizon_years is not None:
        if horizon_years < minimum:
            score -= 28
            warnings.append(f"Requires at least {minimum:g} years; your stated horizon is {horizon_years:g} years.")
        elif horizon_years >= max(minimum, 5) and risk_rank <= 1:
            score += 4
        elif horizon_years >= 5 and risk_rank == 3:
            score += 8
            reasons.append("A long horizon supports tolerating interim volatility.")

    if liquidity_need == "high" and scheme["liquidity"].lower().startswith(("low", "moderate")):
        score -= 16
        warnings.append("Your liquidity requirement is high; this product may be hard to exit quickly or without penalty.")
    if liquidity_need == "high" and "lock-in" in scheme["lock_in"].lower() and "none" not in scheme["lock_in"].lower():
        score -= 10
        warnings.append("Lock-in conflicts with a high liquidity requirement.")

    if "none" in scheme["capital_protection"].lower() and risk_category == "Conservative":
        score -= 8

    low, high = RETURN_BOUNDS.get(scheme["id"], (0, 0))
    score += min(6, int(high / 3))
    return max(0, min(100, score)), reasons, warnings


def _label(score: int) -> str:
    if score >= 72:
        return "Strong fit"
    if score >= 52:
        return "Consider"
    return "Weak fit"


def list_schemes(
    risk_category: str | None = None,
    horizon_years: float | None = None,
    liquidity_need: str | None = None,
    amount: float | None = None,
) -> dict:
    output = []
    for scheme in SCHEMES:
        score, reasons, warnings = _score_scheme(scheme, risk_category, horizon_years, liquidity_need)
        low, high = RETURN_BOUNDS.get(scheme["id"], (0.0, 0.0))
        projection = None
        if amount and amount > 0 and horizon_years and horizon_years > 0:
            low_value = amount * ((1 + low / 100) ** horizon_years)
            high_value = amount * ((1 + high / 100) ** horizon_years)
            projection = {
                "amount": round(amount, 2),
                "horizon_years": horizon_years,
                "estimated_low_value": round(low_value, 2),
                "estimated_high_value": round(high_value, 2),
                "basis": "Illustrative annual compounding of the stated return range; not a guarantee.",
            }
        output.append(
            {
                **scheme,
                "indicative_return_low": low,
                "indicative_return_high": high,
                "return_basis": scheme["return_type"],
                "suitability_score": score,
                "suitability_label": _label(score),
                "suitability_reasons": reasons,
                "warnings": warnings + [
                    "Not a ranked list of best investments. Rates, tax and terms must be verified with the issuer."
                ],
                "projection": projection,
            }
        )
    output.sort(key=lambda item: item["suitability_score"], reverse=True)
    return {
        "schemes": output,
        "count": len(output),
        "profile_context": {
            "risk_category": risk_category,
            "horizon_years": horizon_years,
            "liquidity_need": liquidity_need,
            "amount": amount,
        },
        "as_of": "Illustrative reference ranges; verify current terms before investing.",
        "methodology": (
            "Suitability combines risk alignment, horizon, liquidity, capital protection and a small "
            "return contribution. It is not a ranking based on interest rate alone."
        ),
        "disclaimer": (
            "This comparison is educational. Returns are not guaranteed for market-linked products, "
            "and tax treatment depends on current law and your circumstances. Consult a SEBI-registered "
            "investment adviser and a tax professional before investing."
        ),
    }
