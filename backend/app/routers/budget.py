from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional, Tuple

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.auth import get_current_user, require_roles
from app.database import get_db
from app.services.budget_allocation import (
    analyze_historical_spending,
    financial_year_start,
    recommend_department_allocations,
)
from app.services.data_processing import records_to_dataframe

router = APIRouter(prefix="/api/budget", tags=["Annual Budget Management"])
_MONEY_CENT = Decimal("0.01")
_ADMIN = models.UserRole.ADMIN.value


def _decimal(value) -> Decimal:
    if value is None:
        return Decimal("0.00")
    return Decimal(str(value)).quantize(_MONEY_CENT, rounding=ROUND_HALF_UP)


def _number(value) -> Optional[float]:
    return None if value is None else float(value)


def _get_budget(
    db: Session, budget_id: int, lock: bool = False
) -> models.AnnualBudget:
    query = db.query(models.AnnualBudget).filter(
        models.AnnualBudget.id == budget_id
    )
    if lock:
        query = query.with_for_update()
    budget = query.first()
    if budget is None:
        raise HTTPException(status_code=404, detail="Annual budget not found.")
    return budget


def _visible_allocations(
    budget: models.AnnualBudget, user: models.User
) -> List[models.DepartmentAllocation]:
    allocations = list(budget.allocations)
    if user.role.value == models.UserRole.HOD.value:
        department = (user.department or "").casefold()
        return [
            row for row in allocations
            if row.department.casefold() == department
        ]
    return allocations


def _summary(
    budget: models.AnnualBudget,
    allocations: List[models.DepartmentAllocation],
    user: models.User,
) -> Dict:
    recommended = sum(
        (_decimal(row.ai_recommended_budget) for row in allocations), Decimal("0.00")
    )
    approved = sum(
        (_decimal(row.approved_budget) for row in allocations), Decimal("0.00")
    )
    is_hod = user.role.value == models.UserRole.HOD.value
    total = None if is_hod else float(budget.total_budget)
    return {
        "id": budget.id,
        "financial_year": budget.financial_year,
        "total_budget": total,
        "status": budget.status,
        "recommended_total": float(recommended),
        "approved_total": float(approved),
        "remaining_budget": (
            None if is_hod else float(_decimal(budget.total_budget) - approved)
        ),
        "allocation_count": len(allocations),
        "created_at": budget.created_at,
        "updated_at": budget.updated_at,
    }


def _transaction_dataframe(db: Session) -> pd.DataFrame:
    return records_to_dataframe(db)


def _department_actuals(
    db: Session, financial_year: str, user: models.User
) -> Dict[str, Decimal]:
    transactions = _transaction_dataframe(db)
    if transactions.empty:
        return {}
    transactions = transactions[transactions["financial_year"].astype(str) == financial_year]
    if user.role.value == models.UserRole.HOD.value:
        transactions = transactions[
            transactions["department"].astype(str).str.casefold()
            == (user.department or "").casefold()
        ]
    if transactions.empty:
        return {}
    sums = transactions.groupby("department")["actual_expenditure"].sum()
    return {str(dept): _decimal(value) for dept, value in sums.items()}


def _allocation_out(
    row: models.DepartmentAllocation, actual: Decimal
) -> Dict:
    approved = _decimal(row.approved_budget) if row.approved_budget is not None else None
    utilization = (
        float((actual / approved * Decimal("100")).quantize(_MONEY_CENT))
        if approved and approved > 0 else None
    )
    return {
        "id": row.id,
        "department": row.department,
        "previous_budget": _number(row.previous_budget),
        "historical_expenditure": float(_decimal(row.historical_expenditure)),
        "historical_utilization_pct": _number(row.historical_utilization_pct),
        "unutilized_budget": _number(row.unutilized_budget),
        "recurring_expenses": float(_decimal(row.recurring_expenses)),
        "historical_trend": row.historical_trend,
        "forecasted_expenditure": _number(row.forecasted_expenditure),
        "requested_budget": _number(row.requested_budget),
        "requirement_reason": row.requirement_reason,
        "ai_recommended_budget": float(_decimal(row.ai_recommended_budget)),
        "approved_budget": _number(row.approved_budget),
        "priority": float(row.priority),
        "actual_expenditure": float(actual),
        "budget_utilization_pct": utilization,
        "allocation_reason": row.allocation_reason,
        "missing_information": row.missing_information,
    }


