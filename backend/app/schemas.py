from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=200)
    name: str = Field(min_length=2, max_length=100)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def normalise_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or "." not in value.split("@")[-1]:
            raise ValueError("Enter a valid email address")
        return value


class LoginRequest(BaseModel):
    email: str
    password: str


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=5, max_length=200)

    @field_validator("email")
    @classmethod
    def normalise_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or "." not in value.split("@")[-1]:
            raise ValueError("Enter a valid email address")
        return value


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=16, max_length=512)
    new_password: str = Field(min_length=8, max_length=128)


class UserOut(BaseModel):
    id: str
    email: str
    name: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class ProfileInput(BaseModel):
    age: int = Field(ge=18, le=100)
    annual_income: float = Field(ge=0)
    investable_surplus: float = Field(ge=0)
    goals: list[str] = Field(default_factory=list)
    horizon_years: float = Field(ge=0, le=60)
    emergency_fund_months: float = Field(ge=0, le=60)
    obligations: Literal["none", "low", "moderate", "high", "very_high"] = "low"
    existing_investments: float = Field(default=0, ge=0)
    liabilities: float = Field(default=0, ge=0)
    experience: Literal["none", "beginner", "intermediate", "advanced"] = "beginner"
    liquidity_need: Literal["low", "medium", "high"] = "medium"
    risk_answers: dict[str, int] = Field(default_factory=dict)

    @field_validator("investable_surplus")
    @classmethod
    def surplus_not_above_income(cls, value: float, info):
        income = info.data.get("annual_income")
        if income is not None and value > income:
            raise ValueError("Investable surplus cannot exceed annual income")
        return value


class HoldingInput(BaseModel):
    symbol: str = Field(min_length=1, max_length=30)
    exchange: Literal["NSE", "BSE"] = "NSE"
    quantity: float = Field(gt=0)
    avg_price: float = Field(gt=0)
    purchase_date: str | None = None
    sector: str | None = None

    @field_validator("symbol")
    @classmethod
    def normalise_symbol(cls, value: str) -> str:
        value = value.strip().upper().replace(".NS", "").replace(".BO", "")
        if not all(ch.isalnum() or ch in {"&", "-", "_"} for ch in value):
            raise ValueError("Symbol contains invalid characters")
        return value


class HoldingUpdate(BaseModel):
    quantity: float | None = Field(default=None, gt=0)
    avg_price: float | None = Field(default=None, gt=0)
    purchase_date: str | None = None
    sector: str | None = None


class SellRequest(BaseModel):
    quantity: float = Field(gt=0)
    sale_price: float = Field(gt=0)
    sale_date: str | None = None


class BulkDeleteRequest(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=5000)


class SymbolMapRequest(BaseModel):
    source_symbol: str = Field(min_length=1, max_length=40)
    canonical_symbol: str = Field(min_length=1, max_length=40)
    canonical_label: str | None = Field(default=None, max_length=120)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None


class ReportFetchRequest(BaseModel):
    financial_year: str = Field(pattern=r"^FY\d{4}(-\d{2,4})?$")
    source_url: str


class ReportSyncEntry(BaseModel):
    financial_year: str = Field(pattern=r"^FY\d{4}(-\d{2,4})?$")
    source_url: str = Field(min_length=8, max_length=2000)
    title: str | None = None
    report_type: str | None = None


class ReportSyncRequest(BaseModel):
    reports: list[ReportSyncEntry] | None = None
    years: int | None = Field(default=None, ge=1, le=10)


class AccountDeleteRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class ApiMessage(BaseModel):
    message: str


class MutualFundInput(BaseModel):
    scheme_code: str | None = None
    scheme_name: str = Field(min_length=2, max_length=300)
    amc: str | None = None
    category: str | None = None
    plan_type: str | None = None
    option_type: str | None = None
    folio: str | None = None
    folio_masked: str | None = None
    folio_hash: str | None = None
    units: float | None = Field(default=None, ge=0)
    avg_nav: float | None = Field(default=None, ge=0)
    current_nav: float | None = Field(default=None, ge=0)
    invested_amount: float | None = Field(default=None, ge=0)
    current_value: float | None = Field(default=None, ge=0)
    sip_amount: float | None = Field(default=None, ge=0)
    sip_frequency: str | None = None
    purchase_date: str | None = None
    expense_ratio: float | None = Field(default=None, ge=0, le=10)
    benchmark: str | None = None
    fund_manager: str | None = None
    exit_load_pct: float | None = Field(default=None, ge=0, le=20)
    holdings: list[str] | None = None
    notes: str | None = None


