export type DataType =
  | "delayed"
  | "simulated"
  | "unavailable"
  | "historical"
  | "provider_news"
  | "provider_aggregated"
  | "illustrative_demo"
  | "user_supplied_document"
  | "calculated"
  | string;

export interface User {
  id: string;
  email: string;
  name: string;
}

export interface Quote {
  symbol: string;
  exchange: string;
  yahoo_symbol?: string;
  price: number | null;
  prev_close: number | null;
  change: number | null;
  change_pct: number | null;
  volume: number | null;
  currency: string;
  as_of: string | null;
  fetched_at: string;
  source: string;
  data_type: DataType;
  is_live: boolean;
  is_stale: boolean;
  is_simulated: boolean;
  status: string;
  note: string;
}

export interface QuoteMeta {
  source: string;
  data_type: DataType;
  as_of: string | null;
  fetched_at: string;
  is_stale: boolean;
  is_simulated: boolean;
  status: string;
  note: string;
}

export interface HoldingItem {
  id: string;
  symbol: string;
  exchange: string;
  company_name?: string | null;
  isin?: string | null;
  broker?: string;
  broker_account_id?: string | null;
  broker_account_label?: string | null;
  sector: string;
  quantity: number;
  avg_price: number;
  purchase_date: string | null;
  invested: number;
  price: number | null;
  market_value: number | null;
  unrealized_pnl: number | null;
  unrealized_pnl_pct: number | null;
  day_change_pct: number | null;
  day_pnl: number | null;
  weight_pct: number | null;
  statement_date?: string | null;
  statement_price?: number | null;
  statement_value?: number | null;
  statement_pnl?: number | null;
  valuation_source?: string;
  quote: QuoteMeta;
}

export interface PortfolioSummary {
  total_invested: number;
  total_market_value: number;
  unrealized_pnl: number;
  unrealized_pnl_pct: number | null;
  day_change_value: number;
  holdings_count: number;
  priced_count: number;
  coverage_pct: number;
  unavailable_count: number;
  realized_pnl?: number;
  total_pnl?: number;
}

export interface AllocationSlice {
  symbol?: string;
  sector?: string;
  asset_class?: string;
  value: number | null;
  weight_pct: number | null;
  brokers?: {
    broker: string;
    broker_account_label?: string | null;
    quantity?: number;
    avg_price?: number;
    market_value?: number | null;
    weight_pct?: number | null;
  }[];
}

export interface Portfolio {
  items: HoldingItem[];
  summary: PortfolioSummary;
  allocation: {
    by_stock: AllocationSlice[];
    by_sector: AllocationSlice[];
    by_asset_class: AllocationSlice[];
    note: string;
  };
  concentration: {
    top_holding_pct: number | null;
    top_three_pct: number | null;
    hhi: number | null;
    level: string;
    warnings: string[];
    note: string;
  };
  data_status: {
    priced_count: number;
    unavailable_count: number;
    stale_count: number;
    simulated_count: number;
    checked_at: string;
    note: string;
  };
  benchmark: {
    available: boolean;
    benchmark?: string;
    benchmark_return_pct?: number;
    portfolio_return_pct?: number;
    difference_pct?: number;
    source?: string;
    data_type?: DataType;
    is_simulated?: boolean;
    note: string;
  };
  realized_gains?: RealizedGain[];
}

export interface RealizedGain {
  id: string;
  symbol: string;
  exchange: string;
  quantity: number;
  avg_price: number;
  sale_price: number;
  realized_pnl: number;
  sale_date: string;
}

export interface RiskComponent {
  name?: string;
  question?: string;
  id?: string;
  score: number;
  weight?: number;
  max?: number;
}

export interface RiskAssessment {
  tolerance_score: number | null;
  capacity_score: number | null;
  risk_category: string;
  overall_score: number | null;
  explanation: string;
  tolerance_components: RiskComponent[];
  capacity_components: RiskComponent[];
  key_constraints?: { name: string; score: number }[];
  strengths?: { name: string; score: number }[];
  warnings: string[];
  methodology: string;
  disclaimer?: string;
}

export interface InvestorProfile {
  user_id?: string;
  age: number;
  annual_income: number;
  investable_surplus: number;
  goals: string[];
  horizon_years: number;
  emergency_fund_months: number;
  obligations: string;
  existing_investments: number;
  liabilities: number;
  experience: string;
  liquidity_need: string;
  risk_answers: Record<string, number>;
  risk_category?: string;
  updated_at?: string;
}

export interface RiskQuestionOption {
  label: string;
  score: number;
}

export interface RiskQuestion {
  id: string;
  prompt: string;
  options: RiskQuestionOption[];
}

export interface ProfileResponse {
  profile: InvestorProfile | null;
  assessment: RiskAssessment | null;
  questionnaire: RiskQuestion[];
}

export interface NewsItem {
  symbol: string;
  title: string;
  summary: string;
  published_at: string;
  source: string;
  url: string | null;
  sentiment: "positive" | "negative" | "neutral";
  severity: "high" | "medium" | "low";
  category: string;
  impact: string;
  is_demo: boolean;
  data_type: DataType;
  source_note?: string;
}

export interface StockRiskItem {
  id: string;
  category: string;
  description: string;
  severity: "high" | "medium" | "low" | "monitor";
  evidence: string;
  source: string;
  period: string | null;
  potential_impact: string;
  monitoring_action: string;
}

export interface StockRisk {
  symbol: string;
  company_name: string;
  sector: string;
  risk_score: number | null;
  risk_classification: string;
  risks: StockRiskItem[];
  risk_categories: string[];
  data_freshness: Record<string, string | null>;
  disclaimer: string;
}

export interface Recommendation {
  symbol: string;
  company_name: string;
  sector: string;
  classification: string;
  classification_meaning?: string;
  summary?: string;
  score: number;
  score_components?: { points: number; reason: string }[];
  confidence: string;
  rationale: string[];
  fundamental_analysis: {
    evidence: string[];
    period: string | null;
    source: string;
    data_type: DataType;
    available_metrics: string[];
    missing_metrics: string[];
  };
  valuation_analysis: {
    pe: number | null;
    pb: number | null;
    dividend_yield: number | null;
    note: string;
  };
  risk_analysis: { score: number; classification: string; categories: string[] };
  news_impact: { negative_count: number; positive_count: number; note: string };
  investor_suitability: string;
  monitoring_conditions: string[];
  next_steps?: string[];
  caveats?: string[];
  data_quality?: {
    status: string;
    issues: string[];
    quote_ok: boolean;
    fundamentals_verified: boolean;
    fundamentals_data_type: string;
    available_metric_count: number;
    symbol_status: string;
    successors: string[];
  } | null;
  data_freshness: Record<string, string | boolean | null>;
  sources: string[];
  disclaimer: string;
  is_research_classification: boolean;
  trade_execution: string;
}