def _prior_approved_allocations(
    db: Session, financial_year: str
) -> Tuple[Optional[str], Dict[str, Decimal]]:
    target_start = financial_year_start(financial_year)
    budgets = (
        db.query(models.AnnualBudget)
        .filter(models.AnnualBudget.status == "Approved")
        .all()
    )
    eligible = [
        row for row in budgets
        if financial_year_start(row.financial_year) is not None
        and financial_year_start(row.financial_year) < target_start
    ]
    if not eligible:
        return None, {}
    latest = max(eligible, key=lambda row: financial_year_start(row.financial_year))
    return latest.financial_year, {
        row.department: _decimal(row.approved_budget)
        for row in latest.allocations if row.approved_budget is not None
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_annual_budget(
    payload: schemas.AnnualBudgetCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(_ADMIN)),
):
    budget = models.AnnualBudget(
        financial_year=payload.financial_year,
        total_budget=_decimal(payload.total_budget),
        status="Draft",
        created_by=current_user.id,
    )
    db.add(budget)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"A budget for financial year {payload.financial_year} already exists.",
        ) from exc
    db.refresh(budget)
    return _summary(budget, [], current_user)


@router.get("")
def list_annual_budgets(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    budgets = (
        db.query(models.AnnualBudget)
        .order_by(models.AnnualBudget.financial_year.desc())
        .all()
    )
    return [
        _summary(budget, _visible_allocations(budget, current_user), current_user)
        for budget in budgets
    ]


@router.get("/{budget_id}")
def get_annual_budget(
    budget_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    budget = _get_budget(db, budget_id)
    allocations = _visible_allocations(budget, current_user)
    summary = _summary(budget, allocations, current_user)
    actuals = _department_actuals(db, budget.financial_year, current_user)
    summary["allocations"] = [
        _allocation_out(row, actuals.get(row.department, Decimal("0.00")))
        for row in allocations
    ]
    try:
        analysis_warnings = json.loads(budget.analysis_warnings or "[]")
    except json.JSONDecodeError:
        analysis_warnings = ["Stored recommendation warnings could not be read."]
    summary["warnings"] = list(dict.fromkeys(analysis_warnings + [
        row.missing_information
        for row in allocations if row.missing_information
    ]))
    return summary


@router.put("/{budget_id}")
def update_annual_budget(
    budget_id: int,
    payload: schemas.AnnualBudgetUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(_ADMIN)),
):
    budget = _get_budget(db, budget_id, lock=True)
    new_total = _decimal(payload.total_budget)
    approved_total = sum(
        (_decimal(row.approved_budget) for row in budget.allocations),
        Decimal("0.00"),
    )
    if approved_total > new_total:
        excess = approved_total - new_total
        raise HTTPException(
            status_code=422,
            detail=f"Total budget cannot be below current allocations; they exceed it by ₹{excess:,.2f}.",
        )
    old_total = _decimal(budget.total_budget)
    if budget.status == "Approved" and new_total != old_total and not payload.reason:
        raise HTTPException(
            status_code=422,
            detail="A reason is required to revise an approved annual budget.",
        )
    if budget.status == "Approved" and new_total != old_total:
        db.add(models.BudgetRevision(
            annual_budget_id=budget.id,
            department=None,
            revision_type="institutional_total",
            previous_amount=old_total,
            revised_amount=new_total,
            reason=payload.reason,
            changed_by=current_user.id,
        ))
    budget.total_budget = new_total
    budget.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(budget)
    return _summary(budget, _visible_allocations(budget, current_user), current_user)


@router.post("/{budget_id}/generate-allocation")
def generate_allocation(
    budget_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(_ADMIN)),
):
    budget = _get_budget(db, budget_id, lock=True)
    if budget.status == "Approved":
        raise HTTPException(
            status_code=409,
            detail="Approved budgets cannot be regenerated; create a new financial-year budget.",
        )
    has_manual_allocation_changes = any(
        revision.revision_type == "allocation" for revision in budget.revisions
    )
    if has_manual_allocation_changes:
        raise HTTPException(
            status_code=409,
            detail="This budget has manually edited allocations. Create a new budget to regenerate recommendations without overwriting those edits.",
        )

    transactions = _transaction_dataframe(db)
    existing = {row.department: row for row in budget.allocations}
    requirements = {
        row.department: _decimal(row.requested_budget)
        for row in budget.allocations
        if row.requested_budget is not None
    }
    previous_year, previous = _prior_approved_allocations(db, budget.financial_year)
    analysis, warnings = analyze_historical_spending(
        transactions,
        budget.financial_year,
        previous_approved=previous,
        previous_approved_year=previous_year,
        requirements=requirements,
        additional_departments=existing.keys(),
    )
    priorities = {
        row.department: Decimal(str(row.priority))
        for row in budget.allocations
    }
    recommendations, explanations, allocation_warnings = recommend_department_allocations(
        _decimal(budget.total_budget), analysis, priorities
    )
    warnings.extend(allocation_warnings)
    analysis_by_department = {row["department"]: row for row in analysis}

    for department, data in analysis_by_department.items():
        allocation = existing.get(department)
        if allocation is None:
            allocation = models.DepartmentAllocation(
                annual_budget_id=budget.id,
                department=department,
                priority=Decimal("1"),
            )
            db.add(allocation)
        allocation.previous_budget = data["previous_budget"]
        allocation.historical_expenditure = data["historical_expenditure"]
        allocation.historical_utilization_pct = data["historical_utilization_pct"]
        allocation.unutilized_budget = data["unutilized_budget"]
        allocation.recurring_expenses = data["recurring_expenses"]
        allocation.historical_trend = data["historical_trend"]
        allocation.forecasted_expenditure = data["forecasted_expenditure"]
        allocation.ai_recommended_budget = recommendations[department]
        allocation.approved_budget = recommendations[department]
        allocation.allocation_reason = explanations[department]
        allocation.missing_information = data["missing_information"]
        allocation.updated_at = datetime.utcnow()

    budget.status = "AI Recommended"
    budget.analysis_warnings = json.dumps(list(dict.fromkeys(warnings)))
    budget.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(budget)
    result = get_annual_budget(budget.id, db, current_user)
    result["warnings"] = list(dict.fromkeys(result["warnings"]))
    result["formula"] = (
        "Need = 50% annualized forecast + 30% latest historical actual + 20% "
        "historical annual average; blend 15% previous approved budget when available; "
        "blend in 25% of a submitted request; adjust by historical trend (±10%), "
        "recurring-spend share (up to +10%), prior utilisation (0.75x–1.125x), "
        "and management priority before proportional allocation."
    )
    return result