class MutualFundCommitRequest(BaseModel):
    funds: list[dict] = Field(default_factory=list)


class InsurancePolicyInput(BaseModel):
    policy_type: Literal[
        "health", "family_floater", "critical_illness", "personal_accident",
        "term_life", "whole_life", "ulip", "endowment", "money_back", "annuity", "other",
    ] = "health"
    name: str = Field(min_length=1, max_length=200)
    provider: str | None = Field(default=None, max_length=200)
    identifier: str | None = Field(default=None, max_length=120)
    insured_amount: float = Field(ge=0)
    premium_amount: float = Field(default=0, ge=0)
    premium_frequency: Literal["monthly", "quarterly", "half-yearly", "annual"] = "annual"
    invested_amount: float = Field(default=0, ge=0)
    current_value: float = Field(default=0, ge=0)
    maturity_value: float | None = Field(default=None, ge=0)
    maturity_date: str | None = None
    insured_members: list[str] = Field(default_factory=list)
    start_date: str | None = None
    renewal_date: str | None = None
    notes: str | None = None
    details: dict = Field(default_factory=dict)


class OtherAssetInput(BaseModel):
    asset_type: Literal[
        "fd", "online_fd", "savings", "epf", "ppf", "vpf", "ulip", "gold", "unlisted_shares",
        "hospital_investment", "commercial_investment", "real_estate", "other",
    ]
    name: str = Field(min_length=2, max_length=200)
    institution: str | None = None
    identifier: str | None = None
    invested_amount: float | None = Field(default=None, ge=0)
    current_value: float | None = Field(default=None, ge=0)
    details: dict = Field(default_factory=dict)