export interface Fundamentals {
  symbol: string;
  exchange: string;
  company_name: string;
  sector: string;
  currency: string;
  period: string | null;
  source: string;
  data_type: DataType;
  fetched_at: string;
  values: Record<string, number | null>;
  available: string[];
  missing: string[];
  metric_details: Record<
    string,
    { label: string; unit: string; period: string | null; source: string; data_type: DataType }
  >;
  trends: {
    period: string;
    revenue_crore: number | null;
    net_profit_crore: number | null;
    ebitda_crore: number | null;
  }[];
  notes: string[];
}

export interface Analysis {
  symbol: string;
  exchange: string;
  company_name: string;
  sector: string;
  quote: Quote;
  fundamentals: Fundamentals;
  risk: StockRisk;
  recommendation: Recommendation;
  news: {
    symbol: string;
    items: NewsItem[];
    count: number;
    negative_count: number;
    high_severity_count: number;
    source: string;
    status: string;
    note: string | null;
    fetched_at: string;
  };
  disclaimer: string;
}

export interface DashboardBrokerRow {
  id: string;
  source_symbol: string | null;
  symbol: string | null;
  broker: string;
  broker_account_label: string | null;
  quantity: number | null;
  avg_price: number | null;
  statement_date: string | null;
}

export interface DashboardHolding {
  symbol: string;
  exchange: string;
  source_symbols?: string[];
  brokers?: string[];
  broker_count?: number;
  broker_rows?: DashboardBrokerRow[];
  holding_ids?: string[];
  sector: string;
  weight_pct: number | null;
  quantity?: number | null;
  avg_price?: number | null;
  price: number | null;
  market_value: number | null;
  unrealized_pnl_pct: number | null;
  risk_score: number | null;
  risk_classification: string;
  recommendation: string;
  confidence: string;
  suitability: string;
  rationale: string[];
  summary?: string | null;
  quote_data_type: DataType;
  fundamentals_data_type: DataType;
  fundamentals_source: string;
  period: string | null;
  symbol_status?: string;
  successors?: string[];
  data_quality?: {
    status: string;
    issues: string[];
    quote_ok: boolean;
    fundamentals_verified: boolean;
    fundamentals_data_type: string;
    available_metric_count: number;
    symbol_status: string;
    successors: string[];
  } | null;
  negative_news_count: number;
  review_reasons?: string[];
}

export interface Scheme {
  id: string;
  name: string;
  category: string;
  return_range: string;
  return_type: string;
  capital_protection: string;
  credit_risk: string;
  interest_rate_risk: string;
  liquidity: string;
  lock_in: string;
  tax_treatment: string;
  min_horizon_years: number;
  risk_level: string;
  suitability: string[];
  source: string;
  notes: string;
  indicative_return_low: number;
  indicative_return_high: number;
  suitability_score: number;
  suitability_label: string;
  suitability_reasons: string[];
  warnings: string[];
  projection: {
    amount: number;
    horizon_years: number;
    estimated_low_value: number;
    estimated_high_value: number;
    basis: string;
  } | null;
}

export interface SchemesResponse {
  schemes: Scheme[];
  count: number;
  profile_context: Record<string, unknown>;
  as_of: string;
  methodology: string;
  disclaimer: string;
}

export interface Dashboard {
  as_of: string;
  investor: {
    name: string | null;
    risk_category: string | null;
    tolerance_score: number | null;
    capacity_score: number | null;
    profile_complete: boolean;
    horizon_years: number | null;
    goals: string[];
  };
  kpis: PortfolioSummary & {
    holdings_count: number;
    review_required_count: number;
    buy_candidate_count: number;
    hold_count: number;
    negative_news_count: number;
    high_risk_count: number;
  };
  allocation: Portfolio["allocation"];
  concentration: Portfolio["concentration"];
  benchmark: Portfolio["benchmark"];
  holdings: DashboardHolding[];
  risk_distribution: Record<string, number>;
  review_required: DashboardHolding[];
  buy_candidates: DashboardHolding[];
  hold_assessments: DashboardHolding[];
  news: {
    items: NewsItem[];
    immediate_review: NewsItem[];
    immediate_review_count: number;
    negative_count: number;
    per_symbol: { symbol: string; count: number; negative_count: number; high_severity_count: number; status: string }[];
  };
  financial_indicators: {
    symbol: string;
    sector: string;
    period: string | null;
    data_type: DataType;
    source: string;
    values: Record<string, number | null>;
  }[];
  symbol_mappings?: { source_symbol: string; canonical_symbol: string }[];
  scheme_comparison: {
    schemes: Scheme[];
    methodology: string;
    as_of: string;
  };
  market_indices: {
    symbol: string;
    name: string;
    price: number | null;
    change_pct: number | null;
    source: string;
    data_type: DataType;
    is_simulated: boolean;
    is_stale?: boolean;
    fetched_at: string;
  }[];
  data_status: Portfolio["data_status"] & {
    sources: { name: string; status: string; detail: string }[];
    quote_policy: string;
    coverage?: {
      fundamentals_verified: number;
      fundamentals_partial: number;
      fundamentals_insufficient: number;
      illustrative_fundamentals: number;
      quote_delayed: number;
      quote_simulated: number;
      symbol_issues: number;
      provider_modes: { market: string; fundamentals: string; news: string };
      warnings: string[];
    };
  };
  disclaimer: string;
}

export interface ChatCitation {
  label: string;
  source: string;
  period: string | null;
  data_type: string | null;
  url: string | null;
}

export interface ChatResponse {
  answer: string;
  citations: ChatCitation[];
  tools_used: string[];
  intents: string[];
  specialists?: string[];
  errors: string[];
  llm_provider: string;
  llm_error: string | null;
  profile_category: string | null;
  conversation_id: string;
  disclaimer: string;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  citations?: ChatCitation[];
  created_at?: string;
}

