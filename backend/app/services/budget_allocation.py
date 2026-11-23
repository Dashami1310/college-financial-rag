from __future__ import annotations

import re
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd

from app.services.forecasting import forecast_all_departments

CENT = Decimal("0.01")
_YEAR_RE = re.compile(r"(20\d{2})")
_QUARTERS = {"Q1", "Q2", "Q3", "Q4"}


def _money(value) -> Decimal:
    if value is None or pd.isna(value):
        return Decimal("0.00")
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def financial_year_start(value: str) -> Optional[int]:
    match = _YEAR_RE.search(str(value))
    return int(match.group(1)) if match else None


def analyze_historical_spending(
    transactions: pd.DataFrame,
    financial_year: str,
    previous_approved: Optional[Dict[str, Decimal]] = None,
    previous_approved_year: Optional[str] = None,
    requirements: Optional[Dict[str, Decimal]] = None,
    additional_departments: Optional[Iterable[str]] = None,
) -> Tuple[List[Dict], List[str]]:
    """Build department-level evidence using only records before the target FY."""
    previous_approved = previous_approved or {}
    requirements = requirements or {}
    warnings: List[str] = []
    target_start = financial_year_start(financial_year)

    if transactions.empty:
        history = transactions.copy()
    else:
        history = transactions.copy()
        history["_fy_start"] = history["financial_year"].map(financial_year_start)
        history = history[
            history["_fy_start"].notna()
            & (history["_fy_start"] < target_start)
            & (history["department"].astype(str).str.casefold() != "institution")
        ].copy()

    departments = set(previous_approved) | set(requirements)
    departments.update(additional_departments or [])
    if not history.empty:
        departments.update(history["department"].dropna().astype(str).str.strip())
    departments.discard("")

    if history.empty and not departments:
        return [], ["No historical departmental financial records or requirements are available."]
    if history.empty:
        warnings.append(
            "No historical transactions precede this financial year; recommendations rely on "
            "available prior approved budgets or submitted requirements."
        )

    forecasts: Dict[str, float] = {}
    if not history.empty:
        history["quarter"] = history["quarter"].astype(str).str.upper()
        try:
            forecast_rows = forecast_all_departments(history)
        except Exception as exc:
            warnings.append(f"Existing forecasting could not produce department forecasts: {exc}")
            forecast_rows = []
        for result in forecast_rows:
            dept = str(result["department"])
            dept_history = history[history["department"].astype(str) == dept]
            periods = dept_history[["financial_year", "quarter"]].drop_duplicates()
            if len(periods) < 2:
                continue
            predicted = max(float(result["predicted_expenditure"]), 0.0)
            cadence = set(dept_history["quarter"].dropna().astype(str).str.upper())
            forecasts[dept] = predicted * 4 if cadence and cadence.issubset(_QUARTERS) else predicted

    results: List[Dict] = []
    for department in sorted(departments, key=str.casefold):
        dept_df = history[history["department"].astype(str).str.strip() == department]
        requirement = _money(requirements.get(department))
        latest_actual = Decimal("0.00")
        latest_budget: Optional[Decimal] = None
        historical_total = Decimal("0.00")
        utilization: Optional[Decimal] = None
        unutilized: Optional[Decimal] = None
        recurring = Decimal("0.00")
        trend: Optional[str] = None
        annual_values: List[Tuple[int, Decimal, Decimal]] = []
        missing: List[str] = []

        if not dept_df.empty:
            grouped = dept_df.groupby("_fy_start", dropna=True).agg(
                actual=("actual_expenditure", "sum"),
                budget=("budget_allocated", "sum"),
            ).sort_index()
            annual_values = [
                (int(year), _money(row["actual"]), _money(row["budget"]))
                for year, row in grouped.iterrows()
            ]
            historical_total = sum((entry[1] for entry in annual_values), Decimal("0.00"))
            latest_year, latest_actual, latest_transaction_budget = annual_values[-1]
            latest_budget = _money(previous_approved.get(department))
            utilization_actual = latest_actual
            approved_start = financial_year_start(previous_approved_year) if previous_approved_year else None
            approved_actual = next(
                (actual for year, actual, _ in annual_values if year == approved_start),
                None,
            )
            if latest_budget > 0 and approved_actual is not None:
                utilization_actual = approved_actual
            else:
                if latest_budget <= 0:
                    latest_budget = None
                if latest_budget is None:
                    latest_budget = latest_transaction_budget if latest_transaction_budget > 0 else None
                else:
                    utilization_actual = None
            if latest_budget is not None and latest_budget > 0 and utilization_actual is not None:
                utilization = (utilization_actual / latest_budget * Decimal("100")).quantize(
                    CENT, rounding=ROUND_HALF_UP
                )
                unutilized = max(latest_budget - utilization_actual, Decimal("0.00"))
            elif latest_budget is not None:
                utilization = None
                unutilized = None
            elif latest_transaction_budget > 0:
                latest_budget = latest_transaction_budget
                utilization = (latest_actual / latest_budget * Decimal("100")).quantize(
                    CENT, rounding=ROUND_HALF_UP
                )
                unutilized = max(latest_budget - latest_actual, Decimal("0.00"))
            if len(annual_values) >= 2:
                first, last = annual_values[0][1], annual_values[-1][1]
                if last > first * Decimal("1.05"):
                    trend = "increasing"
                elif last < first * Decimal("0.95"):
                    trend = "decreasing"
                else:
                    trend = "stable"

            if "major_expense_head" in dept_df.columns:
                recurring_period_counts = (
                    dept_df.dropna(subset=["major_expense_head"])
                    .drop_duplicates(["major_expense_head", "financial_year", "quarter"])
                    .groupby("major_expense_head")
                    .size()
                )
                recurring_names = set(recurring_period_counts[recurring_period_counts >= 2].index)
                if recurring_names:
                    recurring = _money(
                        dept_df[dept_df["major_expense_head"].isin(recurring_names)]
                        ["actual_expenditure"].sum()
                    )
        else:
            prior_budget = _money(previous_approved.get(department))
            latest_budget = prior_budget if prior_budget > 0 else None
            missing.append("No historical expenditure records")

        forecast = _money(forecasts[department]) if department in forecasts else None
        if forecast is None:
            missing.append("No reliable forecast (fewer than two historical periods or forecast unavailable)")
        if utilization is None:
            missing.append("Previous budget utilisation is unavailable")

        results.append({
            "department": department,
            "previous_budget": latest_budget,
            "historical_expenditure": historical_total,
            "historical_utilization_pct": utilization,
            "unutilized_budget": unutilized,
            "recurring_expenses": recurring,
            "historical_trend": trend,
            "forecasted_expenditure": forecast,
            "requested_budget": requirement if department in requirements else None,
            "latest_actual_expenditure": latest_actual,
            "annual_average": (
                historical_total / Decimal(len(annual_values))
                if annual_values else Decimal("0.00")
            ),
            "missing_information": "; ".join(missing) if missing else None,
        })

    return results, warnings


