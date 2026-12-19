import sqlite3
import unittest
from pathlib import Path

from app.repositories.study_planner_repository import (
    StudyPlannerRepository,
)


class StudyPlannerRepositoryIntegrationTests(unittest.TestCase):

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")

        schema_path = (
            Path(__file__).resolve().parents[1]
            / "app"
            / "database"
            / "schema.sql"
        )
        self.db.executescript(schema_path.read_text())

        self.repository = StudyPlannerRepository()

        self.student_id = 201
        self.other_student_id = 202

        self._create_student(self.student_id)
        self._create_student(self.other_student_id)

    def tearDown(self):
        self.db.close()

    def _create_student(self, student_id):
        self.db.execute(
            """
            INSERT INTO USER (
                user_id,
                email,
                password_hash,
                full_name,
                role,
                is_active,
                created_at
            )
            VALUES (?, ?, ?, ?, 'STUDENT', 1, ?)
            """,
            (
                student_id,
                f"student{student_id}@example.test",
                "synthetic-test-hash",
                f"Integration Student {student_id}",
                "2026-01-01T08:00:00",
            ),
        )

        self.db.execute(
            """
            INSERT INTO STUDENT_PROFILE (
                user_id,
                student_number,
                program,
                academic_level
            )
            VALUES (?, ?, 'Test Program', 1)
            """,
            (student_id, f"TEST-{student_id}"),
        )
        self.db.commit()

    def _create_plan(self, student_id=None):
        return self.repository.create_plan(
            self.db,
            student_id=student_id or self.student_id,
            title="Integration Test Plan",
            start_date="2026-01-01",
            end_date="2026-01-31",
            created_at="2026-01-01T08:00",
        )

    def _create_session(self, plan_id, title="Integration Study Session"):
        return self.repository.create_session(
            self.db,
            plan_id=plan_id,
            course_id=None,
            task_id=None,
            title=title,
            scheduled_start="2026-01-05T09:00",
            scheduled_end="2026-01-05T10:00",
            notes="Created by repository integration test.",
            created_at="2026-01-01T08:00",
        )

    def test_create_and_retrieve_plan(self):
        plan_id = self._create_plan()

        plan = self.repository.get_owned_plan(
            self.db,
            plan_id,
            self.student_id,
        )

        self.assertIsNotNone(plan)
        self.assertEqual(plan["title"], "Integration Test Plan")
        self.assertEqual(plan["status"], "ACTIVE")
        self.assertEqual(plan["student_id"], self.student_id)

    def test_plan_is_not_visible_to_another_student(self):
        plan_id = self._create_plan()

        plan = self.repository.get_owned_plan(
            self.db,
            plan_id,
            self.other_student_id,
        )

        self.assertIsNone(plan)

        other_plans = self.repository.list_plans(
            self.db,
            self.other_student_id,
        )
        self.assertEqual(other_plans, [])

    def test_create_plan_with_sessions_is_persisted(self):
        plan_id = self.repository.create_plan_with_sessions(
            self.db,
            student_id=self.student_id,
            title="Generated Integration Plan",
            start_date="2026-01-01",
            end_date="2026-01-31",
            created_at="2026-01-01T08:00",
            sessions=[
                {
                    "course_id": None,
                    "task_id": None,
                    "title": "Review Mathematics",
                    "scheduled_start": "2026-01-05T09:00",
                    "scheduled_end": "2026-01-05T10:00",
                    "notes": "Generated test session.",
                },
                {
                    "course_id": None,
                    "task_id": None,
                    "title": "Practice Programming",
                    "scheduled_start": "2026-01-05T10:15",
                    "scheduled_end": "2026-01-05T11:15",
                    "notes": "Generated test session.",
                },
            ],
        )

        plan = self.repository.get_owned_plan(
            self.db,
            plan_id,
            self.student_id,
        )
        sessions = self.repository.list_sessions(
            self.db,
            self.student_id,
            plan_id=plan_id,
        )

        self.assertIsNotNone(plan)
        self.assertEqual(len(sessions), 2)
        self.assertEqual(
            {item["title"] for item in sessions},
            {"Review Mathematics", "Practice Programming"},
        )

    def test_session_crud_and_status_update(self):
        plan_id = self._create_plan()
        session_id = self._create_session(plan_id)

        created = self.repository.get_owned_session(
            self.db,
            session_id,
            self.student_id,
        )
        self.assertIsNotNone(created)
        self.assertEqual(created["status"], "PLANNED")

        updated = self.repository.update_session(
            self.db,
            session_id=session_id,
            student_id=self.student_id,
            course_id=None,
            task_id=None,
            title="Updated Integration Session",
            scheduled_start="2026-01-05T11:00",
            scheduled_end="2026-01-05T12:00",
            notes="Updated by integration test.",
        )
        self.assertTrue(updated)

        after_edit = self.repository.get_owned_session(
            self.db,
            session_id,
            self.student_id,
        )
        self.assertEqual(
            after_edit["title"],
            "Updated Integration Session",
        )
        self.assertEqual(
            after_edit["scheduled_start"],
            "2026-01-05T11:00",
        )

        status_updated = self.repository.update_session_status(
            self.db,
            session_id=session_id,
            student_id=self.student_id,
            status="COMPLETED",
            actual_start="2026-01-05T11:05",
            actual_end="2026-01-05T11:55",
            notes="Completed by integration test.",
        )
        self.assertTrue(status_updated)

        completed = self.repository.get_owned_session(
            self.db,
            session_id,
            self.student_id,
        )
        self.assertEqual(completed["status"], "COMPLETED")
        self.assertEqual(
            completed["actual_start"],
            "2026-01-05T11:05",
        )
        self.assertEqual(
            completed["actual_end"],
            "2026-01-05T11:55",
        )

    def test_session_is_not_visible_to_another_student(self):
        plan_id = self._create_plan()
        session_id = self._create_session(plan_id)

        session = self.repository.get_owned_session(
            self.db,
            session_id,
            self.other_student_id,
        )

        self.assertIsNone(session)

        other_sessions = self.repository.list_sessions(
            self.db,
            self.other_student_id,
        )
        self.assertEqual(other_sessions, [])

    def test_delete_session_removes_only_owned_session(self):
        plan_id = self._create_plan()
        session_id = self._create_session(plan_id)

        deleted_by_other_student = self.repository.delete_session(
            self.db,
            session_id,
            self.other_student_id,
        )
        self.assertFalse(deleted_by_other_student)

        still_exists = self.repository.get_owned_session(
            self.db,
            session_id,
            self.student_id,
        )
        self.assertIsNotNone(still_exists)

        deleted_by_owner = self.repository.delete_session(
            self.db,
            session_id,
            self.student_id,
        )
        self.assertTrue(deleted_by_owner)

        removed = self.repository.get_owned_session(
            self.db,
            session_id,
            self.student_id,
        )
        self.assertIsNone(removed)

    def test_archive_plan_changes_its_status(self):
        plan_id = self._create_plan()

        archived_by_other_student = self.repository.archive_plan(
            self.db,
            plan_id,
            self.other_student_id,
        )
        self.assertFalse(archived_by_other_student)

        archived_by_owner = self.repository.archive_plan(
            self.db,
            plan_id,
            self.student_id,
        )
        self.assertTrue(archived_by_owner)

        plan = self.repository.get_owned_plan(
            self.db,
            plan_id,
            self.student_id,
        )
        self.assertEqual(plan["status"], "ARCHIVED")

    def test_busy_sessions_returns_active_planning_sessions(self):
        plan_id = self._create_plan()
        session_id = self._create_session(plan_id)

        busy = self.repository.list_busy_sessions(
            self.db,
            self.student_id,
        )

        self.assertEqual(len(busy), 1)
        self.assertEqual(busy[0]["session_id"], session_id)
        self.assertEqual(busy[0]["status"], "PLANNED")

        self.repository.update_session_status(
            self.db,
            session_id=session_id,
            student_id=self.student_id,
            status="COMPLETED",
            actual_start="2026-01-05T09:00",
            actual_end="2026-01-05T10:00",
            notes="Completed.",
        )

        busy_after_completion = self.repository.list_busy_sessions(
            self.db,
            self.student_id,
        )
        self.assertEqual(busy_after_completion, [])


if __name__ == "__main__":
    unittest.main()