export interface ReportItem {
  id: string;
  symbol: string;
  exchange: string;
  financial_year: string;
  filename: string;
  sha256: string;
  size_bytes: number;
  source_url: string | null;
  status: string;
  extracted_chars: number;
  uploaded_at: string;
  metadata: Record<string, unknown>;
  cache_valid: boolean;
  cache_status: string;
}

export type LongTermCategory = "large" | "mid" | "small";

export interface LongTermComponent {
  key: string;
  label: string;
  max: number;
  points: number | null;
  detail: string;
}

export interface LongTermScenario {
  value: number;
  assumptions: string;
}

export interface LongTermScenarios {
  optimistic: LongTermScenario;
  base: LongTermScenario;
  pessimistic: LongTermScenario;
}

export interface LongTermStrategy {
  suggested_entry_price: number | null;
  timing: string;
  buy_immediately: boolean;
  accumulation: string;
  holding_period: string;
  quarterly_monitoring: string[];
  downside_scenarios: string[];
}

export interface LongTermStock {
  symbol: string;
  company_name: string;
  exchange: string;
  sector: string;
  industry: string;
  market_cap_crore: number | null;
  category: string;
  price: number | null;
  quote_data_type: string | null;
  quote_as_of: string | null;
  fundamentals_data_type: string | null;
  period: string | null;
  source: string | null;
  eligible: boolean;
  issues: string[];
  score: number | null;
  data_coverage_pct: number;
  risk_level: string;
  risk_classification: string;
  risk_score: number | null;
  governance_status: string;
  highlight: string | null;
  investment_view: string;
  rationale: string[];
  key_risks: string[];
  score_components: LongTermComponent[];
  revenue_growth_3y: number | null;
  revenue_growth_5y: number | null;
  profit_growth_3y: number | null;
  profit_growth_5y: number | null;
  eps_growth_3y: number | null;
  roe: number | null;
  roce: number | null;
  debt_to_equity: number | null;
  operating_margin: number | null;
  net_margin: number | null;
  cfo: number | null;
  fcf: number | null;
  pe: number | null;
  pb: number | null;
  industry_pe: number | null;
  promoter_holding_pct: number | null;
  institutional_holding_pct: number | null;
  fii_dii_note: string;
  fair_value: number | null;
  entry_price: number | null;
  fair_pe: number | null;
  valuation_status: string;
  valuation_gap_pct: number | null;
  scenarios: LongTermScenarios | null;
  strategy: LongTermStrategy;
}

export interface LongTermScreen {
  generated_at: string;
  as_of: string;
  universe_size: number;
  scored_count: number;
  selected_total: number;
  counts: Record<LongTermCategory, number>;
  selection_notes: Record<string, string | null>;
  categories: Record<LongTermCategory, LongTermStock[]>;
  data_status: {
    verified_candidates: number;
    insufficient_or_excluded: number;
    screened_count?: number;
    timed_out?: boolean;
    build_timeout_seconds?: number;
    market_provider: string;
    fundamentals_provider: string;
    large_cap_threshold_crore: number;
    mid_cap_threshold_crore: number;
    small_cap_floor_crore: number;
    note?: string;
    notes: string[];
  };
  methodology: string;
  disclaimer: string;
}

export interface LongTermMutualFundComponent {
  key: string;
  label: string;
  max: number;
  points: number | null;
  detail: string;
}

export interface LongTermMutualFund {
  rank: number | null;
  scheme_code: string;
  scheme_name: string;
  category: string;
  plan_type: string;
  option_type: string;
  risk_level: string;
  latest_nav: number | null;
  latest_nav_date: string | null;
  returns: { "1y": number | null; "3y": number | null; "5y": number | null; "10y": number | null };
  cagr_3y: number | null;
  cagr_5y: number | null;
  volatility_pct: number | null;
  sharpe: number | null;
  sortino: number | null;
  max_drawdown_pct: number | null;
  rolling_3y_avg: number | null;
  rolling_3y_min: number | null;
  history_years: number | null;
  score: number | null;
  data_coverage_pct: number;
  eligible: boolean;
  research_label: string;
  rationale: string[];
  issues: string[];
  score_components: LongTermMutualFundComponent[];
  source: string;
}

export interface LongTermMutualFundScreen {
  generated_at: string;
  as_of?: string;
  universe_size: number;
  scored_count?: number;
  selected_total: number;
  funds: LongTermMutualFund[];
  methodology: string;
  data_status: {
    verified_count: number;
    unavailable_count: number;
    notes: string[];
  };
  disclaimer: string;
}

export interface LongTermIndustryCompany {
  rank: number;
  symbol: string;
  exchange: string;
  company_name: string;
  market_cap_crore: number | null;
  cap_classification: string | null;
  current_price: number | null;
  sector: string | null;
  industry: string | null;
  business_overview: string;
  revenue_growth: number | null;
  ebitda_growth: number | null;
  roe: number | null;
  roce: number | null;
  debt_to_equity: number | null;
  profitability_financial_strength: string;
  competitive_advantage: string;
  future_growth_opportunities: string;
  key_business_risks: string[];
  long_term_outlook: "Positive" | "Neutral" | "Negative" | string;
  outlook_note: string;
  fundamental_score: number | null;
  data_coverage_pct: number;
  valuation_status: string | null;
  risk_level: string | null;
  period: string | null;
  source: string | null;
  fundamentals_source: string | null;
  quote_source: string | null;
  quote_as_of: string | null;
  fundamentals_data_type: string | null;
  quote_data_type: string | null;
  data_quality?: { status: string; issues?: string[] } | null;
  eligible?: boolean;
  issues?: string[];
}

export interface LongTermIndustry {
  id: string;
  rank: number;
  name: string;
  short_name: string;
  description: string;
  outlook: string;
  evaluation_factors: Record<string, number>;
  selection_score: number;
  policy_drivers: string[];
  growth_drivers: string[];
  risks: string[];
  ai_rationale?: string | null;
  analysis_provider: string;
  companies: LongTermIndustryCompany[];
  company_count: number;
}

export interface LongTermIndustryOutlook {
  generated_at: string;
  as_of: string;
  last_updated_date: string;
  industry_count: number;
  company_count: number;
  industries: LongTermIndustry[];
  methodology: string;
  analysis_disclosure: string;
  data_status: {
    financial_provider?: string;
    market_provider?: string;
    verified_companies?: number;
    unavailable_or_partial_companies?: number;
    timed_out?: boolean;
    timeout_seconds?: number;
    notes: string[];
  };
  disclaimer: string;
}