def recommend_department_allocations(
    total_budget: Decimal,
    department_data: Iterable[Dict],
    priorities: Optional[Dict[str, Decimal]] = None,
) -> Tuple[Dict[str, Decimal], Dict[str, str], List[str]]:
    """Allocate proportionally by evidence-based need, then reconcile to cents.

    Need blends annualized forecast (50%), latest actual (30%), and the
    historical annual average (20%). A previous approved budget blends in at
    15%, a submitted request at 25%, historical trend adjusts need by +/-10%,
    and recurring spending adds up to 10% based on its share of history.
    Prior utilisation scales need from 0.75x to 1.125x, and the administrator's
    positive priority is a final multiplier. Departments with no spend evidence,
    forecast, or request receive no invented share; their budget remains
    unallocated.
    """
    budget = _money(total_budget)
    priorities = priorities or {}
    rows = list(department_data)
    raw_weights: List[float] = []
    explanations: Dict[str, str] = {}
    warnings: List[str] = []

    for row in rows:
        department = row["department"]
        forecast = row.get("forecasted_expenditure")
        latest = _money(row.get("latest_actual_expenditure"))
        average = _money(row.get("annual_average"))
        previous_budget = row.get("previous_budget")
        previous = _money(previous_budget) if previous_budget is not None else Decimal("0.00")
        historical_total = _money(row.get("historical_expenditure"))
        recurring = _money(row.get("recurring_expenses"))
        requested = row.get("requested_budget")
        request = _money(requested) if requested is not None else Decimal("0.00")

        evidenced = forecast is not None or latest > 0 or average > 0 or previous > 0
        if not evidenced and request <= 0:
            raw_weights.append(0.0)
            warnings.append(
                f"{department} has no historical expenditure, reliable forecast, or submitted requirement; "
                "its allocation remains zero."
            )
            explanations[department] = (
                "No historical expenditure, reliable forecast, or submitted requirement; "
                "no amount was allocated."
            )
            continue

        forecast_value = _money(forecast) if forecast is not None else None
        if forecast_value is not None and (latest > 0 or average > 0):
            need = (
                forecast_value * Decimal("0.50")
                + latest * Decimal("0.30")
                + average * Decimal("0.20")
            )
        elif forecast_value is not None:
            need = forecast_value
        else:
            need = latest * Decimal("0.60") + average * Decimal("0.40")

        if previous > 0:
            need = (
                need * Decimal("0.85") + previous * Decimal("0.15")
                if need > 0 else previous
            )
        if request > 0:
            need = need * Decimal("0.75") + request * Decimal("0.25")

        trend = row.get("historical_trend")
        trend_factor = {
            "increasing": Decimal("1.10"),
            "decreasing": Decimal("0.90"),
        }.get(trend, Decimal("1.00"))
        recurring_ratio = (
            min(recurring / historical_total, Decimal("1"))
            if historical_total > 0 else Decimal("0")
        )
        recurring_factor = Decimal("1") + recurring_ratio * Decimal("0.10")
        need *= trend_factor * recurring_factor

        utilization = row.get("historical_utilization_pct")
        utilization_ratio = (
            min(max(_money(utilization) / Decimal("100"), Decimal("0")), Decimal("1.5"))
            if utilization is not None else Decimal("1")
        )
        utilization_factor = Decimal("0.75") + utilization_ratio * Decimal("0.25")
        priority = Decimal(str(priorities.get(department, 1)))
        weighted_need = max(need, Decimal("0.00")) * utilization_factor * priority
        weight = float(weighted_need)
        if not np.isfinite(weight) or weight < 0:
            weight = 0.0
        raw_weights.append(weight)

        factors = []
        if forecast_value is not None:
            factors.append("forecast")
        if latest > 0 or average > 0:
            factors.append("historical expenditure")
        if previous > 0:
            factors.append("previous approved budget")
        if request > 0:
            factors.append("submitted request")
        if trend and trend != "stable":
            factors.append(f"{trend} historical trend")
        if recurring > 0:
            factors.append("recurring expenses")
        explanations[department] = (
            f"Weighted from {', '.join(factors)}; adjusted for historical utilisation "
            f"and management priority ({priority})."
        )

    weights = np.asarray(raw_weights, dtype=float)
    weight_total = float(weights.sum())
    allocations = {row["department"]: Decimal("0.00") for row in rows}
    if budget <= 0 or not np.isfinite(weight_total) or weight_total <= 0:
        warnings.append(
            "Insufficient historical data, forecasts, or departmental requirements to recommend an allocation. "
            "The budget remains unallocated until evidence is provided."
        )
        return allocations, explanations, warnings

    exact_shares = [
        budget * Decimal(str(weight)) / Decimal(str(weight_total))
        for weight in weights
    ]
    rounded_down = [share.quantize(CENT, rounding=ROUND_DOWN) for share in exact_shares]
    cents_left = int((budget - sum(rounded_down, Decimal("0.00"))) / CENT)
    order = sorted(
        range(len(rows)),
        key=lambda index: exact_shares[index] - rounded_down[index],
        reverse=True,
    )
    for index in order[:cents_left]:
        rounded_down[index] += CENT

    for row, amount in zip(rows, rounded_down):
        allocations[row["department"]] = amount
    return allocations, explanations, warnings
