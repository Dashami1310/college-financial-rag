import re
from datetime import datetime
from decimal import Decimal
from typing import Optional, List
from pydantic import BaseModel, EmailStr, ConfigDict, Field, field_validator


# ---------------- Auth ----------------
class SignupRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=8)
    role: str = "accounts_staff"
    department: Optional[str] = None


# Kept as an alias so any existing integration/tests using "UserCreate" still work
UserCreate = SignupRequest


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: str
    role: str
    department: Optional[str] = None
    is_active: bool


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class LogoutResponse(BaseModel):
    status: str = "logged_out"
    detail: str = "Session revoked successfully."


# ---------------- Transactions (formerly ExpenditureRecord) ----------------
class TransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    report_id: int
    financial_year: str
    quarter: str
    department: str
    budget_allocated: float
    actual_expenditure: float
    remaining_budget: float
    major_expense_head: Optional[str] = None
    number_of_transactions: int
    vendor: Optional[str] = None
    approval_status: Optional[str] = None
    anomalies_detected: bool
    forecast_next_quarter: Optional[float] = None


# ---------------- Dashboard ----------------
class DashboardSummary(BaseModel):
    total_budget: float
    total_income: float          # alias of total_budget — see dashboard.py note
    total_expenditure: float
    total_surplus: float
    remaining_budget: float
    budget_utilization_pct: float
    anomalies_detected: int
    active_departments: int
    total_transactions: int
    department_wise_spending: List[dict]
    quarterly_trends: List[dict]
    top_expense_heads: List[dict]
    grant_utilization: dict
    forecast_summary: dict
    anomaly_summary: dict


# ---------------- Reports ----------------
class ReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int
    report_name: str
    report_year: Optional[str] = None
    report_type: str
    status: str
    original_filename: Optional[str] = None
    row_count: int
    upload_date: datetime


class UploadResponse(BaseModel):
    report: ReportOut
    preview: List[dict]
    summary: dict
    warnings: List[str] = []


# ---------------- Analytics ----------------
class AnalyticsFilter(BaseModel):
    financial_year: Optional[str] = None
    quarter: Optional[str] = None
    department: Optional[str] = None
    report_id: Optional[int] = None


# ---------------- Anomaly ----------------
class AnomalyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    transaction_id: int
    department: str
    financial_year: str
    quarter: str
    anomaly_score: float
    risk_score: float
    is_anomaly: bool
    reason: Optional[str] = None
    shap_explanation: Optional[List[dict]] = None


class AnomalyDetectionResponse(BaseModel):
    total_records_analyzed: int
    anomalies_found: int
    high_risk_departments: List[dict]
    results: List[AnomalyOut]


# ---------------- Forecasting ----------------
class ForecastOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    department: str
    period_label: str
    predicted_expenditure: float
    lower_bound: Optional[float] = None
    upper_bound: Optional[float] = None
    suggested_budget: Optional[float] = None
    engine: Optional[str] = "arima"


class ForecastResponse(BaseModel):
    department: Optional[str] = None
    history: List[dict]
    forecast: List[ForecastOut]
    annual_trend: List[dict]


# ---------------- RAG ----------------
class ChatRequest(BaseModel):
    question: str
    report_id: Optional[int] = None


class ChatResponse(BaseModel):
    answer: str
    sources: List[dict]
    question: str
    query_type: Optional[str] = None  # "sql" | "rag" | "hybrid" | "unsupported"
    generation_mode: Optional[str] = None  # "calculated" | "extractive" | "gemini" | "out_of_scope"


# ---------------- Reports (export) ----------------
class ReportRequest(BaseModel):
    report_type: str  # "quarterly" | "department" | "summary"
    financial_year: Optional[str] = None
    quarter: Optional[str] = None
    department: Optional[str] = None
    export_format: str = "pdf"  # "pdf" | "excel"

class DatasetResponse(BaseModel):
    id: int
    name: str
    filename: str

    class Config:
        from_attributes = True


# ---------------- Annual budget management ----------------
class AnnualBudgetCreate(BaseModel):
    financial_year: str = Field(..., min_length=9, max_length=9)
    total_budget: Decimal = Field(..., gt=0, max_digits=16, decimal_places=2)

    @field_validator("financial_year")
    @classmethod
    def validate_financial_year(cls, value: str) -> str:
        if not re.fullmatch(r"(20\d{2})-(20\d{2})", value):
            raise ValueError("Financial year must use the format YYYY-YYYY.")
        start, end = (int(part) for part in value.split("-"))
        if end != start + 1:
            raise ValueError("The financial year must cover two consecutive years.")
        return value


class AnnualBudgetUpdate(BaseModel):
    total_budget: Decimal = Field(..., gt=0, max_digits=16, decimal_places=2)
    reason: Optional[str] = Field(None, min_length=3, max_length=1000)

    @field_validator("reason")
    @classmethod
    def clean_optional_reason(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Reason must contain at least three non-space characters.")
        return cleaned


class AllocationUpdate(BaseModel):
    approved_budget: Decimal = Field(..., ge=0, max_digits=16, decimal_places=2)
    reason: str = Field(..., min_length=3, max_length=1000)
    priority: Optional[Decimal] = Field(None, gt=0, max_digits=8, decimal_places=4)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Reason must contain at least three non-space characters.")
        return cleaned


class AllocationCreate(BaseModel):
    department: str = Field(..., min_length=1, max_length=80)
    approved_budget: Decimal = Field(..., ge=0, max_digits=16, decimal_places=2)
    reason: str = Field(..., min_length=3, max_length=1000)
    priority: Decimal = Field(1, gt=0, max_digits=8, decimal_places=4)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Reason must contain at least three non-space characters.")
        return cleaned


class BudgetPriorityUpdate(BaseModel):
    department: str = Field(..., min_length=1, max_length=80)
    priority: Decimal = Field(..., gt=0, max_digits=8, decimal_places=4)


class BudgetRequirementCreate(BaseModel):
    department: Optional[str] = Field(None, min_length=1, max_length=80)
    requested_budget: Decimal = Field(..., ge=0, max_digits=16, decimal_places=2)
    reason: str = Field(..., min_length=3, max_length=1000)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Reason must contain at least three non-space characters.")
        return cleaned


class DepartmentAllocationOut(BaseModel):
    id: int
    department: str
    previous_budget: Optional[float] = None
    historical_expenditure: float
    historical_utilization_pct: Optional[float] = None
    unutilized_budget: Optional[float] = None
    recurring_expenses: float
    historical_trend: Optional[str] = None
    forecasted_expenditure: Optional[float] = None
    requested_budget: Optional[float] = None
    requirement_reason: Optional[str] = None
    ai_recommended_budget: float
    approved_budget: Optional[float] = None
    priority: float
    actual_expenditure: float
    budget_utilization_pct: Optional[float] = None
    allocation_reason: Optional[str] = None
    missing_information: Optional[str] = None


class BudgetRevisionOut(BaseModel):
    id: int
    department: Optional[str] = None
    revision_type: str
    previous_amount: Optional[float] = None
    revised_amount: float
    reason: str
    changed_by: int
    changed_by_name: Optional[str] = None
    changed_at: datetime


class AnnualBudgetSummaryOut(BaseModel):
    id: int
    financial_year: str
    total_budget: Optional[float] = None
    status: str
    recommended_total: float
    approved_total: float
    remaining_budget: Optional[float] = None
    allocation_count: int
    created_at: datetime
    updated_at: datetime


class AnnualBudgetDetailOut(AnnualBudgetSummaryOut):
    allocations: List[DepartmentAllocationOut]
    warnings: List[str] = []