export interface MutualFundReturns {
  "1y": number | null;
  "3y": number | null;
  "5y": number | null;
  "10y": number | null;
}

export interface MutualFundRiskMetrics {
  volatility_pct: number | null;
  sharpe: number | null;
  sortino: number | null;
  max_drawdown_pct: number | null;
  rolling_3y_avg: number | null;
  rolling_3y_min: number | null;
  annualized_return_pct: number | null;
  history_years: number | null;
  latest_nav_date: string | null;
}

export interface MutualFundAnalysis {
  id: string;
  scheme_code: string | null;
  scheme_name: string;
  amc: string | null;
  category: string | null;
  plan_type: string | null;
  option_type: string | null;
  folio_masked: string | null;
  broker: string;
  broker_account_id: string | null;
  broker_account_label: string | null;
  statement_date: string | null;
  import_id: string | null;
  source: string | null;
  reported_xirr: number | null;
  isin: string | null;
  units: number | null;
  avg_nav: number | null;
  current_nav: number | null;
  invested_amount: number | null;
  current_value: number | null;
  unrealized_pnl: number | null;
  absolute_return_pct: number | null;
  xirr_pct: number | null;
  sip_amount: number | null;
  sip_frequency: string | null;
  expense_ratio: number | null;
  expense_flag: boolean;
  exit_load_pct: number | null;
  benchmark: string | null;
  fund_manager: string | null;
  fund_risk_level: string;
  suitability: string;
  returns: MutualFundReturns;
  risk_metrics: MutualFundRiskMetrics;
  benchmark_return_3y: number | null;
  category_avg_3y: number | null;
  benchmark_note: string;
  overlaps: string[];
  data_available: boolean;
  nav_history_available: boolean;
  xirr_basis: string;
  nav_source: string;
  action: string;
  sip_action: string;
  redemption_action: string;
  rationale: string[];
  tax_note: string;
  scheme_key?: string;
  fund_ids?: string[];
  broker_count?: number;
  scheme_codes?: string[];
  broker_rows?: {
    fund_id: string;
    scheme_name: string;
    broker: string;
    broker_account_label: string | null;
    folio_masked: string | null;
    plan_type: string | null;
    option_type: string | null;
    units: number | null;
    avg_nav: number | null;
    current_nav: number | null;
    invested_amount: number | null;
    current_value: number | null;
    xirr_pct: number | null;
    statement_date: string | null;
  }[];
}

export interface MutualFundSummaryResponse {
  as_of: string;
  funds: MutualFundAnalysis[];
  consolidated_funds?: MutualFundAnalysis[];
  unique_count?: number;
  count: number;
  summary: {
    total_invested: number;
    current_value: number;
    unrealized_pnl: number;
    absolute_return_pct: number | null;
    xirr_pct: number | null;
    xirr_basis?: string;
    sip_monthly: number;
    high_expense_count: number;
    overlap_count: number;
    data_unavailable_count: number;
    nav_history_unavailable_count: number;
    broker_count?: number;
  };
  allocation: {
    by_category: { name: string; value: number; weight_pct: number }[];
    by_amc: { name: string; value: number; weight_pct: number }[];
    by_plan: { name: string; value: number; weight_pct: number }[];
    by_broker: { name: string; value: number; weight_pct: number }[];
    by_platform: { name: string; value: number; weight_pct: number }[];
    equity_pct: number;
    debt_pct: number;
    hybrid_pct: number;
    other_pct: number;
  };
  consolidated_by_scheme: ConsolidatedMutualFundScheme[];
  recommendations: {
    id: string;
    scheme_name: string;
    action: string;
    sip_action: string;
    redemption_action: string;
    rationale: string[];
    priority: string;
  }[];
  risk_profile: string | null;
  notes: string[];
  disclaimer: string;
}

export interface MutualFundDraft {
  scheme_code?: string | null;
  isin?: string | null;
  scheme_name: string;
  amc?: string | null;
  category?: string | null;
  plan_type?: string | null;
  option_type?: string | null;
  folio_masked?: string | null;
  folio_hash?: string | null;
  units?: number | null;
  avg_nav?: number | null;
  current_nav?: number | null;
  invested_amount?: number | null;
  current_value?: number | null;
  sip_amount?: number | null;
  sip_frequency?: string | null;
  purchase_date?: string | null;
  expense_ratio?: number | null;
  benchmark?: string | null;
  fund_manager?: string | null;
  exit_load_pct?: number | null;
  holdings?: string[];
  notes?: string | null;
  dedupe_key?: string;
  status?: string;
}

export interface MutualFundPreviewResponse {
  drafts: MutualFundDraft[];
  warnings: string[];
  format: string;
  count: number;
  note: string;
}

export interface OtherAssetRecord {
  id: string;
  asset_type: string;
  name: string;
  institution: string | null;
  identifier_masked: string | null;
  invested_amount: number | null;
  current_value: number | null;
  details: Record<string, any>;
  analytics?: Record<string, any>;
  created_at: string;
  updated_at: string;
}

export interface OtherAssetSummary {
  assets: OtherAssetRecord[];
  count: number;
  totals: Record<string, number>;
  by_type: { asset_type: string; label: string; current_value: number }[];
  notes: string[];
  as_of: string;
}

export interface UlipFund {
  id: string;
  policy_id: string;
  fund_name: string;
  fund_code: string | null;
  scheme_identifier: string | null;
  nav: number | null;
  nav_date: string | null;
  units: number;
  investment_amount: number | null;
  current_fund_value: number | null;
  allocation_pct: number;
  data_source: string;
  nav_status: string;
  nav_last_updated_at: string | null;
  verification_required: boolean;
  created_at: string;
  updated_at: string;
}

export interface UlipPolicy {
  id: string;
  provider: string;
  policy_name: string;
  policy_number_masked: string | null;
  start_date: string | null;
  maturity_date: string | null;
  premium_amount: number | null;
  premium_frequency: string;
  total_invested_amount: number | null;
  policy_status: "Active" | "Matured" | "Surrendered" | string;
  data_source: string;
  notes: string | null;
  fund_count: number;
  total_units: number;
  fund_invested_amount: number;
  total_current_value: number;
  unrealized_gain: number | null;
  unrealized_gain_pct: number | null;
  last_nav_date: string | null;
  last_nav_updated_at: string | null;
  verification_required_count: number;
  allocation_by_fund: { fund_id: string; fund_name: string; value: number; weight_pct: number }[];
  funds: UlipFund[];
  created_at: string;
  updated_at: string;
}

