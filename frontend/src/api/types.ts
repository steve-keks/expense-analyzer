/** Shapes of responses whose OpenAPI schema is a free-form object. */
import type { components } from "./schema";

export type Category = components["schemas"]["Category"] & {
  path?: string;
  transaction_count?: number;
};
export type Rule = components["schemas"]["Rule"];
export type ProfileSpec = components["schemas"]["ProfileSpec"];
export type Filters = components["schemas"]["Filters"];
export type SearchRequest = components["schemas"]["SearchRequest"];

export interface CategoryOption {
  id: number;
  name: string;
  path: string;
  top_id: number;
  color: string;
  kind: "expense" | "income" | "transfer";
}

export interface Account {
  id: number;
  name: string;
  iban_masked: string;
  currency: string;
  type: string;
  match_terms: string[];
  transaction_count: number;
}

export interface BankProfile {
  id: number;
  name: string;
  delimiter: string;
  date_format: string;
  decimal_sep: string;
  invert_sign: boolean;
  column_map: Record<string, string | null>;
}

export interface Transaction {
  id: number;
  account_id: number;
  account_name: string;
  batch_id: number;
  booked_on: string;
  amount_cents: number;
  currency: string;
  counterparty_raw: string;
  merchant_normalized: string;
  description: string;
  reference: string;
  category_id: number | null;
  category_source: "rule" | "learned" | "llm" | "manual" | "none";
  category_detail: string;
  category_path: string | null;
  category_color: string | null;
  confidence: number;
  is_transfer: boolean;
  is_excluded: boolean;
  note: string;
}

export interface SearchResult {
  total: number;
  sum_cents: number;
  rows: Transaction[];
}

export interface FileAnalysis {
  token: string;
  filename: string;
  size_bytes: number;
  encoding: string;
  delimiter: string;
  skip_rows: number;
  headers: string[];
  sample_rows: string[][];
  row_count: number;
  matched_profile: { id: number; name: string } | null;
  suggested_spec: ProfileSpec;
  account_hint: string | null;
  previously_imported: boolean;
  error?: string;
}

export interface UploadError {
  filename: string;
  error: string;
}

export interface PreviewRow {
  row: number;
  booked_on: string;
  amount_cents: number;
  counterparty: string;
  merchant: string;
  description: string;
  reference: string;
  currency: string;
}

export interface PreviewResult {
  headers: string[];
  rows: PreviewRow[];
  errors: string[];
  error_count?: number;
  total_rows: number;
  sum_cents: number;
  skipped_summary: number;
  ok: boolean;
}

export interface ReviewTransaction extends PreviewRow {
  category_id: number | null;
  source: string;
  confidence: number;
  detail: string;
  is_transfer: boolean;
}

export interface ReviewGroup {
  merchant: string;
  count: number;
  total_cents: number;
  category_id: number | null;
  source: string;
  confidence: number;
  detail: string;
  is_transfer: boolean;
  needs_review: boolean;
  mixed: boolean;
  transactions: ReviewTransaction[];
}

export interface ReviewPayload {
  token: string;
  filename: string;
  rows_total: number;
  rows_new: number;
  rows_duplicate: number;
  rows_categorized: number;
  rows_need_review: number;
  skipped_summary: number;
  sum_cents: number;
  date_from: string;
  date_to: string;
  groups: ReviewGroup[];
}

export interface CommitResult {
  batch_id: number;
  account_id: number;
  rows_total: number;
  rows_new: number;
  rows_duplicate: number;
  rules_created: number;
}

export interface ImportBatch {
  id: number;
  account_id: number;
  account_name: string;
  filename: string;
  imported_at: string;
  rows_total: number;
  rows_new: number;
  rows_duplicate: number;
  date_from: string | null;
  date_to: string | null;
}

export interface Series {
  id: number;
  name: string;
  color: string;
  total_cents: number;
  values: number[];
}

export interface CategoryNode {
  id: number;
  name: string;
  color: string;
  value: number;
  count: number;
  children: { id: number | null; name: string; value: number; count: number }[];
}

export interface Dashboard {
  empty: boolean;
  months: string[];
  current_month?: string;
  kpis: {
    month: string;
    income_cents: number;
    spending_cents: number;
    net_cents: number;
    savings_rate: number | null;
    avg_income_cents: number | null;
    avg_spending_cents: number | null;
    avg_net_cents: number | null;
    avg_savings_rate: number | null;
    avg_months: number;
  } | null;
  monthly: { months: string[]; series: Series[]; income: number[]; spending: number[] } | null;
  categories: CategoryNode[];
  sankey: {
    nodes: { name: string; itemStyle?: { color: string }; category_id?: number; kind?: string }[];
    links: { source: string; target: string; value: number }[];
  };
  month_vs_average: {
    id: number;
    name: string;
    color: string;
    current_cents: number;
    average_cents: number;
    diff_cents: number;
    diff_ratio: number | null;
  }[];
  merchants: {
    merchant: string;
    total_cents: number;
    count: number;
    average_cents: number;
    category: string;
    color: string;
    last_date: string;
    sparkline: number[];
  }[];
  totals?: { income_cents: number; spending_cents: number; transactions: number };
}

export interface Finding {
  key: string;
  rule: string;
  title: string;
  reason: string;
  formula: string;
  yearly_cents: number;
  monthly_cents: number;
  tx_ids: number[];
  category: string | null;
  merchant: string | null;
  until?: string;
  marked_on?: string;
  baseline_monthly_cents?: number | null;
  after_monthly_cents?: number | null;
  realized_yearly_cents?: number | null;
  months_tracked?: number;
}

export interface Subscription {
  merchant: string;
  period: "monthly" | "quarterly" | "yearly";
  category: string;
  top_category: string;
  count: number;
  tx_ids: number[];
  first_date: string;
  last_date: string;
  next_expected: string;
  active: boolean;
  last_amount_cents: number;
  first_amount_cents: number;
  yearly_cents: number;
  price_increase_cents: number;
  dates: string[];
  mark: "keep" | "review" | null;
}

export interface SavingsOverview {
  empty: boolean;
  window?: { months: string[]; from: string | null; to: string | null };
  headline?: {
    income_monthly_cents: number;
    spending_monthly_cents: number;
    savings_rate: number | null;
    target_rate: number;
    gap_monthly_cents: number | null;
    potential_monthly_cents: number;
    potential_yearly_cents: number;
    projected_rate: number | null;
  };
  findings?: Finding[];
  done?: Finding[];
  snoozed?: Finding[];
  dismissed?: Finding[];
  subscriptions?: Subscription[];
  what_if?: { category: string; color: string; monthly_cents: number }[];
}

export interface Preferences {
  savings_rate_target: number;
  protected_categories: string[];
  cut_willingness_discretionary: number;
  cut_willingness_essential: number;
  cut_willingness_overrides: Record<string, number>;
  small_purchase_threshold_cents: number;
  small_purchase_min_per_month: number;
  trend_sensitivity: number;
  recurring_amount_tolerance: number;
  recurring_day_tolerance: number;
  analysis_window_months: number;
  eating_out_share_limit: number;
  fixed_bill_increase_limit: number;
  llm_enabled: boolean;
  llm_model: string;
  own_account_terms: string[];
}
