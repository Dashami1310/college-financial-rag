import unittest
from decimal import Decimal
from unittest.mock import patch

import pandas as pd

from app.services.budget_allocation import (
    analyze_historical_spending,
    recommend_department_allocations,
)
from app.services.rag_pipeline import answer_budget_question, answer_question


class BudgetAllocationTests(unittest.TestCase):
    def test_analysis_uses_only_prior_department_records_and_existing_forecast(self):
        transactions = pd.DataFrame([
            {
                "financial_year": "2023-2024",
                "quarter": "Q1",
                "department": "CSE",
                "budget_allocated": 100,
                "actual_expenditure": 100,
                "major_expense_head": "Salary",
            },
            {
                "financial_year": "2024-2025",
                "quarter": "Q1",
                "department": "CSE",
                "budget_allocated": 300,
                "actual_expenditure": 200,
                "major_expense_head": "Salary",
            },
            {
                "financial_year": "2025-2026",
                "quarter": "Q1",
                "department": "CSE",
                "budget_allocated": 800,
                "actual_expenditure": 700,
                "major_expense_head": "Salary",
            },
            {
                "financial_year": "2024-2025",
                "quarter": "Annual",
                "department": "Institution",
                "budget_allocated": 0,
                "actual_expenditure": 900,
                "major_expense_head": "All",
            },
        ])
        with patch(
            "app.services.budget_allocation.forecast_all_departments",
            return_value=[{"department": "CSE", "predicted_expenditure": 40}],
        ):
            analysis, warnings = analyze_historical_spending(
                transactions,
                "2025-2026",
                previous_approved={"CSE": Decimal("400.00")},
                previous_approved_year="2024-2025",
            )

        cse = analysis[0]
        self.assertEqual(cse["department"], "CSE")
        self.assertEqual(cse["historical_expenditure"], Decimal("300.00"))
        self.assertEqual(cse["previous_budget"], Decimal("400.00"))
        self.assertEqual(cse["historical_utilization_pct"], Decimal("50.00"))
        self.assertEqual(cse["unutilized_budget"], Decimal("200.00"))
        self.assertEqual(cse["forecasted_expenditure"], Decimal("160.00"))
        self.assertEqual(cse["recurring_expenses"], Decimal("300.00"))
        self.assertEqual(cse["historical_trend"], "increasing")
        self.assertFalse(any("Institution" in warning for warning in warnings))

    def test_recommendations_reconcile_to_budget_and_apply_priority(self):
        data = [
            {
                "department": "CSE",
                "forecasted_expenditure": Decimal("100.00"),
                "latest_actual_expenditure": Decimal("90.00"),
                "annual_average": Decimal("80.00"),
                "requested_budget": None,
                "historical_utilization_pct": Decimal("100.00"),
            },
            {
                "department": "AIML",
                "forecasted_expenditure": Decimal("100.00"),
                "latest_actual_expenditure": Decimal("90.00"),
                "annual_average": Decimal("80.00"),
                "requested_budget": None,
                "historical_utilization_pct": Decimal("100.00"),
            },
        ]
        allocations, explanations, warnings = recommend_department_allocations(
            Decimal("1000.00"),
            data,
            priorities={"AIML": Decimal("2.0")},
        )

        self.assertEqual(sum(allocations.values()), Decimal("1000.00"))
        self.assertGreater(allocations["AIML"], allocations["CSE"])
        self.assertIn("management priority", explanations["AIML"])
        self.assertEqual(warnings, [])

    def test_missing_evidence_stays_unallocated_instead_of_equal_split(self):
        data = [
            {
                "department": "NoData",
                "forecasted_expenditure": None,
                "latest_actual_expenditure": Decimal("0"),
                "annual_average": Decimal("0"),
                "requested_budget": None,
                "historical_utilization_pct": None,
            },
            {
                "department": "Supported",
                "forecasted_expenditure": Decimal("100"),
                "latest_actual_expenditure": Decimal("100"),
                "annual_average": Decimal("100"),
                "requested_budget": None,
                "historical_utilization_pct": Decimal("100"),
            },
        ]
        allocations, _, warnings = recommend_department_allocations(
            Decimal("1000.00"), data
        )

        self.assertEqual(allocations["NoData"], Decimal("0.00"))
        self.assertEqual(allocations["Supported"], Decimal("1000.00"))
        self.assertTrue(warnings)

    def test_fractional_budget_is_reconciled_to_exact_cents(self):
        data = [
            {
                "department": name,
                "forecasted_expenditure": Decimal(amount),
                "latest_actual_expenditure": Decimal(amount),
                "annual_average": Decimal(amount),
                "requested_budget": None,
                "historical_utilization_pct": Decimal("100"),
            }
            for name, amount in (("CSE", "20"), ("AIML", "30"), ("ECE", "40"))
        ]
        allocations, _, _ = recommend_department_allocations(Decimal("10.01"), data)

        self.assertEqual(sum(allocations.values()), Decimal("10.01"))
        self.assertTrue(all(amount >= 0 for amount in allocations.values()))

    def test_departmental_request_can_support_new_department_without_history(self):
        data = [{
            "department": "New Department",
            "forecasted_expenditure": None,
            "latest_actual_expenditure": Decimal("0"),
            "annual_average": Decimal("0"),
            "requested_budget": Decimal("500.00"),
            "historical_utilization_pct": None,
        }]
        allocations, explanations, _ = recommend_department_allocations(
            Decimal("900.00"), data
        )

        self.assertEqual(allocations["New Department"], Decimal("900.00"))
        self.assertIn("submitted request", explanations["New Department"])

    def test_budget_rag_answers_remaining_amount_from_saved_budget_facts(self):
        answer = answer_budget_question(
            "How much budget remains for FY 2027-2028?",
            [{
                "id": 1,
                "financial_year": "2027-2028",
                "total_budget": 1000.00,
                "status": "AI Recommended",
                "allocations": [
                    {"department": "CSE", "approved_budget": 200, "ai_recommended_budget": 200},
                    {"department": "AIML", "approved_budget": 100, "ai_recommended_budget": 100},
                ],
            }],
        )

        self.assertIn("₹700.00 unallocated", answer)
        self.assertIn("AI Recommended", answer)

    def test_hod_cannot_query_institution_wide_budget_remainder(self):
        answer = answer_budget_question(
            "How much budget remains?",
            [{
                "id": 1,
                "financial_year": "2027-2028",
                "total_budget": None,
                "status": "Approved",
                "allocations": [
                    {"department": "CSE", "approved_budget": 200, "ai_recommended_budget": 200},
                ],
            }],
        )

        self.assertIn("not the institution-wide unallocated reserve", answer)

    def test_budget_rag_uses_saved_allocation_reasons_and_yearly_utilisation(self):
        context = [
            {
                "id": 2,
                "financial_year": "2027-2028",
                "total_budget": 1000,
                "status": "Approved",
                "allocations": [{
                    "department": "CSE",
                    "approved_budget": 400,
                    "ai_recommended_budget": 350,
                    "actual_expenditure": 250,
                    "allocation_reason": "Weighted from forecast and historical expenditure.",
                    "manual_revision_reason": "Lab equipment was required.",
                }],
            },
            {
                "id": 1,
                "financial_year": "2026-2027",
                "total_budget": 900,
                "status": "Approved",
                "allocations": [{
                    "department": "CSE",
                    "approved_budget": 300,
                    "ai_recommended_budget": 300,
                    "actual_expenditure": 200,
                }],
            },
        ]
        explanation = answer_budget_question("Why was CSE allocated this budget?", context)
        underutilization = answer_budget_question(
            "Which departments have consistently underutilized budgets?", context
        )

        self.assertIn("Lab equipment was required", explanation)
        self.assertIn("CSE", underutilization)
        self.assertIn("2026-2027", underutilization)
        self.assertIn("2027-2028", underutilization)

    def test_rag_route_uses_deterministic_budget_facts_without_llm_retrieval(self):
        context = [{
            "id": 1,
            "financial_year": "2027-2028",
            "total_budget": 1000.00,
            "status": "Approved",
            "allocations": [
                {"department": "CSE", "approved_budget": 700, "ai_recommended_budget": 700},
                {"department": "AIML", "approved_budget": 200, "ai_recommended_budget": 200},
            ],
        }]
        with patch("app.services.rag_pipeline.retrieve_context") as retrieve:
            response = answer_question(
                "How much institutional budget remains for FY 2027-2028?",
                user_id=1,
                budget_context=context,
            )

        self.assertEqual(response["generation_mode"], "calculated")
        self.assertIn("₹100.00 unallocated", response["answer"])
        retrieve.assert_not_called()


if __name__ == "__main__":
    unittest.main()
