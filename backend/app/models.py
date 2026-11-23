"""
Database schema (SQLAlchemy ORM models) — Phase 1 upgrade.

"RAG Based Financial Expenditure Analytics and Anomaly Detection System
for Technical Institution"

This replaces the earlier file-oriented "datasets" model with a proper
multi-user, multi-report architecture as required for the audit-analytics
upgrade, while preserving every existing capability (RBAC roles, CSV/Excel
ingestion, anomaly detection, forecasting, RAG chat, report export).

Tables
------
users          -> authentication + RBAC (admin, accounts_staff, hod, principal)
revoked_tokens -> JWT logout support (blacklist of revoked token IDs)
reports        -> one row per uploaded report (CSV/Excel *or* PDF audit report),
                  always owned by exactly one user
transactions   -> line-level financial records belonging to a report
                  (successor to the old `expenditure_records` table — same
                  fields, now report/user scoped)
anomalies      -> ML (Isolation Forest) anomaly results per transaction,
                  with a slot for SHAP explanation JSON (Phase 5)
forecasts      -> time-series forecast output per department/report
                  (ARIMA/Prophet — Phase 5)
audit_chunks   -> section-aware text chunks extracted from PDF audit reports,
                  the retrieval unit for the RAG pipeline (Phase 2)
chat_history   -> RAG assistant conversation log, optionally scoped to a report
audit_logs     -> tracks uploads / report generation / logins / deletions
"""
import enum
from datetime import datetime

from sqlalchemy import (
    CheckConstraint, Column, DateTime, Boolean, Enum, Float, ForeignKey,
    Integer, Numeric, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.database import Base


class UserRole(str, enum.Enum):
    ADMIN = "admin"
    ACCOUNTS_STAFF = "accounts_staff"
    HOD = "hod"
    PRINCIPAL = "principal"


class ReportType(str, enum.Enum):
    CSV = "csv"          # structured expenditure spreadsheet (legacy/simple workflow)
    EXCEL = "excel"
    PDF = "pdf"           # audit report (Phase 2 pipeline)


class ReportStatus(str, enum.Enum):
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class ApprovalStatus(str, enum.Enum):
    APPROVED = "Approved"
    PENDING = "Pending"
    REJECTED = "Rejected"


# ---------------------------------------------------------------------------
# Users & Auth
# ---------------------------------------------------------------------------
class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    email = Column(String(120), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)

    # Extensions beyond the minimum spec, preserving existing RBAC behavior
    role = Column(Enum(UserRole), default=UserRole.ACCOUNTS_STAFF, nullable=False)
    department = Column(String(80), nullable=True)
    is_active = Column(Boolean, default=True)

    created_at = Column(DateTime, default=datetime.utcnow)

    reports = relationship("Report", back_populates="owner", cascade="all, delete-orphan")


class RevokedToken(Base):
    """Enables real JWT logout: a token's unique id (jti) is recorded here and
    rejected on every subsequent request, even though the JWT itself is
    stateless and would otherwise remain valid until it naturally expires."""
    __tablename__ = "revoked_tokens"

    id = Column(Integer, primary_key=True, index=True)
    jti = Column(String(64), unique=True, index=True, nullable=False)
    user_email = Column(String(120), nullable=True)
    revoked_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=True)


# ---------------------------------------------------------------------------
# Reports (owned by a single user)
# ---------------------------------------------------------------------------
class Report(Base):
    __tablename__ = "reports"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)

    report_name = Column(String(255), nullable=False)
    report_year = Column(String(20), nullable=True, index=True)   # e.g. "2025-2026"
    report_type = Column(Enum(ReportType), default=ReportType.CSV, nullable=False)
    status = Column(Enum(ReportStatus), default=ReportStatus.READY, nullable=False)

    file_path = Column(String(500), nullable=True)     # stored PDF/CSV path on disk
    original_filename = Column(String(255), nullable=True)
    row_count = Column(Integer, default=0)

    upload_date = Column(DateTime, default=datetime.utcnow)

    owner = relationship("User", back_populates="reports")
    transactions = relationship("Transaction", back_populates="report", cascade="all, delete-orphan")
    audit_chunks = relationship("AuditChunk", back_populates="report", cascade="all, delete-orphan")
    anomalies = relationship("Anomaly", back_populates="report", cascade="all, delete-orphan")
    forecasts = relationship("Forecast", back_populates="report", cascade="all, delete-orphan")