@router.post("/{budget_id}/allocations", status_code=status.HTTP_201_CREATED)
def add_department_allocation(
    budget_id: int,
    payload: schemas.AllocationCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(_ADMIN)),
):
    budget = _get_budget(db, budget_id, lock=True)
    department = payload.department.strip()
    if not department:
        raise HTTPException(status_code=422, detail="Department name cannot be empty.")
    if any(row.department.casefold() == department.casefold() for row in budget.allocations):
        raise HTTPException(status_code=409, detail="This department already has an allocation.")
    amount = _decimal(payload.approved_budget)
    existing_total = sum(
        (_decimal(row.approved_budget) for row in budget.allocations),
        Decimal("0.00"),
    )
    if existing_total + amount > _decimal(budget.total_budget):
        excess = existing_total + amount - _decimal(budget.total_budget)
        raise HTTPException(
            status_code=422,
            detail=f"Allocations exceed the institutional budget by ₹{excess:,.2f}.",
        )
    allocation = models.DepartmentAllocation(
        annual_budget_id=budget.id,
        department=department,
        ai_recommended_budget=Decimal("0.00"),
        approved_budget=amount,
        priority=payload.priority,
        allocation_reason="Added manually by an administrator.",
        missing_information="No historical expenditure or forecast is available for this department.",
    )
    db.add(allocation)
    db.flush()
    db.add(models.BudgetRevision(
        annual_budget_id=budget.id,
        allocation_id=allocation.id,
        department=department,
        revision_type="allocation",
        previous_amount=Decimal("0.00"),
        revised_amount=amount,
        reason=payload.reason,
        changed_by=current_user.id,
    ))
    budget.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(allocation)
    return _allocation_out(allocation, Decimal("0.00"))


