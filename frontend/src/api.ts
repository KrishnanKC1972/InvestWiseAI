import type {
  AIPlan,
  BrokerAccount,
  BrokerImportRecord,
  BrokerImportResult,
  BrokerInfo,
  BrokerPortfolio,
  BrokerPreview,
  GoldRateInfo,
  InsuranceSummary,
  LoanSummaryResponse,
  LongTermScreen,
  MutualFundAnalysis,
  MutualFundPreviewResponse,
  MutualFundSummaryResponse,
  OtherAssetSummary,
  PropertyRecord,
  PropertySummary,
  PropertyValuation,
  RetirementPlan,
  RetirementProfile,
  RetirementResponse,
  UlipRefreshResponse,
  UlipSummaryResponse,
  WealthHealth,
  WealthSnapshot,
} from "./types";

const TOKEN_KEY = "investwise_token";
const USER_KEY = "investwise_user";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setSession(token: string, user: unknown) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function getStoredUser<T>(): T | null {
  const raw = localStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as T;
  } catch {
    return null;
  }
}

export function clearSession() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

function specialMessage(status: number): string {
  if (status === 429) return "Too many requests. Wait a moment and try again.";
  if (status === 401) return "Your session has expired. Please sign in again.";
  return "";
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers = new Headers(options.headers || {});
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, { ...options, headers });
  if (response.status === 401 && token) {
    window.dispatchEvent(new Event("investwise:unauthorized"));
  }
  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json")
    ? await response.json().catch(() => null)
    : await response.text().catch(() => "");
  if (!response.ok) {
    let detail = specialMessage(response.status);
    if (payload && typeof payload === "object" && "detail" in payload) {
      const raw = (payload as { detail: unknown }).detail;
      if (typeof raw === "string") detail = raw;
      else if (Array.isArray(raw)) {
        detail = raw
          .map((item: { msg?: string; loc?: string[] }) => {
            const field = item.loc?.slice(1).join(".");
            return `${field ? field + ": " : ""}${item.msg || ""}`;
          })
          .join(" · ");
      }
    } else if (typeof payload === "string" && payload) {
      detail = payload;
    }
    throw new ApiError(detail || `Request failed (${response.status})`, response.status);
  }
  return payload as T;
}

export function forgotPassword(email: string): Promise<{
  message: string;
  reset_url?: string;
  reset_token?: string;
}> {
  return http.post("/api/auth/forgot-password", { email });
}

export function resetPassword(token: string, newPassword: string): Promise<{ message: string }> {
  return http.post("/api/auth/reset-password", { token, new_password: newPassword });
}

export async function downloadFile(path: string, filename: string): Promise<void> {
  const token = getToken();
  const response = await fetch(path, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!response.ok) {
    throw new ApiError(specialMessage(response.status) || "Download failed", response.status);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export const http = {
  get: <T>(path: string) => api<T>(path),
  post: <T>(path: string, body?: unknown) =>
    api<T>(path, { method: "POST", body: body instanceof FormData ? body : JSON.stringify(body ?? {}) }),
  put: <T>(path: string, body?: unknown) =>
    api<T>(path, { method: "PUT", body: JSON.stringify(body ?? {}) }),
  delete: <T>(path: string) => api<T>(path, { method: "DELETE" }),
  upload: <T>(path: string, file: File, fields: Record<string, string>) => {
    const form = new FormData();
    form.append("file", file);
    Object.entries(fields).forEach(([key, value]) => form.append(key, value));
    return api<T>(path, { method: "POST", body: form });
  },
};

export function formatCurrency(value: number | null | undefined, compact = false): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: compact ? 1 : 0,
    notation: compact ? "compact" : "standard",
  }).format(value);
}

export function formatNumber(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return new Intl.NumberFormat("en-IN", { maximumFractionDigits: digits }).format(value);
}