export interface UlipConsolidatedFund {
  fund_name: string;
  fund_code: string | null;
  scheme_identifier: string | null;
  total_units: number;
  investment_amount: number | null;
  current_value: number;
  weight_pct: number;
  nav: number | null;
  nav_date: string | null;
  data_source: string | null;
  nav_status: string | null;
  verification_required: boolean;
  policy_count: number;
  fund_count: number;
  last_nav_updated_at: string | null;
}

export interface UlipSummaryResponse {
  as_of: string;
  summary: {
    policy_count: number;
    provider_count: number;
    fund_count: number;
    active_policy_count: number;
    total_current_value: number;
    total_invested_amount: number | null;
    total_unrealized_gain: number | null;
    total_units: number;
    last_nav_date: string | null;
    last_nav_updated_at: string | null;
    verification_required_count: number;
    sample_policy_count: number;
  };
  nav_provider: { configured: boolean; source: string | null; note: string };
  policies: UlipPolicy[];
  consolidated_by_fund: UlipConsolidatedFund[];
  notes: string[];
}

export interface UlipRefreshResponse {
  results: {
    fund_id: string;
    policy_id: string;
    fund_name: string;
    fund_code: string | null;
    status: string;
    matched_by: string | null;
    nav_applied: number | null;
    nav_date: string | null;
    nav_preserved: number | null;
    message: string;
  }[];
  refreshed_count: number;
  failed_count: number;
  message: string;
  summary: UlipSummaryResponse;
}

export interface LoanRecord {
  id: string;
  lender: string | null;
  loan_type: string;
  loan_label?: string;
  loan_account_masked: string | null;
  original_amount: number | null;
  outstanding_principal: number;
  interest_rate: number;
  rate_type: string;
  start_date: string | null;
  maturity_date: string | null;
  remaining_tenure_months: number | null;
  emi_amount: number | null;
  emi_frequency: string;
  prepayment_terms: string | null;
  foreclosure_charges: string | null;
  collateral: string | null;
  remaining_months?: number | null;
  remaining_years?: number | null;
  emi_used?: number | null;
  total_interest_payable?: number | null;
  total_payment?: number | null;
  amortization?: { year: number; interest: number; principal: number; balance: number }[];
}

export interface LoanRecommendation {
  priority: string;
  action: string;
  reason: string;
  detail: string;
  tax_impact: string;
  timeframe: string;
}

export interface LoanSummaryResponse {
  as_of: string;
  loans: LoanRecord[];
  count: number;
  summary: {
    total_outstanding: number;
    total_monthly_emi: number;
    weighted_average_rate_pct: number | null;
    total_estimated_interest: number;
    debt_to_asset_pct: number | null;
    debt_to_income_ratio: number | null;
    emi_to_income_pct: number | null;
    by_type: Record<string, number>;
  };
  recommendations: LoanRecommendation[];
  notes: string[];
}

export interface ChildGoal {
  name?: string | null;
  age: number;
  dependent: boolean;
  education_cost: number;
  foreign_studies_cost: number;
  foreign_travel_cost: number;
  marriage_cost: number;
  notes?: string | null;
}

export interface RetirementProfile {
  current_age: number;
  retirement_age: number;
  monthly_income: number;
  income_growth_pct: number;
  monthly_expenses: number;
  retirement_monthly_expenses?: number | null;
  current_retirement_savings?: number | null;
  monthly_retirement_contribution?: number | null;
  spouse_age?: number | null;
  spouse_retirement_age?: number | null;
  spouse_monthly_income?: number | null;
  spouse_income_growth_pct?: number | null;
  spouse_income_in_retirement?: boolean;
  spouse_income_inflation_adjusted?: boolean;
  spouse_income_duration_years?: number | null;
  children?: ChildGoal[];
  number_of_children?: number;
  dependent_children?: number;
  life_expectancy: number;
  dependants: number;
  desired_lifestyle: string;
  inflation_pct: number;
  pre_retirement_return_pct: number;
  post_retirement_return_pct: number;
  withdrawal_rate_pct: number;
  updated_at?: string;
}

export interface PensionScheme {
  id: string;
  owner?: string;
  owner_label?: string;
  scheme_type: string;
  scheme_label: string;
  name: string;
  provider: string | null;
  identifier_masked: string | null;
  current_balance: number | null;
  monthly_contribution: number | null;
  employer_contribution: number | null;
  commencement_date: string | null;
  expected_monthly_pension: number | null;
  pension_type: string;
  inflation_adjusted: boolean;
  annuity_options: string | null;
  expected_lumpsum: number | null;
  notes: string | null;
}

export interface RetirementScenario {
  label: string;
  assumptions: {
    inflation_pct: number;
    pre_retirement_return_pct: number;
    post_retirement_return_pct: number;
    withdrawal_rate_pct: number;
    income_growth_pct: number;
    pension_inflation_adjusted: boolean;
    spouse_income_continues?: boolean;
    spouse_income_inflation_adjusted?: boolean;
  };
  future_monthly_expenses: number;
  first_year_annual_expense: number;
  required_corpus: number;
  projected_corpus: number;
  corpus_gap: number;
  monthly_investment_required: number;
  income_gap_monthly: number;
  corpus_depletion_age: number | null;
  corpus_lasts_to_life_expectancy: boolean;
  pension_annual: number;
  spouse_income_annual?: number;
  retirement_income_monthly?: number;
}

export interface SpouseIncomeSensitivity {
  monthly_income_at_retirement: number;
  annual_income_at_retirement: number;
  duration_years?: number | null;
  duration_text?: string;
  inflation_adjusted: boolean;
  required_corpus_without_spouse_income: number;
  corpus_gap_without_spouse_income: number;
  monthly_investment_required_without_spouse_income: number;
  depletion_age_without_spouse_income: number | null;
  note: string;
}

export interface ChildGoalPlanGoal {
  goal: string;
  label: string;
  target_age: number;
  years_to_goal: number;
  amount_today: number;
  future_cost: number;
  monthly_investment_required: number | null;
}

