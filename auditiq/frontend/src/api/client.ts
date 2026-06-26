/**
 * Thin typed wrapper around the Deloitte backend API.
 * Base URL is empty (same-origin) in production since FastAPI serves the
 * built frontend directly; Vite's dev proxy (see vite.config.ts) forwards
 * /api/* to http://localhost:8001 during local development.
 */

export interface CompanyProfile {
  company_name: string;
  gstin?: string | null;
  cin?: string | null;
  company_website?: string | null;
  city: string;
  state?: string | null;
  incorporation_year?: number | null;
  sector: string;
  sub_sector?: string | null;
  industry?: string | null;
  sub_industry?: string | null;
  business_model?: string | null;
  customer_type?: string | null;
  competitors: string[];
  keywords: string[];
  employee_count?: number | null;
  product_service_desc?: string | null;
  revenue_cr: number;
  ebitda_cr: number;
  pat_cr?: number | null;
  total_debt_cr: number;
  cash_cr: number;
  capex_cr?: number | null;
  revenue_growth_pct?: number | null;
  valuation_purpose?: string | null;
  ebitda_margin: number;
  revenue_band: string;
}

export interface PeerData {
  ticker: string;
  company_name: string;
  sector?: string | null;
  industry?: string | null;
  market_cap_cr?: number | null;
  enterprise_value_cr?: number | null;
  revenue_cr?: number | null;
  ebitda_cr?: number | null;
  ev_ebitda?: number | null;
  ev_revenue?: number | null;
  ebitda_margin?: number | null;
  revenue_growth?: number | null;
  country?: string | null;
  business_summary?: string | null;
  employee_count?: number | null;
  similarity_score: number;
  similarity_rationale: string;
  is_private: boolean;
  data_fetched_at: string;
}

export interface ValuationResult {
  equity_value_low_cr: number;
  equity_value_mid_cr: number;
  equity_value_high_cr: number;
  ev_ebitda_low?: number | null;
  ev_ebitda_mid?: number | null;
  ev_ebitda_high?: number | null;
  ev_revenue_low?: number | null;
  ev_revenue_mid?: number | null;
  ev_revenue_high?: number | null;
  primary_method: "EV/EBITDA" | "EV/Revenue";
  private_discount_applied: number;
  discount_reason: string;
  peer_count_used: number;
  peers_used: string[];
  ev_multiples_raw: number[];
  anchor_companies_used: string[];
  universe_size: number;
  data_fetched_at: string;
  blended: boolean;
}

export interface ForensicFlag {
  flag_id: string;
  name: string;
  severity: "HIGH" | "MEDIUM" | "LOW";
  triggered: boolean;
  detail: string;
  recommendation: string;
  source: string;
}

export interface ValuationReport {
  session_id: string;
  company_name: string;
  profile: CompanyProfile;
  peers: PeerData[];
  valuation: ValuationResult;
  forensic_flags: ForensicFlag[];
  narrative: string;
  pdf_path?: string | null;
  generated_at: string;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface ChatResponse {
  session_id: string;
  reply: string;
  stage: string;
  profile_complete: boolean;
  report?: ValuationReport | null;
}

class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function handle<T>(resp: Response): Promise<T> {
  if (!resp.ok) {
    let detail = resp.statusText;
    try {
      const body = await resp.json();
      detail = body.detail || detail;
    } catch {
      /* ignore — body wasn't JSON */
    }
    throw new ApiError(resp.status, detail);
  }
  return resp.json() as Promise<T>;
}

export async function createSession(): Promise<{ session_id: string }> {
  const resp = await fetch("/api/session", { method: "POST" });
  return handle(resp);
}

export async function sendMessage(
  sessionId: string,
  message: string
): Promise<ChatResponse> {
  const resp = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, message }),
  });
  return handle(resp);
}

export async function fetchReport(sessionId: string): Promise<ValuationReport> {
  const resp = await fetch(`/api/report/${sessionId}`);
  return handle(resp);
}

export { ApiError };
