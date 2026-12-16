from __future__ import annotations

from typing import Any

QUESTIONNAIRE = [
    {
        "id": "loss_reaction",
        "prompt": "Your equity portfolio falls 20% in a month due to a market-wide sell-off. What would you most likely do?",
        "options": [
            {"label": "Sell everything to stop further loss", "score": 0},
            {"label": "Sell most of it and wait", "score": 1},
            {"label": "Hold and wait for recovery", "score": 2},
            {"label": "Hold and review fundamentals", "score": 3},
            {"label": "Add to positions if fundamentals are intact", "score": 4},
        ],
    },
    {
        "id": "experience",
        "prompt": "How much investing experience do you have with market-linked products?",
        "options": [
            {"label": "None", "score": 0},
            {"label": "Less than 1 year", "score": 1},
            {"label": "1-3 years", "score": 2},
            {"label": "3-7 years", "score": 3},
            {"label": "More than 7 years", "score": 4},
        ],
    },
    {
        "id": "return_preference",
        "prompt": "Which outcome would you prefer for money you will not need for five years?",
        "options": [
            {"label": "Capital safety even if returns are below inflation", "score": 0},
            {"label": "Mostly safety with a small equity allocation", "score": 1},
            {"label": "Balanced mix of safety and growth", "score": 2},
            {"label": "Mostly growth with some stability", "score": 3},
            {"label": "Maximum long-term growth, accepting large swings", "score": 4},
        ],
    },
    {
        "id": "volatility_comfort",
        "prompt": "How comfortable are you with a portfolio value that can swing by 15-25% in a year?",
        "options": [
            {"label": "Not comfortable at all", "score": 0},
            {"label": "Slightly comfortable", "score": 1},
            {"label": "Neutral", "score": 2},
            {"label": "Comfortable", "score": 3},
            {"label": "Very comfortable", "score": 4},
        ],
    },
    {
        "id": "knowledge",
        "prompt": "How would you describe your understanding of equity valuation, financial statements and portfolio risk?",
        "options": [
            {"label": "Very limited", "score": 0},
            {"label": "Basic", "score": 1},
            {"label": "Moderate", "score": 2},
            {"label": "Good", "score": 3},
            {"label": "Advanced", "score": 4},
        ],
    },
    {
        "id": "decision_style",
        "prompt": "How do you usually make investment decisions?",
        "options": [
            {"label": "I avoid decisions and prefer guarantees", "score": 0},
            {"label": "I follow advice without much review", "score": 1},
            {"label": "I compare a few options", "score": 2},
            {"label": "I research and diversify deliberately", "score": 3},
            {"label": "I research, size positions and review regularly", "score": 4},
        ],
    },
    {
        "id": "horizon_attitude",
        "prompt": "If an investment needed another three years to recover, how would you feel?",
        "options": [
            {"label": "Unacceptable", "score": 0},
            {"label": "Very difficult to accept", "score": 1},
            {"label": "Tolerable", "score": 2},
            {"label": "Acceptable if the thesis is intact", "score": 3},
            {"label": "Fine; I invest for the long term", "score": 4},
        ],
    },
]


def _age_capacity(age: int) -> float:
    if age <= 30:
        return 95
    if age <= 40:
        return 85
    if age <= 50:
        return 68
    if age <= 60:
        return 50
    if age <= 70:
        return 32
    return 20


def _horizon_capacity(years: float) -> float:
    if years >= 10:
        return 95
    if years >= 7:
        return 82
    if years >= 4:
        return 65
    if years >= 2:
        return 42
    return 20


def _emergency_capacity(months: float) -> float:
    if months >= 12:
        return 95
    if months >= 9:
        return 82
    if months >= 6:
        return 68
    if months >= 3:
        return 42
    return 15


def _surplus_capacity(surplus: float, income: float) -> float:
    ratio = surplus / income if income else 0
    if ratio >= 0.30:
        return 95
    if ratio >= 0.20:
        return 82
    if ratio >= 0.10:
        return 64
    if ratio >= 0.05:
        return 42
    return 22


_OBLIGATIONS = {"none": 95, "low": 82, "moderate": 62, "high": 38, "very_high": 18}
_LIQUIDITY = {"low": 92, "medium": 62, "high": 30}