@router.post("/{budget_id}/priorities")
def set_department_priority(
    budget_id: int,
    payload: schemas.BudgetPriorityUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(_ADMIN)),
):
    budget = _get_budget(db, budget_id, lock=True)
    if budget.status == "Approved":
        raise HTTPException(
            status_code=409,
            detail="Priorities cannot be changed after budget approval.",
        )
    department = payload.department.strip()
    if not department:
        raise HTTPException(status_code=422, detail="Department name cannot be empty.")
    allocation = next(
        (row for row in budget.allocations if row.department.casefold() == department.casefold()),
        None,
    )
    if allocation is None:
        allocation = models.DepartmentAllocation(
            annual_budget_id=budget.id,
            department=department,
            ai_recommended_budget=Decimal("0.00"),
            approved_budget=Decimal("0.00"),
            priority=payload.priority,
        )
        db.add(allocation)
    else:
        allocation.priority = payload.priority
        allocation.updated_at = datetime.utcnow()
    if budget.status == "AI Recommended":
        budget.status = "Draft"
    budget.updated_at = datetime.utcnow()
    db.commit()
    return {
        "department": allocation.department,
        "priority": float(allocation.priority),
        "budget_status": budget.status,
    }


@router.put("/{budget_id}/allocations/{allocation_id}")
def update_department_allocation(
    budget_id: int,
    allocation_id: int,
    payload: schemas.AllocationUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(_ADMIN)),
):
    budget = _get_budget(db, budget_id)
    allocation = next(
        (row for row in budget.allocations if row.id == allocation_id), None
    )
    if allocation is None:
        raise HTTPException(status_code=404, detail="Department allocation not found.")
    new_amount = _decimal(payload.approved_budget)
    current_total = sum(
        (_decimal(row.approved_budget) for row in budget.allocations),
        Decimal("0.00"),
    )
    revised_total = current_total - _decimal(allocation.approved_budget) + new_amount
    if revised_total > _decimal(budget.total_budget):
        excess = revised_total - _decimal(budget.total_budget)
        raise HTTPException(
            status_code=422,
            detail=f"Allocations exceed the institutional budget by ₹{excess:,.2f}.",
        )
    old_amount = _decimal(allocation.approved_budget)
    old_priority = Decimal(str(allocation.priority))
    new_priority = payload.priority if payload.priority is not None else old_priority
    if new_amount != old_amount:
        db.add(models.BudgetRevision(
            annual_budget_id=budget.id,
            allocation_id=allocation.id,
            department=allocation.department,
            revision_type="allocation",
            previous_amount=old_amount,
            revised_amount=new_amount,
            reason=payload.reason,
            changed_by=current_user.id,
        ))
    elif new_priority != old_priority and budget.status == "Approved":
        db.add(models.BudgetRevision(
            annual_budget_id=budget.id,
            allocation_id=allocation.id,
            department=allocation.department,
            revision_type="priority",
            previous_amount=old_amount,
            revised_amount=new_amount,
            reason=payload.reason,
            changed_by=current_user.id,
        ))
    elif new_priority != old_priority and budget.status != "Approved":
        budget.status = "Draft"
    allocation.approved_budget = new_amount
    allocation.priority = new_priority
    allocation.updated_at = datetime.utcnow()
    budget.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(allocation)
    actuals = _department_actuals(db, budget.financial_year, current_user)
    return _allocation_out(allocation, actuals.get(allocation.department, Decimal("0.00")))