export function formatPercent(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return `${value > 0 ? "+" : ""}${value.toFixed(digits)}%`;
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function metricLabel(key: string): string {
  return key
    .replace(/_/g, " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase())
    .replace("Pe", "P/E")
    .replace("Pb", "P/B")
    .replace("Roe", "ROE")
    .replace("Roce", "ROCE")
    .replace("Eps", "EPS")
    .replace("Fcf", "FCF")
    .replace("Cfo", "CFO")
    .replace("Ebitda", "EBITDA");
}

export function getLongTermScreen(refresh = false): Promise<LongTermScreen> {
  return http.get<LongTermScreen>(`/api/long-term${refresh ? "?refresh=true" : ""}`);
}

export function refreshLongTermScreen(): Promise<LongTermScreen> {
  return http.post<LongTermScreen>("/api/long-term/refresh");
}

export function getLongTermMutualFunds(refresh = false): Promise<import("./types").LongTermMutualFundScreen> {
  return http.get<import("./types").LongTermMutualFundScreen>(
    `/api/long-term/mutual-funds${refresh ? "?refresh=true" : ""}`,
  );
}

export function refreshLongTermMutualFunds(): Promise<import("./types").LongTermMutualFundScreen> {
  return http.post<import("./types").LongTermMutualFundScreen>("/api/long-term/mutual-funds/refresh");
}

export function getLongTermIndustryOutlook(refresh = false): Promise<import("./types").LongTermIndustryOutlook> {
  return http.get<import("./types").LongTermIndustryOutlook>(
    `/api/long-term/industry-outlook${refresh ? "?refresh=true" : ""}`,
  );
}

export function refreshLongTermIndustryOutlook(): Promise<import("./types").LongTermIndustryOutlook> {
  return http.post<import("./types").LongTermIndustryOutlook>("/api/long-term/industry-outlook/refresh");
}

export function getAdminDashboard(refresh = false): Promise<any> {
  return http.get(`/api/admin/dashboard${refresh ? "?refresh=true" : ""}`);
}

// --- Mutual funds ---
export function getMutualFunds(): Promise<MutualFundSummaryResponse> {
  return http.get<MutualFundSummaryResponse>("/api/mutual-funds");
}

export function previewMutualFundImport(file: File): Promise<MutualFundPreviewResponse> {
  return http.upload<MutualFundPreviewResponse>("/api/mutual-funds/import/preview", file, {});
}

export function commitMutualFundImport(funds: unknown[]): Promise<{
  created: number;
  updated: number;
  skipped: number;
  total: number;
  summary: MutualFundSummaryResponse;
}> {
  return http.post("/api/mutual-funds/import/commit", { funds });
}

export function saveMutualFund(payload: unknown, id?: string): Promise<{ fund: MutualFundAnalysis; created?: boolean }> {
  return id
    ? http.put<{ fund: MutualFundAnalysis }>(`/api/mutual-funds/${id}`, payload)
    : http.post<{ fund: MutualFundAnalysis; created: boolean }>("/api/mutual-funds", payload);
}

export function deleteMutualFund(id: string): Promise<{ message: string }> {
  return http.delete(`/api/mutual-funds/${id}`);
}

export function bulkDeleteMutualFunds(ids: string[]): Promise<{ deleted: number; message: string }> {
  return http.post("/api/mutual-funds/bulk-delete", { ids });
}

export function bulkDeleteHoldings(ids: string[]): Promise<{ deleted: number; message: string }> {
  return http.post("/api/portfolio/holdings/bulk-delete", { ids });
}

export function searchMutualFunds(q: string): Promise<{
  query: string;
  results: { scheme_code: string; scheme_name: string }[];
  count: number;
}> {
  return http.get(`/api/mutual-funds/search?q=${encodeURIComponent(q)}`);
}

export function refreshMutualFundNav(): Promise<{
  updated: number;
  failed: number;
  total: number;
  summary: MutualFundSummaryResponse;
}> {
  return http.post("/api/mutual-funds/refresh-nav");
}

// --- Other assets ---
export function getAssets(): Promise<OtherAssetSummary> {
  return http.get<OtherAssetSummary>("/api/assets");
}

export function saveAsset(payload: unknown, id?: string): Promise<{ asset: unknown; summary: OtherAssetSummary }> {
  return id
    ? http.put(`/api/assets/${id}`, payload)
    : http.post("/api/assets", payload);
}

export function deleteAsset(id: string): Promise<{ message: string; summary: OtherAssetSummary }> {
  return http.delete(`/api/assets/${id}`);
}

export function getGoldRate(carat: number, force = false): Promise<GoldRateInfo> {
  return http.get<GoldRateInfo>(`/api/assets/gold-rate?carat=${encodeURIComponent(carat)}${force ? "&force=true" : ""}`);
}

// --- ULIP policies and underlying funds ---
export function getUlipSummary(): Promise<UlipSummaryResponse> {
  return http.get<UlipSummaryResponse>("/api/ulip");
}

export function saveUlipPolicy(
  payload: unknown,
  id?: string,
): Promise<{ policy: unknown; created?: boolean; summary: UlipSummaryResponse }> {
  return id
    ? http.put(`/api/ulip/policies/${id}`, payload)
    : http.post("/api/ulip/policies", payload);
}

export function deleteUlipPolicy(
  id: string,
): Promise<{ message: string; summary: UlipSummaryResponse }> {
  return http.delete(`/api/ulip/policies/${id}`);
}

export function saveUlipFund(
  policyId: string,
  payload: unknown,
  fundId?: string,
): Promise<{ fund: unknown; policy: unknown; created?: boolean; summary: UlipSummaryResponse }> {
  return fundId
    ? http.put(`/api/ulip/policies/${policyId}/funds/${fundId}`, payload)
    : http.post(`/api/ulip/policies/${policyId}/funds`, payload);
}

export function deleteUlipFund(
  policyId: string,
  fundId: string,
): Promise<{ message: string; policy: unknown; summary: UlipSummaryResponse }> {
  return http.delete(`/api/ulip/policies/${policyId}/funds/${fundId}`);
}

export function refreshUlipNav(policyId?: string): Promise<UlipRefreshResponse> {
  return http.post<UlipRefreshResponse>(
    policyId ? `/api/ulip/policies/${policyId}/refresh-nav` : "/api/ulip/refresh-nav",
  );
}

export function loadUlipSampleData(): Promise<{
  created: boolean;
  message: string;
  summary: UlipSummaryResponse;
}> {
  return http.post("/api/ulip/sample-data");
}

// --- Insurance ---
export function getInsurance(): Promise<InsuranceSummary> {
  return http.get<InsuranceSummary>("/api/insurance");
}

export function saveInsurance(
  payload: unknown,
  id?: string,
): Promise<{ policy: unknown; created?: boolean; summary: InsuranceSummary }> {
  return id ? http.put(`/api/insurance/${id}`, payload) : http.post("/api/insurance", payload);
}

export function deleteInsurance(id: string): Promise<{ message: string; summary: InsuranceSummary }> {
  return http.delete(`/api/insurance/${id}`);
}

// --- Loans ---
export function getLoans(): Promise<LoanSummaryResponse> {
  return http.get<LoanSummaryResponse>("/api/loans");
}

export function saveLoan(payload: unknown, id?: string): Promise<{ loan: unknown; summary: LoanSummaryResponse }> {
  return id ? http.put(`/api/loans/${id}`, payload) : http.post("/api/loans", payload);
}

export function deleteLoan(id: string): Promise<{ message: string; summary: LoanSummaryResponse }> {
  return http.delete(`/api/loans/${id}`);
}

// --- Retirement ---
export function getRetirement(): Promise<RetirementResponse> {
  return http.get<RetirementResponse>("/api/retirement");
}

export function saveRetirementProfile(payload: RetirementProfile): Promise<RetirementResponse> {
  return http.put<RetirementResponse>("/api/retirement/profile", payload);
}

export function calculateRetirement(payload: RetirementProfile): Promise<{
  profile: RetirementProfile;
  plan: RetirementPlan;
  module_inputs: Record<string, unknown>;
}> {
  return http.post("/api/retirement/calculate", payload);
}

export function savePension(payload: unknown, id?: string): Promise<{ pension: unknown; plan: RetirementResponse }> {
  return id ? http.put(`/api/retirement/pensions/${id}`, payload) : http.post("/api/retirement/pensions", payload);
}

export function deletePension(id: string): Promise<{ message: string; plan: RetirementResponse }> {
  return http.delete(`/api/retirement/pensions/${id}`);
}

// --- Wealth management ---
export function getWealthHealth(): Promise<WealthHealth> {
  return http.get<WealthHealth>("/api/wealth/health");
}

export function createWealthSnapshot(): Promise<{ snapshot: WealthSnapshot; snapshots: WealthSnapshot[] }> {
  return http.post("/api/wealth/snapshots");
}

export function getWealthSnapshots(): Promise<{ snapshots: WealthSnapshot[]; count: number }> {
  return http.get("/api/wealth/snapshots");
}

export function generateAIPlan(useLlm = true): Promise<AIPlan> {
  return http.post<AIPlan>(`/api/wealth/ai-plan?use_llm=${useLlm ? "true" : "false"}`);
}

// --- Multi-broker portfolio import & consolidation ---
export function getBrokers(): Promise<{ brokers: BrokerInfo[] }> {
  return http.get<{ brokers: BrokerInfo[] }>("/api/brokers");
}

export function getBrokerAccounts(): Promise<{ accounts: BrokerAccount[] }> {
  return http.get<{ accounts: BrokerAccount[] }>("/api/broker-accounts");
}

export function previewBrokerImport(file: File, fields: Record<string, string>): Promise<BrokerPreview> {
  return http.upload<BrokerPreview>("/api/broker-imports/preview", file, fields);
}

export function commitBrokerImport(payload: unknown): Promise<BrokerImportResult> {
  return http.post<BrokerImportResult>("/api/broker-imports/commit", payload);
}

export function getBrokerImportHistory(): Promise<{ imports: BrokerImportRecord[]; count: number }> {
  return http.get<{ imports: BrokerImportRecord[]; count: number }>("/api/broker-imports/history");
}

export function getBrokerImport(id: string): Promise<BrokerImportRecord> {
  return http.get<BrokerImportRecord>(`/api/broker-imports/${id}`);
}

export function getBrokerTransactions(): Promise<{ transactions: Record<string, any>[]; count: number }> {
  return http.get<{ transactions: Record<string, any>[]; count: number }>("/api/broker-imports/transactions");
}

export function getBrokerPortfolio(): Promise<BrokerPortfolio> {
  return http.get<BrokerPortfolio>("/api/broker-portfolio");
}

// --- Properties ---
export function getProperties(): Promise<PropertySummary> {
  return http.get<PropertySummary>("/api/properties");
}

export function saveProperty(
  payload: unknown,
  id?: string,
): Promise<{ property: PropertyRecord; created?: boolean; summary: PropertySummary }> {
  return id ? http.put(`/api/properties/${id}`, payload) : http.post("/api/properties", payload);
}

export function deleteProperty(id: string): Promise<{ message: string; summary: PropertySummary }> {
  return http.delete(`/api/properties/${id}`);
}

export function getPropertyValuations(id: string): Promise<{ property_id: string; valuations: PropertyValuation[] }> {
  return http.get<{ property_id: string; valuations: PropertyValuation[] }>(`/api/properties/${id}/valuations`);
}