class PropertyInput(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    property_type: str = "other"
    location: str | None = None
    address: str | None = None
    ownership_type: str = "self"
    ownership_pct: float = Field(default=100, ge=0, le=100)
    purchase_date: str | None = None
    purchase_price: float | None = Field(default=None, ge=0)
    acquisition_costs: float | None = Field(default=None, ge=0)
    current_value: float | None = Field(default=None, ge=0)
    valuation_date: str | None = None
    valuation_source: str | None = None
    occupancy: str = "self_occupied"
    monthly_rent: float | None = Field(default=None, ge=0)
    annual_maintenance: float | None = Field(default=None, ge=0)
    outstanding_loan: float | None = Field(default=None, ge=0)
    notes: str | None = None
    land_area: float | None = Field(default=None, ge=0)
    land_unit: str | None = None
    land_classification: str | None = None
    irrigation: str | None = None
    current_usage: str | None = None
    value_per_unit: float | None = Field(default=None, ge=0)
    linked_loan_id: str | None = None
    valuation_notes: str | None = None


class BrokerImportCommit(BaseModel):
    broker: str = Field(min_length=1, max_length=40)
    investment_type: Literal["equity", "mutual_funds", "both"] = "both"
    broker_account_label: str = Field(default="Primary", max_length=120)
    broker_account_identifier: str | None = Field(default=None, max_length=120)
    statement_date: str | None = None
    file_hash: str | None = Field(default=None, max_length=128)
    filename: str | None = Field(default=None, max_length=300)
    detected_format: str | None = None
    stock_drafts: list[dict] = Field(default_factory=list)
    mf_drafts: list[dict] = Field(default_factory=list)
    transaction_drafts: list[dict] = Field(default_factory=list)
    close_missing: bool = False
    allow_duplicate: bool = False
    warnings: list[str] = Field(default_factory=list)


class LoanInput(BaseModel):
    loan_type: Literal["home", "personal", "vehicle", "education", "business", "other"]
    lender: str | None = None
    loan_account: str | None = None
    original_amount: float | None = Field(default=None, ge=0)
    outstanding_principal: float = Field(ge=0)
    interest_rate: float = Field(ge=0, le=60)
    rate_type: Literal["fixed", "floating", "unknown"] = "unknown"
    start_date: str | None = None
    maturity_date: str | None = None
    remaining_tenure_months: int | None = Field(default=None, ge=0, le=600)
    emi_amount: float | None = Field(default=None, ge=0)
    emi_frequency: str = "monthly"
    prepayment_terms: str | None = None
    foreclosure_charges: str | None = None
    collateral: str | None = None


class ChildGoalInput(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    age: int = Field(default=0, ge=0, le=50)
    dependent: bool = True
    education_cost: float = Field(default=0, ge=0)
    foreign_studies_cost: float = Field(default=0, ge=0)
    foreign_travel_cost: float = Field(default=0, ge=0)
    marriage_cost: float = Field(default=0, ge=0)
    notes: str | None = Field(default=None, max_length=500)


class RetirementProfileInput(BaseModel):
    current_age: int = Field(ge=18, le=100)
    retirement_age: int = Field(ge=30, le=90)
    monthly_income: float = Field(ge=0)
    income_growth_pct: float = Field(default=6, ge=0, le=30)
    monthly_expenses: float = Field(ge=0)
    retirement_monthly_expenses: float | None = Field(default=None, ge=0)
    current_retirement_savings: float = Field(default=0, ge=0)
    monthly_retirement_contribution: float | None = Field(default=None, ge=0)
    spouse_age: int | None = Field(default=None, ge=18, le=100)
    spouse_retirement_age: int | None = Field(default=None, ge=30, le=90)
    spouse_monthly_income: float = Field(default=0, ge=0)
    spouse_income_growth_pct: float = Field(default=6, ge=0, le=30)
    spouse_income_in_retirement: bool = False
    spouse_income_inflation_adjusted: bool = True
    spouse_income_duration_years: int | None = Field(default=None, ge=1, le=80)
    children: list[ChildGoalInput] = Field(default_factory=list, max_length=20)
    life_expectancy: int = Field(default=85, ge=60, le=110)
    dependants: int = Field(default=0, ge=0, le=20)
    desired_lifestyle: str = "Comfortable"
    inflation_pct: float = Field(default=5, ge=0, le=20)
    pre_retirement_return_pct: float = Field(default=10, ge=0, le=30)
    post_retirement_return_pct: float = Field(default=7, ge=0, le=20)
    withdrawal_rate_pct: float = Field(default=4, ge=1, le=15)


class PensionSchemeInput(BaseModel):
    owner: Literal["self", "spouse", "child", "family", "other"] = "self"
    scheme_type: Literal["eps", "nps", "government", "employer", "annuity", "apy", "other"]
    name: str = Field(min_length=2, max_length=200)
    provider: str | None = None
    identifier: str | None = None
    current_balance: float | None = Field(default=None, ge=0)
    monthly_contribution: float | None = Field(default=None, ge=0)
    employer_contribution: float | None = Field(default=None, ge=0)
    commencement_date: str | None = None
    expected_monthly_pension: float | None = Field(default=None, ge=0)
    pension_type: Literal["guaranteed", "variable", "unknown"] = "unknown"
    inflation_adjusted: bool = False
    annuity_options: str | None = None
    expected_lumpsum: float | None = Field(default=None, ge=0)
    notes: str | None = None


class UlipPolicyInput(BaseModel):
    provider: str = Field(min_length=2, max_length=200)
    policy_name: str = Field(min_length=2, max_length=200)
    policy_number: str | None = Field(default=None, max_length=120)
    start_date: str | None = None
    maturity_date: str | None = None
    premium_amount: float | None = Field(default=None, ge=0)
    premium_frequency: Literal["monthly", "quarterly", "half-yearly", "annual", "single"] = "annual"
    total_invested_amount: float | None = Field(default=None, ge=0)
    policy_status: Literal["Active", "Matured", "Surrendered"] = "Active"
    notes: str | None = Field(default=None, max_length=1000)


class UlipFundInput(BaseModel):
    fund_name: str = Field(min_length=2, max_length=200)
    fund_code: str | None = Field(default=None, max_length=80)
    scheme_identifier: str | None = Field(default=None, max_length=200)
    nav: float | None = Field(default=None, ge=0)
    nav_date: str | None = None
    units: float = Field(ge=0)
    investment_amount: float | None = Field(default=None, ge=0)
