import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path

from app import create_app
from app.config import Config


class AssignmentRouteIntegrationTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(
            prefix="uniplan_assignments_routes_"
        )

        self.database_path = (
            Path(self.temp_dir.name) / "assignments_test.db"
        )

        source = sqlite3.connect(
            f"{Path(Config.DATABASE_PATH).resolve().as_uri()}?mode=ro",
            uri=True,
        )
        destination = sqlite3.connect(str(self.database_path))

        try:
            source.backup(destination)
        finally:
            source.close()
            destination.close()

        self.app = create_app()
        self.app.config.update(
            TESTING=True,
            WTF_CSRF_ENABLED=False,
            DATABASE_PATH=str(self.database_path),
        )

        self.instance_path = (
            Path(self.temp_dir.name) / "instance"
        )
        self.instance_path.mkdir(parents=True, exist_ok=True)
        self.app.instance_path = str(self.instance_path)

        self.client = self.app.test_client()

        db = self._connect()

        try:
            target = db.execute("""
                SELECT
                    p.student_id,
                    p.semester_id,
                    s.course_id,
                    s.section_id,
                    staff.user_id AS staff_user_id,
                    staff.role AS staff_role

                FROM STUDENT_COURSE_PLAN p

                JOIN STUDENT_PROFILE sp
                    ON sp.user_id = p.student_id

                JOIN USER student
                    ON student.user_id = p.student_id

                JOIN STUDENT_PLAN_SECTION ps
                    ON ps.plan_id = p.plan_id

                JOIN SECTION s
                    ON s.section_id = ps.section_id

                JOIN SECTION_STAFF_ASSIGNMENT ssa
                    ON ssa.section_id = s.section_id

                JOIN USER staff
                    ON staff.user_id = ssa.user_id

                WHERE student.is_active = 1
                  AND staff.is_active = 1
                  AND UPPER(TRIM(staff.role))
                      IN ('TA', 'INSTRUCTOR')

                ORDER BY
                    CASE
                        WHEN p.semester_id = (
                            SELECT semester_id
                            FROM SEMESTER
                            WHERE is_current = 1
                            LIMIT 1
                        )
                        THEN 0
                        ELSE 1
                    END,
                    p.plan_id DESC,
                    s.section_id

                LIMIT 1
            """).fetchone()

            admin = db.execute("""
                SELECT user_id
                FROM USER
                WHERE UPPER(TRIM(role)) = 'ADMIN'
                  AND is_active = 1
                LIMIT 1
            """).fetchone()

            self.assertIsNotNone(
                target,
                "No student plan section with an active assigned TA/Instructor was found.",
            )
            self.assertIsNotNone(admin, "No active Admin account was found.")

            self.student_id = target["student_id"]
            self.semester_id = target["semester_id"]
            self.course_id = target["course_id"]
            self.section_id = target["section_id"]
            self.staff_id = target["staff_user_id"]
            self.staff_role = target["staff_role"]
            self.admin_id = admin["user_id"]

            self.assignment_id = self._insert_assignment(
                db,
                self.course_id,
                self.semester_id,
                self.staff_id,
                "Assignment Route Integration Test",
            )

            other_course = db.execute("""
                SELECT course_id
                FROM COURSE
                WHERE is_active = 1
                  AND course_id != ?
                ORDER BY course_id
                LIMIT 1
            """, (self.course_id,)).fetchone()

            self.assertIsNotNone(
                other_course,
                "No second active course was available for ownership testing.",
            )

            self.other_course_assignment_id = self._insert_assignment(
                db,
                other_course["course_id"],
                self.semester_id,
                self.staff_id,
                "Assignment Outside Student Plan",
            )

        finally:
            db.close()

    def tearDown(self):
        self.temp_dir.cleanup()

    # --------------------------------------------------------
    # Helpers
    # --------------------------------------------------------

    def _connect(self):
        db = sqlite3.connect(str(self.database_path))
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def _insert_assignment(
        self,
        db,
        course_id,
        semester_id,
        creator_id,
        title,
    ):
        cursor = db.execute("""
            INSERT INTO ASSIGNMENT (
                course_id,
                semester_id,
                created_by_user_id,
                title,
                description,
                due_at,
                allowed_extensions,
                max_file_size_mb,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            course_id,
            semester_id,
            creator_id,
            title,
            "Integration test instructions",
            "2099-12-31T23:59",
            "pdf,docx",
            5,
            datetime.now().isoformat(timespec="seconds"),
        ))

        db.commit()
        return cursor.lastrowid

    def _login(self, user_id):
        with self.client.session_transaction() as session:
            session.clear()
            session["user_id"] = user_id
            session["server_run_id"] = (
                self.app.config["SERVER_RUN_ID"]
            )

    def _submission_row(self):
        db = self._connect()
        try:
            return db.execute("""
                SELECT *
                FROM ASSIGNMENT_SUBMISSION
                WHERE assignment_id = ?
                  AND student_id = ?
                ORDER BY version_number DESC
                LIMIT 1
            """, (
                self.assignment_id,
                self.student_id,
            )).fetchone()
        finally:
            db.close()

    # --------------------------------------------------------
    # Authorization
    # --------------------------------------------------------

    def test_unauthenticated_student_route_redirects_to_login(self):
        response = self.client.get("/assignments")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.location)

    def test_student_can_open_student_workspace(self):
        self._login(self.student_id)

        response = self.client.get("/assignments")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Assignment Route Integration Test",
            response.get_data(as_text=True),
        )

    def test_admin_cannot_open_student_assignment_workspace(self):
        self._login(self.admin_id)

        response = self.client.get("/assignments")

        self.assertEqual(response.status_code, 403)

    def test_student_cannot_open_staff_dashboard(self):
        self._login(self.student_id)

        response = self.client.get("/staff/dashboard")

        self.assertEqual(response.status_code, 403)

    def test_admin_cannot_open_staff_dashboard(self):
        self._login(self.admin_id)

        response = self.client.get("/staff/dashboard")

        self.assertEqual(response.status_code, 403)

    # --------------------------------------------------------
    # Student workspace and ownership
    # --------------------------------------------------------

    def test_student_can_open_assignment_details(self):
        self._login(self.student_id)

        response = self.client.get(
            f"/assignments/{self.assignment_id}"
        )

        self.assertEqual(response.status_code, 200)

        page = response.get_data(as_text=True)

        self.assertIn(
            "Assignment Route Integration Test",
            page,
        )
        self.assertIn("Submission History", page)

    def test_student_cannot_open_assignment_outside_plan(self):
        self._login(self.student_id)

        response = self.client.get(
            f"/assignments/{self.other_course_assignment_id}"
        )

        self.assertEqual(response.status_code, 404)

    # --------------------------------------------------------
    # Student submission upload
    # --------------------------------------------------------

    def test_student_can_upload_submission_and_receive_receipt(self):
        self._login(self.student_id)

        response = self.client.post(
            f"/assignments/{self.assignment_id}/submit",
            data={
                "submission_file": (
                    BytesIO(b"Assignment integration test content"),
                    "student-work.pdf",
                ),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)

        page = response.get_data(as_text=True)

        self.assertIn(
            "Submission received successfully. Version 1",
            page,
        )
        self.assertIn("Receipt: UP-", page)

        submission = self._submission_row()

        self.assertIsNotNone(submission)
        self.assertEqual(submission["version_number"], 1)
        self.assertEqual(
            submission["original_file_name"],
            "student-work.pdf",
        )

        stored_file = (
            self.instance_path
            / "assignment_submissions"
            / Path(submission["stored_file_path"]).name
        )

        self.assertTrue(stored_file.is_file())
        self.assertEqual(
            stored_file.read_bytes(),
            b"Assignment integration test content",
        )

    def test_student_cannot_submit_to_assignment_outside_plan(self):
        self._login(self.student_id)

        response = self.client.post(
            f"/assignments/{self.other_course_assignment_id}/submit",
            data={
                "submission_file": (
                    BytesIO(b"should not be stored"),
                    "work.pdf",
                ),
            },
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 404)

    def test_student_cannot_create_staff_assignment(self):
        self._login(self.student_id)

        response = self.client.post(
            "/staff/assignments/create",
            data={},
        )

        self.assertEqual(response.status_code, 403)

    # --------------------------------------------------------
    # Staff workspace and assignment creation
    # --------------------------------------------------------

    def test_staff_can_open_dashboard_and_review_assignment(self):
        self._login(self.staff_id)

        dashboard = self.client.get("/staff/dashboard")

        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(
            "Assignment Route Integration Test",
            dashboard.get_data(as_text=True),
        )

        detail = self.client.get(
            f"/staff/assignments/{self.assignment_id}"
        )

        self.assertEqual(detail.status_code, 200)
        self.assertIn(
            "Assignment Route Integration Test",
            detail.get_data(as_text=True),
        )

    def test_staff_can_create_assignment_for_assigned_course(self):
        self._login(self.staff_id)

        future_deadline = (
            datetime.now() + timedelta(days=30)
        ).replace(second=0, microsecond=0)

        response = self.client.post(
            "/staff/assignments/create",
            data={
                "course_id": str(self.course_id),
                "semester_id": str(self.semester_id),
                "title": "Created Through Staff Controller",
                "description": "Controller integration test",
                "due_at": future_deadline.isoformat(timespec="minutes"),
                "allowed_extensions": ".pdf,docx",
                "max_file_size_mb": "5",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Assignment created successfully.",
            response.get_data(as_text=True),
        )

        db = self._connect()
        try:
            created = db.execute("""
                SELECT *
                FROM ASSIGNMENT
                WHERE title = 'Created Through Staff Controller'
            """).fetchone()
        finally:
            db.close()

        self.assertIsNotNone(created)
        self.assertEqual(created["created_by_user_id"], self.staff_id)
        self.assertEqual(created["course_id"], self.course_id)

    def test_staff_cannot_create_assignment_for_unassigned_course(self):
        db = self._connect()
        try:
            other_course = db.execute("""
                SELECT course_id
                FROM COURSE
                WHERE is_active = 1
                  AND course_id != ?
                ORDER BY course_id
                LIMIT 1
            """, (self.course_id,)).fetchone()
        finally:
            db.close()

        self.assertIsNotNone(other_course)

        self._login(self.staff_id)

        response = self.client.post(
            "/staff/assignments/create",
            data={
                "course_id": str(other_course["course_id"]),
                "semester_id": str(self.semester_id),
                "title": "Unauthorized Assignment",
                "description": "",
                "due_at": "2099-12-31T23:59",
                "allowed_extensions": "pdf",
                "max_file_size_mb": "5",
            },
        )

        self.assertEqual(response.status_code, 403)

    def test_unassigned_staff_cannot_review_assignment(self):
        db = self._connect()

        try:
            other_staff = db.execute("""
                SELECT u.user_id
                FROM USER u
                WHERE u.is_active = 1
                  AND UPPER(TRIM(u.role)) IN ('TA', 'INSTRUCTOR')
                  AND u.user_id != ?

                  AND NOT EXISTS (
                      SELECT 1
                      FROM SECTION_STAFF_ASSIGNMENT ssa
                      JOIN SECTION s
                          ON s.section_id = ssa.section_id
                      WHERE ssa.user_id = u.user_id
                        AND s.course_id = ?
                        AND s.semester_id = ?
                  )

                ORDER BY u.user_id
                LIMIT 1
            """, (
                self.staff_id,
                self.course_id,
                self.semester_id,
            )).fetchone()
        finally:
            db.close()

        if other_staff is None:
            self.skipTest(
                "No unassigned active staff account was available."
            )

        self._login(other_staff["user_id"])

        response = self.client.get(
            f"/staff/assignments/{self.assignment_id}"
        )

        self.assertEqual(response.status_code, 404)

    # --------------------------------------------------------
    # Staff download authorization and file delivery
    # --------------------------------------------------------

    def test_staff_can_download_student_submission(self):
        self._login(self.student_id)

        upload = self.client.post(
            f"/assignments/{self.assignment_id}/submit",
            data={
                "submission_file": (
                    BytesIO(b"download test content"),
                    "download-test.pdf",
                ),
            },
            content_type="multipart/form-data",
        )

        self.assertEqual(upload.status_code, 302)

        submission = self._submission_row()
        self.assertIsNotNone(submission)

        self._login(self.staff_id)

        response = self.client.get(
            f"/staff/submissions/{submission['submission_id']}/download"
        )

        self.assertEqual(response.status_code, 200)

        downloaded_data = response.data
        content_disposition = response.headers.get(
            "Content-Disposition",
            "",
        ).lower()
        response.close()

        self.assertEqual(
            downloaded_data,
            b"download test content",
        )
        self.assertIn("attachment", content_disposition)

    def test_student_cannot_download_submission_from_staff_route(self):
        self._login(self.student_id)

        response = self.client.get(
            "/staff/submissions/700/download"
        )

        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