export interface ChildGoalPlan {
  index: number;
  name: string;
  age: number;
  dependent: boolean;
  goals: ChildGoalPlanGoal[];
  total_amount_today: number;
  total_future_cost: number;
  monthly_investment_required: number;
  notes?: string | null;
}

export interface ChildrenPlan {
  count: number;
  dependent_count: number;
  independent_count: number;
  total_goal_amount_today: number;
  total_future_cost: number;
  total_monthly_investment_required: number;
  immediate_cost_due_now: number;
  assumptions: {
    inflation_pct: number;
    pre_retirement_return_pct: number;
    goal_target_ages: Record<string, number>;
  };
  children: ChildGoalPlan[];
}

export interface RetirementPlan {
  inputs: Record<string, any>;
  sources: Record<string, any>;
  scenarios: Record<"conservative" | "moderate" | "optimistic", RetirementScenario>;
  base_case: RetirementScenario;
  spouse_income?: SpouseIncomeSensitivity | null;
  children_plan?: ChildrenPlan | null;
  five_year_corpus: number;
  ten_year_corpus: number;
  age_guidance: { stage: string; actions: string[] };
  notes: string[];
  disclaimer: string;
}

export interface RetirementResponse {
  profile: RetirementProfile | null;
  pensions: PensionScheme[];
  module_inputs: Record<string, any>;
  plan: RetirementPlan | null;
  message?: string;
}

export interface WealthRatio {
  key: string;
  label: string;
  value: number | null;
  unit: string;
  reference_range: string;
  assessment: string;
  explanation: string;
  recommended_action: string;
}

export interface WealthRecommendation {
  existing_investment: string;
  current_allocation: string;
  recommended_allocation: string;
  action: string;
  reason: string;
  tax_impact: string;
  exit_charges: string;
  priority: string;
  timeframe: string;
}

export interface WealthHealth {
  as_of: string;
  executive_summary?: {
    overall_summary: string;
    recommendation: string;
    summary_sentences: number;
    recommendation_sentences: number;
    allocation_bullets?: {
      asset_class: string;
      current_pct: number;
      target_pct: number;
      drift_pct: number;
      status: string;
      commentary: string;
    }[];
    allocation_opinion?: string;
    allocation_used_llm?: boolean;
    allocation_provider?: string;
    allocation_llm_error?: string | null;
    gold?: { value: number; weight_pct: number };
    basis: string;
  };
  investor: {
    name: string | null;
    age: number | null;
    retirement_age: number;
    risk_category: string;
    risk_category_3level: string | null;
    tolerance_score: number | null;
    capacity_score: number | null;
    overall_score: number | null;
    profile_complete: boolean;
    goals: string[];
    cashflow_source: string;
  };
  net_worth: {
    total_assets: number;
    total_liabilities: number;
    net_worth: number;
    financial_assets: number;
    non_financial_assets: number;
    liquid_assets: number;
    total_investments: number;
    monthly_income: number;
    own_monthly_income?: number;
    spouse_monthly_income?: number;
    estimated_monthly_dividend?: number;
    estimated_annual_dividend?: number;
    estimated_dividend_yield_pct?: number;
    dividend_yield_coverage_pct?: number;
    dividend_covered_holdings?: number;
    dividend_priced_holdings?: number;
    dividend_default_yield_pct?: number;
    dividend_note?: string;
    monthly_expenses: number;
    monthly_savings: number;
    monthly_emi: number;
    monthly_passive_income: number;
  };
  asset_breakdown: Record<string, number>;
  allocation: {
    detailed: { name: string; value: number; weight_pct: number }[];
    grouped_current: Record<string, number>;
    target: { targets: Record<string, number>; notes: string[] };
    comparison: { group: string; current_value: number; current_pct: number; target_pct: number; drift_pct: number }[];
  };
  ratios: WealthRatio[];
  health_score: number | null;
  health_grade: string;
  recommendations: WealthRecommendation[];
  age_guidance: { stage: string; actions: string[] };
  retirement: {
    profile_complete: boolean;
    base_case: RetirementScenario | null;
    scenarios: Record<string, RetirementScenario> | null;
    inputs?: Record<string, any> | null;
    spouse_income?: SpouseIncomeSensitivity | null;
    current_retirement_savings: number;
    monthly_pension_income: number;
    guaranteed_monthly_pension: number;
    variable_monthly_pension: number;
  };
  projections: {
    expected_return_pct: number;
    monthly_investment: number;
    current_financial_assets: number;
    five_year: number;
    ten_year: number;
    assumptions: string;
  };
  mutual_funds: MutualFundSummaryResponse;
  assets: OtherAssetSummary;
  insurance?: InsuranceSummary;
  ulip?: UlipSummaryResponse;
  properties: PropertySummary;
  loans: LoanSummaryResponse;
  pensions: PensionScheme[];
  equity: {
    summary: Record<string, number | null>;
    items?: Record<string, any>[];
    allocation: Record<string, any>;
    concentration: Record<string, any>;
    data_status: Record<string, any>;
  };
  data_sources: Record<string, any>;
  notes: string[];
  disclaimer: string;
}

export interface WealthSnapshot {
  id: string;
  as_of: string;
  net_worth: number;
  total_assets: number;
  total_liabilities: number;
  total_investments: number;
  data: Record<string, any>;
  created_at: string;
}

export interface AIPlan {
  used_llm: boolean;
  provider: string;
  commentary: string;
  deterministic_summary: string;
  disclaimer: string;
  llm_error?: string | null;
}



// --- Multi-broker portfolio import & consolidation ---
export type BrokerInvestmentType = "equity" | "mutual_funds" | "both";

export interface BrokerInfo {
  code: string;
  name: string;
  supported_types: string;
  format_verified: boolean;
  notes: string | null;
}

export interface BrokerAccount {
  id: string;
  broker_code: string;
  broker_name: string;
  account_label: string;
  account_identifier_masked: string | null;
  created_at: string;
}

export interface BrokerPreviewSummary {
  stock_records: number;
  mf_records: number;
  transaction_records: number;
  new_holdings: number;
  existing_holdings: number;
  potential_duplicates: number;
  duplicate_in_file: number;
  invalid_records: number;
  unrecognized_rows: number;
  duplicate_statement: boolean;
  missing_from_statement: number;
}

