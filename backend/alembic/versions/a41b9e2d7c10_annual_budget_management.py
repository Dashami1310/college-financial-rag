"""Add persistent annual budgets, allocations, and revision history.

Revision ID: a41b9e2d7c10
Revises: 7518c88f0ef7
Create Date: 2026-11-21
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a41b9e2d7c10"
down_revision: Union[str, Sequence[str], None] = "7518c88f0ef7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "annual_budgets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("financial_year", sa.String(length=9), nullable=False),
        sa.Column("total_budget", sa.Numeric(precision=16, scale=2), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("analysis_warnings", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("total_budget > 0", name="ck_annual_budgets_total_positive"),
        sa.CheckConstraint(
            "status IN ('Draft', 'AI Recommended', 'Under Review', 'Approved')",
            name="ck_annual_budgets_status",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("financial_year", name="uq_annual_budgets_financial_year"),
    )
    op.create_index(op.f("ix_annual_budgets_created_by"), "annual_budgets", ["created_by"])
    op.create_index(op.f("ix_annual_budgets_financial_year"), "annual_budgets", ["financial_year"])
    op.create_index(op.f("ix_annual_budgets_id"), "annual_budgets", ["id"])

    op.create_table(
        "department_allocations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("annual_budget_id", sa.Integer(), nullable=False),
        sa.Column("department", sa.String(length=80), nullable=False),
        sa.Column("previous_budget", sa.Numeric(precision=16, scale=2), nullable=True),
        sa.Column("historical_expenditure", sa.Numeric(precision=16, scale=2), nullable=False),
        sa.Column("historical_utilization_pct", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("unutilized_budget", sa.Numeric(precision=16, scale=2), nullable=True),
        sa.Column("recurring_expenses", sa.Numeric(precision=16, scale=2), nullable=False),
        sa.Column("historical_trend", sa.String(length=16), nullable=True),
        sa.Column("forecasted_expenditure", sa.Numeric(precision=16, scale=2), nullable=True),
        sa.Column("requested_budget", sa.Numeric(precision=16, scale=2), nullable=True),
        sa.Column("requirement_reason", sa.Text(), nullable=True),
        sa.Column("requested_by", sa.Integer(), nullable=True),
        sa.Column("requested_at", sa.DateTime(), nullable=True),
        sa.Column("ai_recommended_budget", sa.Numeric(precision=16, scale=2), nullable=False),
        sa.Column("approved_budget", sa.Numeric(precision=16, scale=2), nullable=True),
        sa.Column("priority", sa.Numeric(precision=8, scale=4), nullable=False),
        sa.Column("allocation_reason", sa.Text(), nullable=True),
        sa.Column("missing_information", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("priority > 0", name="ck_department_allocations_priority_positive"),
        sa.CheckConstraint(
            "requested_budget IS NULL OR requested_budget >= 0",
            name="ck_department_allocations_request_nonnegative",
        ),
        sa.CheckConstraint(
            "ai_recommended_budget >= 0",
            name="ck_department_allocations_recommendation_nonnegative",
        ),
        sa.CheckConstraint(
            "approved_budget IS NULL OR approved_budget >= 0",
            name="ck_department_allocations_approved_nonnegative",
        ),
        sa.ForeignKeyConstraint(["annual_budget_id"], ["annual_budgets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("annual_budget_id", "department", name="uq_budget_department"),
    )
    op.create_index(op.f("ix_department_allocations_annual_budget_id"), "department_allocations", ["annual_budget_id"])
    op.create_index(op.f("ix_department_allocations_department"), "department_allocations", ["department"])
    op.create_index(op.f("ix_department_allocations_id"), "department_allocations", ["id"])

    op.create_table(
        "budget_revisions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("annual_budget_id", sa.Integer(), nullable=False),
        sa.Column("allocation_id", sa.Integer(), nullable=True),
        sa.Column("department", sa.String(length=80), nullable=True),
        sa.Column("revision_type", sa.String(length=24), nullable=False),
        sa.Column("previous_amount", sa.Numeric(precision=16, scale=2), nullable=True),
        sa.Column("revised_amount", sa.Numeric(precision=16, scale=2), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("changed_by", sa.Integer(), nullable=False),
        sa.Column("changed_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["allocation_id"], ["department_allocations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["annual_budget_id"], ["annual_budgets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["changed_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_budget_revisions_allocation_id"), "budget_revisions", ["allocation_id"])
    op.create_index(op.f("ix_budget_revisions_annual_budget_id"), "budget_revisions", ["annual_budget_id"])
    op.create_index(op.f("ix_budget_revisions_changed_by"), "budget_revisions", ["changed_by"])
    op.create_index(op.f("ix_budget_revisions_id"), "budget_revisions", ["id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_budget_revisions_id"), table_name="budget_revisions")
    op.drop_index(op.f("ix_budget_revisions_changed_by"), table_name="budget_revisions")
    op.drop_index(op.f("ix_budget_revisions_annual_budget_id"), table_name="budget_revisions")
    op.drop_index(op.f("ix_budget_revisions_allocation_id"), table_name="budget_revisions")
    op.drop_table("budget_revisions")
    op.drop_index(op.f("ix_department_allocations_id"), table_name="department_allocations")
    op.drop_index(op.f("ix_department_allocations_department"), table_name="department_allocations")
    op.drop_index(op.f("ix_department_allocations_annual_budget_id"), table_name="department_allocations")
    op.drop_table("department_allocations")
    op.drop_index(op.f("ix_annual_budgets_id"), table_name="annual_budgets")
    op.drop_index(op.f("ix_annual_budgets_financial_year"), table_name="annual_budgets")
    op.drop_index(op.f("ix_annual_budgets_created_by"), table_name="annual_budgets")
    op.drop_table("annual_budgets")