def compute_capacity(profile: dict[str, Any]) -> tuple[float, list[dict]]:
    income = float(profile.get("annual_income") or 0)
    surplus = float(profile.get("investable_surplus") or 0)
    liabilities = float(profile.get("liabilities") or 0)
    components = [
        {"name": "Age", "score": _age_capacity(int(profile.get("age") or 40)), "weight": 0.15},
        {"name": "Investment horizon", "score": _horizon_capacity(float(profile.get("horizon_years") or 0)), "weight": 0.25},
        {"name": "Emergency fund", "score": _emergency_capacity(float(profile.get("emergency_fund_months") or 0)), "weight": 0.20},
        {"name": "Investable surplus", "score": _surplus_capacity(surplus, income), "weight": 0.20},
        {"name": "Financial obligations", "score": _OBLIGATIONS.get(str(profile.get("obligations") or "moderate"), 50), "weight": 0.10},
        {"name": "Liquidity requirement", "score": _LIQUIDITY.get(str(profile.get("liquidity_need") or "medium"), 50), "weight": 0.10},
    ]
    score = sum(c["score"] * c["weight"] for c in components)
    if income > 0 and liabilities > 0:
        leverage = liabilities / income
        if leverage >= 2:
            score -= 12
            components.append({"name": "Liability penalty", "score": -12, "weight": 0.0})
        elif leverage >= 1:
            score -= 6
            components.append({"name": "Liability penalty", "score": -6, "weight": 0.0})
    return round(max(0, min(100, score)), 1), components


def compute_tolerance(answers: dict[str, int]) -> tuple[float | None, list[dict]]:
    components = []
    total = 0
    answered = 0
    for question in QUESTIONNAIRE:
        qid = question["id"]
        if qid not in answers:
            continue
        raw = answers[qid]
        try:
            score = int(raw)
        except (TypeError, ValueError):
            continue
        score = max(0, min(4, score))
        total += score
        answered += 1
        components.append({"question": question["prompt"], "id": qid, "score": score, "max": 4})
    if answered < 4:
        return None, components
    return round(total / (answered * 4) * 100, 1), components


def category_for_score(score: float) -> str:
    if score < 42:
        return "Conservative"
    if score < 68:
        return "Moderate"
    return "Aggressive"


def assess(profile: dict[str, Any]) -> dict:
    tolerance, tolerance_components = compute_tolerance(profile.get("risk_answers") or {})
    capacity, capacity_components = compute_capacity(profile)

    if tolerance is None:
        return {
            "tolerance_score": None,
            "capacity_score": capacity,
            "risk_category": "Incomplete",
            "overall_score": None,
            "explanation": (
                "Your risk tolerance questionnaire is incomplete. Answer at least four of the "
                "seven questions so willingness can be assessed separately from financial capacity."
            ),
            "tolerance_components": tolerance_components,
            "capacity_components": capacity_components,
            "methodology": "Tolerance requires a completed questionnaire; capacity uses objective profile fields.",
            "warnings": ["Do not treat a casual conversational statement as a substitute for the questionnaire."],
        }

    overall = round(tolerance * 0.48 + capacity * 0.52, 1)
    category = category_for_score(overall)
    warnings = []
    if capacity < 42 and category != "Conservative":
        category = "Conservative"
        warnings.append("Financial capacity is low, so the category is capped at Conservative despite stated willingness.")
    elif capacity < 68 and category == "Aggressive":
        category = "Moderate"
        warnings.append("Financial capacity does not support an Aggressive classification even though tolerance is high.")
    if tolerance < 32 and category != "Conservative":
        category = "Conservative"
        warnings.append("Stated willingness to accept loss is low, so a Conservative classification applies.")
    if profile.get("emergency_fund_months", 0) < 6:
        warnings.append("Emergency fund is below six months of expenses; build it before increasing equity risk.")
    if profile.get("horizon_years", 0) < 3:
        warnings.append("A horizon below three years is generally short for equity-heavy allocations.")

    drivers = sorted(capacity_components, key=lambda c: c["score"] * c.get("weight", 0))[:3]
    strengths = sorted(capacity_components, key=lambda c: c["score"] * c.get("weight", 0), reverse=True)[:2]
    explanation = (
        f"Your questionnaire-based risk tolerance is {tolerance:.0f}/100 and your objective financial "
        f"risk capacity is {capacity:.0f}/100. The blended assessment places you in the {category} "
        f"category. Capacity constrains the result: willingness can raise the category, but it cannot "
        f"override a weak emergency fund, short horizon, high obligations or low surplus."
    )
    return {
        "tolerance_score": tolerance,
        "capacity_score": capacity,
        "risk_category": category,
        "overall_score": overall,
        "explanation": explanation,
        "tolerance_components": tolerance_components,
        "capacity_components": capacity_components,
        "key_constraints": [
            {"name": c["name"], "score": c["score"]} for c in drivers if c["score"] < 60
        ],
        "strengths": [{"name": c["name"], "score": c["score"]} for c in strengths],
        "warnings": warnings,
        "methodology": (
            "Risk tolerance is measured only through the explicit questionnaire. Risk capacity is "
            "calculated deterministically from age, horizon, emergency fund, surplus, obligations, "
            "liquidity needs and leverage. The blended score is 48% tolerance and 52% capacity."
        ),
        "disclaimer": (
            "This is a structured risk classification, not personalised investment advice or a "
            "guarantee of suitability. Review and correct your profile at any time."
        ),
    }