export interface StockDraft {
  kind?: string;
  symbol: string;
  exchange: string;
  company_name: string | null;
  isin: string | null;
  sector: string | null;
  quantity: number | null;
  avg_price: number | null;
  invested_value: number | null;
  statement_price: number | null;
  statement_value: number | null;
  statement_pnl: number | null;
  statement_pnl_pct: number | null;
  statement_date: string | null;
  broker: string;
  broker_code: string;
  broker_account_label: string;
  source: string;
  source_row_json?: string | null;
  use_statement_valuation: boolean;
  dedupe_key?: string;
  valid: boolean;
  validation_errors: string[];
  status: string;
}

export interface BrokerMFDraft {
  scheme_code: string | null;
  scheme_name: string;
  amc: string | null;
  category: string | null;
  plan_type: string | null;
  option_type: string | null;
  folio_masked: string | null;
  folio_hash?: string | null;
  units: number | null;
  avg_nav: number | null;
  current_nav: number | null;
  invested_amount: number | null;
  current_value: number | null;
  statement_date: string | null;
  reported_xirr: number | null;
  expense_ratio: number | null;
  notes: string | null;
  isin: string | null;
  broker: string;
  broker_code: string;
  broker_account_label: string;
  source?: string;
  source_row_json?: string | null;
  dedupe_key?: string;
  valid: boolean;
  validation_errors: string[];
  status: string;
}

export interface MissingPosition {
  kind: "stock" | "mutual_fund";
  symbol?: string;
  company_name?: string | null;
  isin?: string | null;
  scheme_name?: string;
  quantity?: number | null;
  avg_price?: number | null;
  units?: number | null;
  invested_amount?: number | null;
  current_value?: number | null;
  statement_date?: string | null;
  broker?: string;
  broker_account_label?: string | null;
  status?: string;
}

export interface BrokerPreview {
  broker: BrokerInfo;
  investment_type: BrokerInvestmentType;
  statement_date: string;
  broker_account: {
    label: string;
    existing: boolean;
    id: string | null;
    identifier_masked: string | null;
  };
  file_hash: string;
  detected_format: string | null;
  sheets: string[];
  summary: BrokerPreviewSummary;
  stock_drafts: StockDraft[];
  mf_drafts: BrokerMFDraft[];
  transaction_drafts: Record<string, any>[];
  missing_from_statement: MissingPosition[];
  duplicate_statement: boolean;
  previous_import: { id: string; uploaded_at: string; filename: string } | null;
  warnings: string[];
  errors: string[];
  note: string;
}

export interface BrokerReconciliationEntry {
  kind: "stock" | "mutual_fund";
  symbol?: string;
  company_name?: string | null;
  isin?: string | null;
  scheme_name?: string;
  status: string;
  old_quantity?: number | null;
  new_quantity?: number | null;
  delta_quantity?: number | null;
  old_units?: number | null;
  new_units?: number | null;
  delta_units?: number | null;
  statement_date?: string | null;
  broker?: string;
  broker_account_label?: string | null;
}

export interface BrokerCommitSummary {
  stock_records: number;
  mf_records: number;
  transaction_records: number;
  new_holdings: number;
  existing_holdings: number;
  increased: number;
  reduced: number;
  unchanged: number;
  closed_positions: number;
  missing_from_statement: number;
  skipped_invalid: number;
  skipped_duplicate: number;
  skipped_older_statement: number;
  transactions_saved: number;
  close_missing_confirmed: boolean;
}

export interface BrokerImportResult {
  import_id: string;
  status: string;
  broker: BrokerInfo;
  broker_account: { id: string; label: string; identifier_masked: string | null };
  investment_type: BrokerInvestmentType;
  statement_date: string;
  summary: BrokerCommitSummary;
  reconciliation: {
    stock: BrokerReconciliationEntry[];
    mutual_funds: BrokerReconciliationEntry[];
    missing_from_statement: MissingPosition[];
    closed_positions: MissingPosition[];
  };
  warnings: string[];
}

export interface BrokerImportRecord {
  id: string;
  user_id: string;
  broker_code: string;
  broker_name: string;
  broker_account_id: string | null;
  broker_account_label: string | null;
  investment_type: BrokerInvestmentType;
  filename: string;
  file_hash: string;
  statement_date: string;
  uploaded_at: string;
  status: string;
  source_format: string | null;
  summary: Record<string, any>;
  reconciliation: {
    stock?: BrokerReconciliationEntry[];
    mutual_funds?: BrokerReconciliationEntry[];
    missing_from_statement?: MissingPosition[];
    closed_positions?: MissingPosition[];
  };
  warnings: string[];
  has_original_file?: boolean;
}

export interface BrokerPortfolioHolding extends HoldingItem {
  broker: string;
  broker_account_label: string | null;
  isin: string | null;
  company_name: string | null;
}

export interface ConsolidatedStockGroup {
  key: string;
  symbol: string;
  company_name: string | null;
  isin: string | null;
  exchange: string;
  sector: string | null;
  quantity: number;
  invested: number;
  market_value: number;
  unrealized_pnl: number;
  weighted_avg_price: number | null;
  weight_pct: number;
  broker_count: number;
  brokers: {
    id: string;
    symbol: string | null;
    broker: string;
    broker_account_label: string | null;
    broker_account_id: string | null;
    quantity: number | null;
    avg_price: number | null;
    invested: number | null;
    market_value: number | null;
    unrealized_pnl: number | null;
    weight_pct: number | null;
    price: number | null;
    valuation_source: string | null;
    data_type: string | null;
    statement_date: string | null;
  }[];
}

export interface BrokerDistributionRow {
  broker: string;
  broker_account_label: string;
  stock_invested: number;
  stock_market_value: number;
  mf_invested: number;
  mf_current_value: number;
  stock_holdings: number;
  mf_holdings: number;
  total_invested: number;
  total_current_value: number;
}

export interface BrokerPortfolio {
  as_of: string;
  brokers: BrokerInfo[];
  summary: {
    total_stock_invested: number;
    total_stock_market_value: number;
    total_stock_unrealized_pnl: number;
    total_mf_invested: number;
    total_mf_current_value: number;
    total_mf_unrealized_pnl: number;
    total_broker_investments_invested: number;
    total_broker_investments_current: number;
    stock_holding_rows: number;
    consolidated_stock_count: number;
    mf_fund_count: number;
    consolidated_mf_scheme_count: number;
    broker_count: number;
  };
  brokerwise_stocks: BrokerPortfolioHolding[];
  consolidated_stocks: ConsolidatedStockGroup[];
  mutual_funds: MutualFundSummaryResponse;
  broker_distribution: BrokerDistributionRow[];
  import_history: BrokerImportRecord[];
  notes: string[];
}

