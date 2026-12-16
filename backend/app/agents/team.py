from __future__ import annotations

"""Specialist agent role catalog and deterministic router for the advisory team.

The advisory workflow remains deterministic-first: specialist roles select and
annotate which tool domains are relevant to a question. They are not independent
uncontrolled agents and never receive another user's data.
"""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class SpecialistAgent:
    name: str
    role: str
    description: str
    intents: tuple[str, ...]
    tools: tuple[str, ...]


SPECIALIST_AGENTS: tuple[SpecialistAgent, ...] = (
    SpecialistAgent(
        name="PortfolioAnalystAgent",
        role="Portfolio and market analyst",
        description="Reviews holdings, valuation, allocation, performance, market quotes and portfolio concentration.",
        intents=("portfolio", "stock", "market"),
        tools=(
            "get_portfolio_holdings", "get_portfolio_performance",
            "get_current_stock_price", "market_indices",
        ),
    ),
    SpecialistAgent(
        name="RiskSpecialistAgent",
        role="Risk and suitability specialist",
        description="Assesses stock risk, portfolio risks, concentration and investor suitability.",
        intents=("risk", "portfolio", "stock"),
        tools=("analyze_stock_risk", "get_portfolio_holdings"),
    ),
    SpecialistAgent(
        name="ResearchAnalystAgent",
        role="Fundamentals and news research analyst",
        description="Evaluates fundamentals, research classifications, news and report evidence.",
        intents=("stock", "news", "research"),
        tools=(
            "get_company_financial_metrics", "generate_stock_recommendation",
            "retrieve_company_news", "retrieve_annual_report",
        ),
    ),
    SpecialistAgent(
        name="ReportRAGAgent",
        role="AgenticRAG document specialist",
        description="Retrieves cited passages from user annual reports with latest-FY priority.",
        intents=("reports",),
        tools=("retrieve_annual_report",),
    ),
    SpecialistAgent(
        name="InvestmentSchemesAgent",
        role="Scheme comparison specialist",
        description="Compares investment schemes against risk profile, horizon and liquidity needs.",
        intents=("schemes",),
        tools=("compare_investment_schemes",),
    ),
    SpecialistAgent(
        name="MutualFundAgent",
        role="Mutual fund portfolio specialist",
        description="Reviews mutual-fund holdings, returns, XIRR, expense, overlap and suitability flags.",
        intents=("mutual_funds",),
        tools=("get_mutual_fund_summary",),
    ),
    SpecialistAgent(
        name="FinancialHealthAgent",
        role="Financial health and allocation specialist",
        description="Reviews net worth, asset allocation, ratios, liquidity, insurance and gold allocation against guidelines.",
        intents=("wealth",),
        tools=("get_financial_health_summary",),
    ),
    SpecialistAgent(
        name="RetirementPlannerAgent",
        role="Retirement planning specialist",
        description="Evaluates retirement projections, spouse income duration, pension and corpus adequacy.",
        intents=("retirement",),
        tools=("get_retirement_projection",),
    ),
    SpecialistAgent(
        name="InsuranceSpecialistAgent",
        role="Insurance coverage specialist",
        description="Reviews health/life protection cover, premiums, ULIP/endowment values and coverage gaps.",
        intents=("insurance",),
        tools=("get_insurance_coverage",),
    ),
    SpecialistAgent(
        name="AssetsAndPropertyAgent",
        role="Assets, property and gold specialist",
        description="Reviews other assets, gold valuations, property equity, unlisted/business investments and loans.",
        intents=("assets", "properties", "loans", "gold"),
        tools=(
            "get_other_assets_summary", "get_property_summary", "get_loan_summary",
            "get_current_gold_rate",
        ),
    ),
)

_BY_INTENT: dict[str, list[str]] = {}
for _agent in SPECIALIST_AGENTS:
    for _intent in _agent.intents:
        _BY_INTENT.setdefault(_intent, []).append(_agent.name)


def select_specialists(intents: list[str]) -> list[str]:
    selected: list[str] = []
    for intent in intents:
        for name in _BY_INTENT.get(intent, []):
            if name not in selected:
                selected.append(name)
    if not selected:
        selected.append("PortfolioAnalystAgent")
    return selected


def specialist_catalog() -> list[dict]:
    output = []
    for agent in SPECIALIST_AGENTS:
        item = asdict(agent)
        item["intents"] = list(item["intents"])
        item["tools"] = list(item["tools"])
        output.append(item)
    return output