@router.post("/{budget_id}/approve")
def approve_annual_budget(
    budget_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(_ADMIN)),
):
    budget = _get_budget(db, budget_id, lock=True)
    allocations = list(budget.allocations)
    if not allocations:
        raise HTTPException(
            status_code=422,
            detail="Generate recommendations or add departmental allocations before approval.",
        )
    approved_total = sum(
        (_decimal(row.approved_budget) for row in allocations),
        Decimal("0.00"),
    )
    if approved_total > _decimal(budget.total_budget):
        excess = approved_total - _decimal(budget.total_budget)
        raise HTTPException(
            status_code=422,
            detail=f"Allocations exceed the institutional budget by ₹{excess:,.2f}.",
        )
    if approved_total <= 0:
        raise HTTPException(
            status_code=422,
            detail="At least one department must receive a positive allocation before approval.",
        )
    budget.status = "Approved"
    budget.updated_at = datetime.utcnow()
    db.commit()
    return get_annual_budget(budget.id, db, current_user)


@router.get("/{budget_id}/history")
def allocation_history(
    budget_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    _get_budget(db, budget_id)
    query = (
        db.query(models.BudgetRevision, models.User.name)
        .join(models.User, models.BudgetRevision.changed_by == models.User.id)
        .filter(models.BudgetRevision.annual_budget_id == budget_id)
    )
    if current_user.role.value == models.UserRole.HOD.value:
        if not current_user.department:
            return []
        query = query.filter(models.BudgetRevision.department == current_user.department)
    rows = query.order_by(models.BudgetRevision.changed_at.desc()).all()
    return [
        {
            "id": revision.id,
            "department": revision.department,
            "revision_type": revision.revision_type,
            "previous_amount": _number(revision.previous_amount),
            "revised_amount": float(_decimal(revision.revised_amount)),
            "reason": revision.reason,
            "changed_by": revision.changed_by,
            "changed_by_name": name,
            "changed_at": revision.changed_at,
        }
        for revision, name in rows
    ]


@router.post("/{budget_id}/requirements")
def submit_budget_requirement(
    budget_id: int,
    payload: schemas.BudgetRequirementCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(_ADMIN, models.UserRole.HOD.value)),
):
    budget = _get_budget(db, budget_id, lock=True)
    department = payload.department.strip() if payload.department else None
    if current_user.role.value == models.UserRole.HOD.value:
        if not current_user.department:
            raise HTTPException(status_code=403, detail="Your account has no assigned department.")
        if department and department.casefold() != current_user.department.casefold():
            raise HTTPException(status_code=403, detail="HODs may submit requirements only for their own department.")
        department = current_user.department
    if not department:
        raise HTTPException(status_code=422, detail="Department is required.")

    allocation = next(
        (row for row in budget.allocations if row.department.casefold() == department.casefold()),
        None,
    )
    if allocation is None:
        allocation = models.DepartmentAllocation(
            annual_budget_id=budget.id,
            department=department,
            ai_recommended_budget=Decimal("0.00"),
            approved_budget=Decimal("0.00"),
            priority=Decimal("1"),
        )
        db.add(allocation)
        db.flush()

    old_request = (
        _decimal(allocation.requested_budget)
        if allocation.requested_budget is not None else None
    )
    requested = _decimal(payload.requested_budget)
    db.add(models.BudgetRevision(
        annual_budget_id=budget.id,
        allocation_id=allocation.id,
        department=allocation.department,
        revision_type="requirement",
        previous_amount=old_request,
        revised_amount=requested,
        reason=payload.reason,
        changed_by=current_user.id,
    ))
    allocation.requested_budget = requested
    allocation.requirement_reason = payload.reason
    allocation.requested_by = current_user.id
    allocation.requested_at = datetime.utcnow()
    allocation.updated_at = datetime.utcnow()
    if budget.status != "Approved":
        budget.status = "Under Review"
    budget.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(allocation)
    return {
        "status": "submitted",
        "department": allocation.department,
        "requested_budget": float(requested),
        "budget_status": budget.status,
    }
