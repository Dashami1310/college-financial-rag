export type UserRole = 'admin' | 'accounts_staff' | 'hod' | 'principal'

export interface User {
  id: number
  name: string
  email: string
  role: UserRole
  department: string | null
  is_active: boolean
}

export interface DashboardSummary {
  total_budget: number
  total_expenditure: number
  remaining_budget: number
  budget_utilization_pct: number
  anomalies_detected: number
  active_departments: number
  total_transactions: number
  department_wise_spending: { department: string; budget: number; expenditure: number }[]
  quarterly_trends: { period: string; expenditure: number; budget: number }[]
  top_expense_heads: { expense_head: string; amount: number }[]
}

export interface Report {
  id: number
  user_id: number
  report_name: string
  report_year: string | null
  report_type: string
  status: string
  original_filename: string | null
  row_count: number
  upload_date: string
}

export interface UploadResponse {
  report: Report
  preview: Record<string, any>[]
  summary: {
    row_count: number
    departments: string[]
    financial_years: string[]
    quarters: string[]
    total_budget_allocated: number
    total_actual_expenditure: number
    avg_expenditure_per_record: number
    missing_values: number
  }
  warnings: string[]
}

export interface AnomalyResult {
  id: number
  transaction_id: number
  department: string
  financial_year: string
  quarter: string
  anomaly_score: number
  risk_score: number
  is_anomaly: boolean
  reason: string | null
  shap_explanation?: { feature: string; value: number; contribution: number }[] | null
}

export interface AnomalyDetectionResponse {
  total_records_analyzed: number
  anomalies_found: number
  high_risk_departments: { department: string; avg_risk_score: number; anomalies_count: number; total_expenditure: number }[]
  results: AnomalyResult[]
}

export interface ForecastOut {
  department: string
  period_label: string
  predicted_expenditure: number
  lower_bound: number | null
  upper_bound: number | null
  suggested_budget: number | null
}

export interface ForecastResponse {
  department: string | null
  history: { period_label: string; actual_expenditure: number; budget_allocated: number }[]
  forecast: ForecastOut[]
  annual_trend: { financial_year: string; total_budget: number; total_expenditure: number }[]
}

export type BudgetStatus = 'Draft' | 'AI Recommended' | 'Under Review' | 'Approved'

export interface AnnualBudgetSummary {
  id: number
  financial_year: string
  total_budget: number | null
  status: BudgetStatus
  recommended_total: number
  approved_total: number
  remaining_budget: number | null
  allocation_count: number
  created_at: string
  updated_at: string
}

export interface DepartmentAllocation {
  id: number
  department: string
  previous_budget: number | null
  historical_expenditure: number
  historical_utilization_pct: number | null
  unutilized_budget: number | null
  recurring_expenses: number
  historical_trend: string | null
  forecasted_expenditure: number | null
  requested_budget: number | null
  requirement_reason: string | null
  ai_recommended_budget: number
  approved_budget: number | null
  priority: number
  actual_expenditure: number
  budget_utilization_pct: number | null
  allocation_reason: string | null
  missing_information: string | null
}

export interface AnnualBudget extends AnnualBudgetSummary {
  allocations: DepartmentAllocation[]
  warnings: string[]
  formula?: string
}

export interface BudgetRevision {
  id: number
  department: string | null
  revision_type: string
  previous_amount: number | null
  revised_amount: number
  reason: string
  changed_by: number
  changed_by_name: string | null
  changed_at: string
}

export interface ChatSource {
  content: string
  metadata: Record<string, any>
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  sources?: ChatSource[]
  generationMode?: 'calculated' | 'extractive' | 'gemini' | 'out_of_scope'
}