export interface ConsolidatedMutualFundBrokerPosition {
  fund_id: string;
  scheme_name: string;
  broker: string;
  broker_account_label: string | null;
  folio_masked: string | null;
  plan_type: string | null;
  option_type: string | null;
  units: number | null;
  invested_amount: number | null;
  current_value: number | null;
  xirr_pct: number | null;
  statement_date: string | null;
}

export interface ConsolidatedMutualFundScheme {
  scheme_key: string;
  scheme_label: string;
  scheme_codes: string[];
  categories: string[];
  plans: string[];
  units: number;
  invested_amount: number;
  current_value: number;
  unrealized_pnl: number;
  weighted_avg_nav: number | null;
  xirr_pct: number | null;
  broker_count: number;
  holding_count: number;
  brokers: ConsolidatedMutualFundBrokerPosition[];
}

// --- Properties ---
export interface PropertyRecord {
  id: string;
  name: string;
  property_type: string;
  property_type_label: string;
  location: string | null;
  address: string | null;
  ownership_type: string;
  ownership_type_label: string;
  ownership_pct: number;
  purchase_date: string | null;
  purchase_price: number | null;
  acquisition_costs: number | null;
  current_value: number;
  valuation_date: string;
  valuation_source: string | null;
  occupancy: string;
  occupancy_label: string;
  monthly_rent: number;
  annual_maintenance: number;
  outstanding_loan: number;
  manual_outstanding_loan: number;
  loan_source: string;
  linked_loan_id: string | null;
  linked_loan: {
    id: string;
    lender: string | null;
    loan_type: string;
    loan_label: string;
    outstanding_principal: number;
    interest_rate: number | null;
    emi_amount: number | null;
    loan_account_masked: string | null;
  } | null;
  loan_to_value_pct: number | null;
  attributable_loan_to_value_pct: number | null;
  notes: string | null;
  land_area: number | null;
  land_unit: string | null;
  land_classification: string | null;
  irrigation: string | null;
  current_usage: string | null;
  value_per_unit: number | null;
  legacy_asset_id?: string | null;
  created_at: string;
  updated_at: string;
  total_acquisition_cost: number;
  appreciation: number | null;
  appreciation_pct: number | null;
  attributable_value: number;
  attributable_cost: number;
  attributable_purchase_value: number;
  attributable_appreciation: number | null;
  attributable_monthly_rent: number;
  annual_rental_income: number;
  attributable_annual_rental_income: number;
  net_annual_rental_income: number;
  attributable_net_annual_rental_income: number;
  rental_yield_pct: number | null;
  attributable_outstanding_loan: number;
  net_property_equity: number;
  attributable_net_equity: number;
}

export interface PropertySummary {
  as_of: string;
  properties: PropertyRecord[];
  count: number;
  total_properties?: number;
  locations: string[];
  filters?: { property_type: string | null; location: string | null; ownership_type: string | null };
  totals: {
    total_purchase_value: number;
    total_acquisition_costs: number;
    attributable_purchase_value: number;
    total_purchase_cost: number;
    attributable_purchase_cost: number;
    total_current_value: number;
    attributable_current_value: number;
    total_appreciation: number | null;
    attributable_appreciation: number | null;
    appreciation_pct: number | null;
    monthly_rent: number;
    attributable_monthly_rent: number;
    annual_rental_income: number;
    attributable_annual_rental_income: number;
    annual_maintenance: number;
    net_annual_rental_income: number;
    attributable_net_annual_rental_income: number;
    outstanding_loan_informational: number;
    attributable_outstanding_loan: number;
    loan_to_value_pct: number | null;
    attributable_loan_to_value_pct: number | null;
    net_property_equity: number;
    attributable_net_equity: number;
    linked_loan_properties?: number;
  };
  by_type: { property_type: string; label: string; count: number; purchase_value?: number; current_value: number; attributable_value: number }[];
  by_occupancy: Record<string, number>;
  property_types: { code: string; label: string }[];
  ownership_types: { code: string; label: string }[];
  occupancy_types: { code: string; label: string }[];
  land_units: string[];
  notes: string[];
}

export interface PropertyValuation {
  id: string;
  property_id: string;
  user_id: string;
  valuation_date: string;
  value: number;
  new_value: number;
  previous_value: number | null;
  source: string | null;
  notes: string | null;
  created_at: string;
}


export interface InsurancePolicy {
  id: string;
  policy_type: string;
  policy_type_label?: string;
  name: string;
  provider: string | null;
  identifier_masked: string | null;
  insured_amount: number;
  premium_amount: number;
  premium_frequency: string;
  invested_amount: number;
  current_value: number;
  maturity_value: number | null;
  maturity_date: string | null;
  annual_premium?: number;
  premium_pct_of_cover?: number | null;
  policy_category?: "health" | "life_protection" | "life_investment" | "protection";
  is_investment_policy?: boolean;
  unrealized_gain?: number;
  return_pct?: number | null;
  assumed_return_pct?: number | null;
  policy_term_years?: number | null;
  illustrative_maturity_value?: number | null;
  insured_members: string[];
  start_date: string | null;
  renewal_date: string | null;
  notes: string | null;
  details: Record<string, any>;
  days_to_renewal?: number | null;
  renewal_due_soon?: boolean;
}

export interface GoldRateInfo {
  carat: number;
  purity_pct: number;
  rate_24k_per_gram: number;
  rate_per_gram: number;
  rate_date: string;
  source: string;
  note?: string;
  used_llm: boolean;
  llm_provider?: string | null;
  llm_error?: string | null;
  is_fallback: boolean;
  as_of?: string;
}

export interface InsuranceSummary {
  as_of: string;
  policies: InsurancePolicy[];
  count: number;
  totals: {
    total_sum_insured: number;
    total_health_sum_insured: number;
    total_life_sum_insured: number;
    total_annual_premium: number;
    total_invested_amount: number;
    total_current_value: number;
    total_unrealized_gain: number;
    total_illustrative_maturity_value: number;
    life_insurance_assumed_return_pct: number;
    by_type: Record<string, number>;
  };
  by_type: { policy_type: string; label: string; sum_insured: number }[];
  notes: string[];
}
