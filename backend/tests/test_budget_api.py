import unittest
from decimal import Decimal

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.auth import get_current_user
from app.database import Base, get_db
from app.routers.budget import router as budget_router


class BudgetApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        self.Session = sessionmaker(
            bind=self.engine,
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
        Base.metadata.create_all(bind=self.engine)
        with self.Session() as db:
            self.admin = models.User(
                name="Admin", email="admin@example.test", password_hash="x",
                role=models.UserRole.ADMIN,
            )
            self.staff = models.User(
                name="Staff", email="staff@example.test", password_hash="x",
                role=models.UserRole.ACCOUNTS_STAFF,
            )
            self.hod = models.User(
                name="HOD", email="hod@example.test", password_hash="x",
                role=models.UserRole.HOD, department="CSE",
            )
            db.add_all([self.admin, self.staff, self.hod])
            db.commit()
            db.refresh(self.admin)
            db.refresh(self.staff)
            db.refresh(self.hod)
            self.admin_id = self.admin.id
            self.staff_id = self.staff.id
            self.hod_id = self.hod.id

            report = models.Report(
                user_id=self.admin_id,
                report_name="Historical",
                report_year="2025-2026",
                report_type=models.ReportType.CSV,
                status=models.ReportStatus.READY,
            )
            db.add(report)
            db.flush()
            transactions = []
            for department, values in {
                "CSE": (100, 120),
                "AIML": (80, 90),
            }.items():
                for quarter, expenditure in zip(("Q1", "Q2"), values):
                    transactions.append(models.Transaction(
                        report_id=report.id,
                        user_id=self.admin_id,
                        financial_year="2025-2026",
                        quarter=quarter,
                        department=department,
                        budget_allocated=250,
                        actual_expenditure=expenditure,
                        remaining_budget=250 - expenditure,
                        major_expense_head="Salary",
                        number_of_transactions=1,
                    ))
            db.add_all(transactions)
            db.commit()

        self.current_user = self.admin
        self.app = FastAPI()
        self.app.include_router(budget_router)

        def db_override():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        def user_override():
            return self.current_user

        self.app.dependency_overrides[get_db] = db_override
        self.app.dependency_overrides[get_current_user] = user_override
        self.client = TestClient(self.app)

    def tearDown(self):
        self.client.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def test_create_generate_validate_manual_edit_and_preserve_years(self):
        created = self.client.post(
            "/api/budget",
            json={"financial_year": "2027-2028", "total_budget": 1000},
        )
        self.assertEqual(created.status_code, 201, created.text)
        budget_id = created.json()["id"]

        priority = self.client.post(
            f"/api/budget/{budget_id}/priorities",
            json={"department": "CSE", "priority": 3},
        )
        self.assertEqual(priority.status_code, 200, priority.text)

        generated = self.client.post(
            f"/api/budget/{budget_id}/generate-allocation"
        )
        self.assertEqual(generated.status_code, 200, generated.text)
        allocations = generated.json()["allocations"]
        self.assertEqual({row["department"] for row in allocations}, {"CSE", "AIML"})
        self.assertEqual(
            sum(Decimal(str(row["ai_recommended_budget"])) for row in allocations),
            Decimal("1000.0"),
        )
        cse = next(row for row in allocations if row["department"] == "CSE")
        aiml = next(row for row in allocations if row["department"] == "AIML")
        self.assertGreater(cse["ai_recommended_budget"], aiml["ai_recommended_budget"])
        self.assertEqual(cse["priority"], 3.0)

        allocation = allocations[0]
        over_budget = self.client.put(
            f"/api/budget/{budget_id}/allocations/{allocation['id']}",
            json={"approved_budget": 1001, "reason": "Too much"},
        )
        self.assertEqual(over_budget.status_code, 422)
        self.assertIn("exceed", over_budget.json()["detail"])

        revised_amount = max(0, allocation["approved_budget"] - 10)
        updated = self.client.put(
            f"/api/budget/{budget_id}/allocations/{allocation['id']}",
            json={"approved_budget": revised_amount, "reason": "Adjust for demand"},
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        history = self.client.get(f"/api/budget/{budget_id}/history")
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.json()[0]["revised_amount"], revised_amount)

        approved = self.client.post(f"/api/budget/{budget_id}/approve")
        self.assertEqual(approved.status_code, 200, approved.text)
        self.assertEqual(approved.json()["status"], "Approved")

        total_update = self.client.put(
            f"/api/budget/{budget_id}",
            json={"total_budget": 1200, "reason": "Additional grant approved"},
        )
        self.assertEqual(total_update.status_code, 200, total_update.text)
        history_after_total_update = self.client.get(f"/api/budget/{budget_id}/history")
        self.assertEqual(history_after_total_update.json()[0]["revision_type"], "institutional_total")
        self.assertEqual(history_after_total_update.json()[0]["reason"], "Additional grant approved")

        second = self.client.post(
            "/api/budget",
            json={"financial_year": "2028-2029", "total_budget": 2000},
        )
        self.assertEqual(second.status_code, 201, second.text)
        first_again = self.client.get(f"/api/budget/{budget_id}")
        self.assertEqual(first_again.json()["status"], "Approved")
        self.assertEqual(len(self.client.get("/api/budget").json()), 2)

        with self.Session() as db:
            saved = db.query(models.DepartmentAllocation).filter_by(id=allocation["id"]).one()
            self.assertEqual(Decimal(str(saved.approved_budget)), Decimal(str(revised_amount)))

    def test_non_admin_cannot_edit_and_hod_scope_is_department_limited(self):
        created = self.client.post(
            "/api/budget",
            json={"financial_year": "2027-2028", "total_budget": 1000},
        )
        budget_id = created.json()["id"]
        generated = self.client.post(f"/api/budget/{budget_id}/generate-allocation")
        allocation = next(row for row in generated.json()["allocations"] if row["department"] == "CSE")

        self.current_user = self.staff
        forbidden = self.client.put(
            f"/api/budget/{budget_id}/allocations/{allocation['id']}",
            json={"approved_budget": 1, "reason": "Not permitted"},
        )
        self.assertEqual(forbidden.status_code, 403)

        self.current_user = self.hod
        detail = self.client.get(f"/api/budget/{budget_id}")
        self.assertEqual(detail.status_code, 200)
        self.assertIsNone(detail.json()["total_budget"])
        self.assertEqual([row["department"] for row in detail.json()["allocations"]], ["CSE"])

        wrong_department = self.client.post(
            f"/api/budget/{budget_id}/requirements",
            json={
                "department": "AIML",
                "requested_budget": 500,
                "reason": "Department request",
            },
        )
        self.assertEqual(wrong_department.status_code, 403)


if __name__ == "__main__":
    unittest.main()
