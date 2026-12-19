import os
import re
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from datetime import date, timedelta

from app import create_app


class StudyPlannerRouteIntegrationTests(unittest.TestCase):

    def setUp(self):
        source_db = Path(os.environ["DATABASE_PATH"])
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "routes_test.db"
        shutil.copy2(source_db, self.db_path)

        self.app = create_app()
        self.app.config.update(
            TESTING=True,
            WTF_CSRF_ENABLED=False,
            DATABASE_PATH=str(self.db_path),
        )

        with sqlite3.connect(self.db_path) as db:
            student = db.execute("""
                SELECT u.user_id
                FROM USER u
                JOIN STUDENT_PROFILE sp ON sp.user_id = u.user_id
                WHERE u.role = 'STUDENT' AND u.is_active = 1
                LIMIT 1
            """).fetchone()

            staff = db.execute("""
                SELECT user_id
                FROM USER
                WHERE role IN ('TA', 'INSTRUCTOR', 'ADMIN')
                  AND is_active = 1
                LIMIT 1
            """).fetchone()

            other_student = db.execute("""
                SELECT user_id
                FROM USER
                WHERE role = 'STUDENT'
                  AND is_active = 1
                  AND user_id != ?
                LIMIT 1
            """, (student[0],)).fetchone()

        if student is None:
            self.temp_dir.cleanup()
            self.fail("The synthetic fixture has no active student.")

        self.student_id = student[0]
        self.staff_id = staff[0] if staff else None
        self.other_student_id = other_student[0] if other_student else None
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def login_as(self, user_id):
        with self.client.session_transaction() as session:
            session["user_id"] = user_id
            session["server_run_id"] = self.app.config["SERVER_RUN_ID"]

    def test_unauthenticated_student_planner_redirects_to_login(self):
        response = self.client.get("/study-planner/")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

    def test_student_can_open_study_planner(self):
        self.login_as(self.student_id)

        response = self.client.get("/study-planner/")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            b"Study Planner",
            response.data,
        )
        self.assertIn(
            b"Generate a Study Plan",
            response.data,
        )

    def test_non_student_cannot_open_study_planner(self):
        if self.staff_id is None:
            self.skipTest("No active non-student account exists in the fixture.")

        self.login_as(self.staff_id)

        response = self.client.get("/study-planner/")

        self.assertEqual(response.status_code, 403)

    def test_student_cannot_view_another_students_plan(self):
        if self.other_student_id is None:
            self.skipTest("No second active student exists in the fixture.")

        with sqlite3.connect(self.db_path) as db:
            cursor = db.execute("""
                INSERT INTO STUDY_PLAN (
                    student_id,
                    semester_id,
                    title,
                    start_date,
                    end_date,
                    status,
                    created_at
                )
                VALUES (?, NULL, ?, ?, ?, 'ACTIVE', ?)
            """, (
                self.other_student_id,
                "Private Study Plan",
                "2026-12-19",
                "2026-12-31",
                "2026-12-19T10:00",
            ))
            plan_id = cursor.lastrowid
            db.commit()

        self.login_as(self.student_id)

        response = self.client.get(
            f"/study-planner/plans/{plan_id}"
        )

        self.assertEqual(response.status_code, 404)

    def test_student_cannot_open_another_students_session_recovery(self):
        if self.other_student_id is None:
            self.skipTest("No second active student exists in the fixture.")

        with sqlite3.connect(self.db_path) as db:
            cursor = db.execute("""
                INSERT INTO STUDY_PLAN (
                    student_id,
                    semester_id,
                    title,
                    start_date,
                    end_date,
                    status,
                    created_at
                )
                VALUES (?, NULL, ?, ?, ?, 'ACTIVE', ?)
            """, (
                self.other_student_id,
                "Private Recovery Plan",
                "2026-12-19",
                "2026-12-31",
                "2026-12-19T10:00",
            ))
            plan_id = cursor.lastrowid

            cursor = db.execute("""
                INSERT INTO STUDY_SESSION (
                    plan_id,
                    course_id,
                    task_id,
                    title,
                    scheduled_start,
                    scheduled_end,
                    status,
                    notes,
                    created_at
                )
                VALUES (?, NULL, NULL, ?, ?, ?, 'MISSED', ?, ?)
            """, (
                plan_id,
                "Private Missed Session",
                "2026-12-19T08:00",
                "2026-12-19T09:00",
                "Private session.",
                "2026-12-19T10:00",
            ))
            session_id = cursor.lastrowid
            db.commit()

        self.login_as(self.student_id)

        response = self.client.get(
            f"/study-planner/sessions/{session_id}/recovery"
        )

        self.assertEqual(response.status_code, 404)

    def test_student_can_recover_a_missed_study_session(self):
        self.login_as(self.student_id)

        today = date.today()
        yesterday = today - timedelta(days=1)
        plan_end = today + timedelta(days=7)

        with sqlite3.connect(self.db_path) as db:
            cursor = db.execute("""
                INSERT INTO STUDY_PLAN (
                    student_id, semester_id, title,
                    start_date, end_date, status, created_at
                )
                VALUES (?, NULL, ?, ?, ?, 'ACTIVE', ?)
            """, (
                self.student_id,
                "Recovery Route Integration Plan",
                yesterday.isoformat(),
                plan_end.isoformat(),
                "2026-12-19T08:00",
            ))
            plan_id = cursor.lastrowid

            cursor = db.execute("""
                INSERT INTO STUDY_SESSION (
                    plan_id, course_id, task_id, title,
                    scheduled_start, scheduled_end, status,
                    notes, created_at
                )
                VALUES (?, NULL, NULL, ?, ?, ?, 'MISSED', ?, ?)
            """, (
                plan_id,
                "Missed Recovery Test Session",
                f"{yesterday.isoformat()}T08:00",
                f"{yesterday.isoformat()}T09:00",
                "Created by route integration test.",
                "2026-12-19T08:00",
            ))
            missed_session_id = cursor.lastrowid
            db.commit()

        response = self.client.get(
            f"/study-planner/sessions/{missed_session_id}/recovery"
        )
        self.assertEqual(response.status_code, 200)

        matches = re.findall(
            rb'name="selected_start"\s+value="([^"]+)"',
            response.data,
        )
        self.assertTrue(matches, "Recovery page returned no selectable suggestions.")

        selected_start = matches[0].decode("utf-8")

        response = self.client.post(
            f"/study-planner/sessions/{missed_session_id}/recovery",
            data={"selected_start": selected_start},
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(
            f"/study-planner/plans/{plan_id}",
            response.headers["Location"],
        )

        with sqlite3.connect(self.db_path) as db:
            rows = db.execute("""
                SELECT status, scheduled_start
                FROM STUDY_SESSION
                WHERE plan_id = ?
                ORDER BY session_id
            """, (plan_id,)).fetchall()

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][0], "MISSED")
        self.assertEqual(rows[1][0], "PLANNED")
        self.assertEqual(rows[1][1], selected_start)

    def test_student_can_generate_and_view_a_study_plan(self):
        self.login_as(self.student_id)

        with sqlite3.connect(self.db_path) as db:
            cursor = db.execute("""
                INSERT INTO PERSONAL_TASK (
                    student_id,
                    course_id,
                    title,
                    description,
                    due_at,
                    priority,
                    status,
                    estimated_minutes,
                    created_at,
                    completed_at
                )
                VALUES (?, NULL, ?, ?, ?, 'HIGH', 'TODO', 60, ?, NULL)
            """, (
                self.student_id,
                "Route Integration Study Task",
                "Synthetic task created by the route integration test.",
                "2099-12-31",
                "2026-12-19T18:00:00",
            ))
            task_id = cursor.lastrowid
            db.commit()

        response = self.client.post(
            "/study-planner/generate",
            data={
                "title": "Route Integration Study Plan",
                "start_date": "2026-12-20",
                "end_date": "2026-12-25",
            },
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Review Your Study Plan", response.data)

        with sqlite3.connect(self.db_path) as db:
            unsaved_plan = db.execute("""
                SELECT COUNT(*)
                FROM STUDY_PLAN
                WHERE student_id = ?
                  AND title = 'Route Integration Study Plan'
            """, (self.student_id,)).fetchone()[0]

        self.assertEqual(unsaved_plan, 0)

        token_marker = b'name="preview_token" value="'
        self.assertIn(token_marker, response.data)
        preview_token = (
            response.data.split(token_marker, 1)[1]
            .split(b'"', 1)[0]
            .decode("utf-8")
        )

        accept_response = self.client.post(
            "/study-planner/accept",
            data={"preview_token": preview_token},
            follow_redirects=False,
        )

        self.assertEqual(accept_response.status_code, 302)
        self.assertIn(
            "/study-planner/plans/",
            accept_response.headers["Location"],
        )

        with sqlite3.connect(self.db_path) as db:
            plan = db.execute("""
                SELECT plan_id, title, status
                FROM STUDY_PLAN
                WHERE student_id = ?
                  AND title = 'Route Integration Study Plan'
                ORDER BY plan_id DESC
                LIMIT 1
            """, (self.student_id,)).fetchone()

            self.assertIsNotNone(plan)

            sessions = db.execute("""
                SELECT COUNT(*)
                FROM STUDY_SESSION
                WHERE plan_id = ?
                  AND task_id = ?
            """, (plan[0], task_id)).fetchone()[0]

        self.assertGreaterEqual(sessions, 1)

        detail_response = self.client.get(
            f"/study-planner/plans/{plan[0]}"
        )

        self.assertEqual(detail_response.status_code, 200)