# ---------------------------------------------------------------------------
# Transactions (successor to expenditure_records — report/user scoped)
# ---------------------------------------------------------------------------
class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, index=True)
    report_id = Column(Integer, ForeignKey("reports.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)

    financial_year = Column(String(20), index=True, nullable=False)
    quarter = Column(String(10), index=True, nullable=False)
    department = Column(String(80), index=True, nullable=False)
    budget_allocated = Column(Float, default=0.0)
    actual_expenditure = Column(Float, default=0.0)
    remaining_budget = Column(Float, default=0.0)
    major_expense_head = Column(String(120), nullable=True)
    number_of_transactions = Column(Integer, default=0)
    vendor = Column(String(120), nullable=True)
    approval_status = Column(String(20), default="Approved")
    anomalies_detected = Column(Boolean, default=False)
    forecast_next_quarter = Column(Float, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)

    report = relationship("Report", back_populates="transactions")
# ---------------------------------------------------------------------------
# Anomalies
# ---------------------------------------------------------------------------
class Anomaly(Base):
    __tablename__ = "anomalies"

    id = Column(Integer, primary_key=True, index=True)
    report_id = Column(Integer, ForeignKey("reports.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    transaction_id = Column(Integer, ForeignKey("transactions.id"), nullable=False)

    department = Column(String(80))
    financial_year = Column(String(20))
    quarter = Column(String(10))
    anomaly_score = Column(Float)          # raw isolation forest decision_function score
    risk_score = Column(Float)             # normalized 0-100
    is_anomaly = Column(Boolean, default=False)
    reason = Column(String(255), nullable=True)

    # Phase 5: SHAP explainability — JSON-encoded list of
    # {feature, contribution, value} so the frontend can render "why flagged"
    shap_explanation = Column(Text, nullable=True)

    detected_at = Column(DateTime, default=datetime.utcnow)

    report = relationship("Report", back_populates="anomalies")


# ---------------------------------------------------------------------------
# Forecasts
# ---------------------------------------------------------------------------
class Forecast(Base):
    __tablename__ = "forecasts"

    id = Column(Integer, primary_key=True, index=True)
    report_id = Column(Integer, ForeignKey("reports.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)

    department = Column(String(80), index=True)
    period_label = Column(String(40))       # e.g. "2026-2027 Q1"
    predicted_expenditure = Column(Float)
    lower_bound = Column(Float, nullable=True)
    upper_bound = Column(Float, nullable=True)
    suggested_budget = Column(Float, nullable=True)
    engine = Column(String(20), default="arima")   # "arima" | "prophet" | "linear"

    generated_at = Column(DateTime, default=datetime.utcnow)

    report = relationship("Report", back_populates="forecasts")


# ---------------------------------------------------------------------------
# Annual budgets and allocation audit history
# ---------------------------------------------------------------------------
class AnnualBudget(Base):
    __tablename__ = "annual_budgets"
    __table_args__ = (
        CheckConstraint("total_budget > 0", name="ck_annual_budgets_total_positive"),
        CheckConstraint(
            "status IN ('Draft', 'AI Recommended', 'Under Review', 'Approved')",
            name="ck_annual_budgets_status",
        ),
        UniqueConstraint("financial_year", name="uq_annual_budgets_financial_year"),
    )

    id = Column(Integer, primary_key=True, index=True)
    financial_year = Column(String(9), index=True, nullable=False)
    total_budget = Column(Numeric(16, 2), nullable=False)
    status = Column(String(20), default="Draft", nullable=False)
    analysis_warnings = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    allocations = relationship(
        "DepartmentAllocation",
        back_populates="annual_budget",
        cascade="all, delete-orphan",
        order_by="DepartmentAllocation.department",
    )
    revisions = relationship(
        "BudgetRevision",
        back_populates="annual_budget",
        cascade="all, delete-orphan",
    )


class DepartmentAllocation(Base):
    __tablename__ = "department_allocations"
    __table_args__ = (
        UniqueConstraint("annual_budget_id", "department", name="uq_budget_department"),
        CheckConstraint("priority > 0", name="ck_department_allocations_priority_positive"),
        CheckConstraint(
            "requested_budget IS NULL OR requested_budget >= 0",
            name="ck_department_allocations_request_nonnegative",
        ),
        CheckConstraint(
            "ai_recommended_budget >= 0",
            name="ck_department_allocations_recommendation_nonnegative",
        ),
        CheckConstraint(
            "approved_budget IS NULL OR approved_budget >= 0",
            name="ck_department_allocations_approved_nonnegative",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    annual_budget_id = Column(
        Integer, ForeignKey("annual_budgets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    department = Column(String(80), nullable=False, index=True)
    previous_budget = Column(Numeric(16, 2), nullable=True)
    historical_expenditure = Column(Numeric(16, 2), default=0, nullable=False)
    historical_utilization_pct = Column(Numeric(8, 2), nullable=True)
    unutilized_budget = Column(Numeric(16, 2), nullable=True)
    recurring_expenses = Column(Numeric(16, 2), default=0, nullable=False)
    historical_trend = Column(String(16), nullable=True)
    forecasted_expenditure = Column(Numeric(16, 2), nullable=True)
    requested_budget = Column(Numeric(16, 2), nullable=True)
    requirement_reason = Column(Text, nullable=True)
    requested_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    requested_at = Column(DateTime, nullable=True)
    ai_recommended_budget = Column(Numeric(16, 2), default=0, nullable=False)
    approved_budget = Column(Numeric(16, 2), nullable=True)
    priority = Column(Numeric(8, 4), default=1, nullable=False)
    allocation_reason = Column(Text, nullable=True)
    missing_information = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    annual_budget = relationship("AnnualBudget", back_populates="allocations")
    revisions = relationship(
        "BudgetRevision",
        back_populates="allocation",
        cascade="all, delete-orphan",
        order_by="BudgetRevision.changed_at.desc()",
    )


class BudgetRevision(Base):
    __tablename__ = "budget_revisions"

    id = Column(Integer, primary_key=True, index=True)
    annual_budget_id = Column(
        Integer, ForeignKey("annual_budgets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    allocation_id = Column(
        Integer, ForeignKey("department_allocations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    department = Column(String(80), nullable=True)
    revision_type = Column(String(24), default="allocation", nullable=False)
    previous_amount = Column(Numeric(16, 2), nullable=True)
    revised_amount = Column(Numeric(16, 2), nullable=False)
    reason = Column(Text, nullable=False)
    changed_by = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    changed_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    annual_budget = relationship("AnnualBudget", back_populates="revisions")
    allocation = relationship("DepartmentAllocation", back_populates="revisions")


# ---------------------------------------------------------------------------
# Audit Chunks (RAG retrieval unit for PDF audit reports — Phase 2)
# ---------------------------------------------------------------------------
class AuditChunk(Base):
    __tablename__ = "audit_chunks"

    id = Column(Integer, primary_key=True, index=True)
    report_id = Column(Integer, ForeignKey("reports.id"), nullable=False, index=True)

    year = Column(String(20), nullable=True, index=True)
    section = Column(String(80), nullable=True, index=True)   # e.g. "Income & Expenditure"
    chunk_index = Column(Integer, default=0)
    chunk_text = Column(Text, nullable=False)

    # FAISS stores vectors in its own on-disk index; this row is the
    # authoritative metadata record for that vector (id, report, section).
    faiss_vector_id = Column(String(64), nullable=True, index=True)

    created_at = Column(DateTime, default=datetime.utcnow)

    report = relationship("Report", back_populates="audit_chunks")


# ---------------------------------------------------------------------------
# Chat history & audit log (preserved from the original system)
# ---------------------------------------------------------------------------
class ChatHistory(Base):
    __tablename__ = "chat_history"

    id = Column(Integer, primary_key=True, index=True)
    user_email = Column(String(120), nullable=True)
    report_id = Column(Integer, ForeignKey("reports.id"), nullable=True)
    question = Column(Text, nullable=False)
    answer = Column(Text, nullable=False)
    sources = Column(Text, nullable=True)   # JSON string of retrieved chunk refs
    query_type = Column(String(20), nullable=True)  # "sql" | "rag" | "hybrid"
    created_at = Column(DateTime, default=datetime.utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_email = Column(String(120), nullable=True)
    action = Column(String(120), nullable=False)
    details = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Dataset(Base):
    __tablename__ = "datasets"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    filename = Column(String, nullable=False)
    uploaded_at = Column(DateTime, default=datetime.utcnow)