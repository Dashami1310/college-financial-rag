import json

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app import models, schemas
from app.auth import get_current_user
from app.services.rag_pipeline import answer_question, load_vectorstore, build_vectorstore_for_user
from app.services.query_classifier import classify_query
from app.services.data_processing import records_to_dataframe

router = APIRouter(prefix="/api/rag", tags=["RAG Financial Assistant"])


@router.post("/chat", response_model=schemas.ChatResponse)
def chat(
    payload: schemas.ChatRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    # Ensure a per-user vector index exists (lazily build if needed, e.g.
    # after a fresh server restart where the in-memory cache is empty but
    # data exists). Every user's index is fully isolated from every other
    # user's, and now spans BOTH structured transactions and section-aware
    # PDF audit-report chunks — see rag_pipeline.build_vectorstore_for_user.
    query_type = classify_query(payload.question)
    if query_type != "unsupported" and load_vectorstore(current_user.id) is None:
        try:
            build_vectorstore_for_user(db, user_id=current_user.id)
        except Exception as e:
            # Non-fatal: the SQL half of the hybrid pipeline (and the
            # extractive fallback) still work without a vector index —
            # retrieve_context() will simply return no narrative sources.
            print(f"[WARN] Vector store build failed for user {current_user.id}: {e}")

    # SQL+RAG hybrid: pass the user's transaction ledger so numeric
    # questions ("What is total income?") get an exact computed answer
    # instead of an LLM guess, combined with retrieved narrative context.
    txn_df = (
        records_to_dataframe(db, user_id=current_user.id, report_id=payload.report_id)
        if query_type != "unsupported"
        else None
    )

    budget_rows = (
        db.query(models.AnnualBudget)
        .order_by(models.AnnualBudget.financial_year.desc())
        .all()
    )
    budget_transactions = records_to_dataframe(db)
    budget_context = []
    for budget in budget_rows:
        allocations = list(budget.allocations)
        if current_user.role.value == models.UserRole.HOD.value:
            if not current_user.department:
                allocations = []
            else:
                allocations = [
                    row for row in allocations
                    if row.department.casefold() == current_user.department.casefold()
                ]
        if current_user.role.value == models.UserRole.HOD.value and not allocations:
            continue

        actuals = {}
        if budget_transactions is not None and not budget_transactions.empty:
            current_year = budget_transactions[
                budget_transactions["financial_year"].astype(str) == budget.financial_year
            ]
            actuals = {
                str(department): float(amount)
                for department, amount in current_year.groupby("department")[
                    "actual_expenditure"
                ].sum().items()
            }
        if current_user.role.value == models.UserRole.HOD.value:
            actuals = {
                department: amount for department, amount in actuals.items()
                if department.casefold() == (current_user.department or "").casefold()
            }
        allocation_context = []
        for allocation in allocations:
            latest_manual_revision = next(
                (
                    revision for revision in sorted(
                        allocation.revisions,
                        key=lambda item: item.changed_at,
                        reverse=True,
                    )
                    if revision.revision_type == "allocation"
                ),
                None,
            )
            allocation_context.append({
                "department": allocation.department,
                "previous_budget": float(allocation.previous_budget) if allocation.previous_budget is not None else None,
                "historical_expenditure": float(allocation.historical_expenditure or 0),
                "historical_utilization_pct": (
                    float(allocation.historical_utilization_pct)
                    if allocation.historical_utilization_pct is not None else None
                ),
                "forecasted_expenditure": (
                    float(allocation.forecasted_expenditure)
                    if allocation.forecasted_expenditure is not None else None
                ),
                "requested_budget": (
                    float(allocation.requested_budget) if allocation.requested_budget is not None else None
                ),
                "requirement_reason": allocation.requirement_reason,
                "ai_recommended_budget": float(allocation.ai_recommended_budget or 0),
                "approved_budget": (
                    float(allocation.approved_budget) if allocation.approved_budget is not None else None
                ),
                "actual_expenditure": actuals.get(allocation.department, 0.0),
                "allocation_reason": allocation.allocation_reason,
                "manual_revision_reason": (
                    latest_manual_revision.reason if latest_manual_revision else None
                ),
                "missing_information": allocation.missing_information,
            })
        budget_context.append({
            "id": budget.id,
            "financial_year": budget.financial_year,
            "total_budget": (
                None if current_user.role.value == models.UserRole.HOD.value
                else float(budget.total_budget)
            ),
            "status": budget.status,
            "allocations": allocation_context,
        })

    result = answer_question(
        payload.question,
        user_id=current_user.id,
        transactions_df=txn_df,
        budget_context=budget_context,
    )

    db.add(models.ChatHistory(
        user_email=current_user.email,
        report_id=payload.report_id,
        question=result["question"],
        answer=result["answer"],
        sources=json.dumps(result["sources"]),
        query_type=result["query_type"],
    ))
    db.commit()

    return schemas.ChatResponse(**result)


@router.get("/history")
def chat_history(
    limit: int = 20,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    rows = (
        db.query(models.ChatHistory)
        .filter(models.ChatHistory.user_email == current_user.email)
        .order_by(models.ChatHistory.created_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": r.id,
            "question": r.question,
            "answer": r.answer,
            "created_at": r.created_at,
        }
        for r in reversed(rows)
    ]


@router.post("/reindex")
def reindex(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Manually rebuilds the FAISS vector index for the current user,
    combining their transactions and audit-report chunks."""
    vs = build_vectorstore_for_user(db, user_id=current_user.id)
    if vs is None:
        return {"status": "no_data", "documents_indexed": 0}
    return {"status": "ok"}
