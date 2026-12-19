import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import create_app
from app.config import Config


class CoursesRouteIntegrationTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(
            prefix="uniplan_courses_baseline_"
        )

        self.database_path = (
            Path(self.temp_dir.name) / "courses_test.db"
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

        self.client = self.app.test_client()

        db = self._connect()
        try:
            semester = db.execute("""
                SELECT semester_id
                FROM SEMESTER
                WHERE is_current = 1
                LIMIT 1
            """).fetchone()

            students = db.execute("""
                SELECT u.user_id
                FROM USER u
                JOIN STUDENT_PROFILE sp
                    ON sp.user_id = u.user_id
                WHERE UPPER(TRIM(u.role)) = 'STUDENT'
                  AND u.is_active = 1
                  AND NOT EXISTS (
                      SELECT 1
                      FROM STUDENT_COURSE_PLAN p
                      WHERE p.student_id = u.user_id
                        AND p.semester_id = ?
                  )
                ORDER BY u.user_id
                LIMIT 2
            """, (
                semester["semester_id"] if semester else -1,
            )).fetchall()

            admin = db.execute("""
                SELECT user_id
                FROM USER
                WHERE UPPER(TRIM(role)) = 'ADMIN'
                  AND is_active = 1
                LIMIT 1
            """).fetchone()

            self.assertIsNotNone(semester)
            self.assertGreaterEqual(len(students), 2)
            self.assertIsNotNone(admin)

            self.semester_id = semester["semester_id"]
            self.student_id = students[0]["user_id"]
            self.other_student_id = students[1]["user_id"]
            self.admin_id = admin["user_id"]

            self.courses = {}

            for code in ("AI-101", "AI-102", "AI-201"):
                course = db.execute("""
                    SELECT course_id, course_code, title, department
                    FROM COURSE
                    WHERE course_code = ?
                      AND is_active = 1
                    LIMIT 1
                """, (code,)).fetchone()

                self.assertIsNotNone(course)
                self.courses[code] = dict(course)

            self.sections = {}

            for code in ("AI-101", "AI-102", "AI-201"):
                rows = db.execute("""
                    SELECT
                        section_id,
                        section_code,
                        capacity,
                        enrolled_count
                    FROM SECTION
                    WHERE course_id = ?
                      AND semester_id = ?
                      AND is_active = 1
                    ORDER BY section_code
                """, (
                    self.courses[code]["course_id"],
                    self.semester_id,
                )).fetchall()

                self.assertTrue(rows, f"No sections found for {code}")

                self.sections[code] = {
                    row["section_code"]: dict(row)
                    for row in rows
                }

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

    def _login(self, user_id):
        with self.client.session_transaction() as session:
            session.clear()
            session["user_id"] = user_id
            session["server_run_id"] = (
                self.app.config["SERVER_RUN_ID"]
            )

    def _add(self, course_code, section_code="LEC-01"):
        section = self.sections[course_code][section_code]
        course_id = self.courses[course_code]["course_id"]

        return self.client.post(
            f"/courses/{course_id}/sections/{section['section_id']}/add",
            follow_redirects=True,
        )

    def _remove(self, course_code, section_code="LEC-01"):
        section = self.sections[course_code][section_code]
        course_id = self.courses[course_code]["course_id"]

        return self.client.post(
            f"/courses/{course_id}/sections/{section['section_id']}/remove",
            follow_redirects=True,
        )

    def _plan(self, student_id):
        db = self._connect()
        try:
            return db.execute("""
                SELECT plan_id
                FROM STUDENT_COURSE_PLAN
                WHERE student_id = ?
                  AND semester_id = ?
                ORDER BY created_at DESC, plan_id DESC
                LIMIT 1
            """, (
                student_id,
                self.semester_id,
            )).fetchone()
        finally:
            db.close()

    def _selected_sections(self, student_id):
        db = self._connect()
        try:
            return db.execute("""
                SELECT
                    sps.section_id,
                    s.course_id,
                    c.course_code,
                    s.section_code
                FROM STUDENT_COURSE_PLAN p
                JOIN STUDENT_PLAN_SECTION sps
                    ON sps.plan_id = p.plan_id
                JOIN SECTION s
                    ON s.section_id = sps.section_id
                JOIN COURSE c
                    ON c.course_id = s.course_id
                WHERE p.student_id = ?
                  AND p.semester_id = ?
                ORDER BY c.course_code
            """, (
                student_id,
                self.semester_id,
            )).fetchall()
        finally:
            db.close()

    # --------------------------------------------------------
    # Access, catalog and details
    # --------------------------------------------------------

    def test_student_authorization_catalog_and_search(self):

        response = self.client.get("/courses")

        self.assertEqual(response.status_code, 302)

        self._login(self.admin_id)

        response = self.client.get("/courses")

        self.assertEqual(response.status_code, 403)

        self._login(self.student_id)

        response = self.client.get("/courses?q=AI-101")

        self.assertEqual(response.status_code, 200)

        page = response.get_data(as_text=True)

        self.assertIn("AI-101", page)
        self.assertIn(
            self.courses["AI-101"]["title"],
            page,
        )

        response = self.client.get("/courses")

        self.assertEqual(response.status_code, 200)
        self.assertIn("AI-102", response.get_data(as_text=True))

    def test_course_details_show_prerequisites_and_sections(self):

        self._login(self.student_id)

        course = self.courses["AI-201"]

        response = self.client.get(
            f"/courses/{course['course_id']}"
        )

        self.assertEqual(response.status_code, 200)

        page = response.get_data(as_text=True)

        self.assertIn("AI-201", page)
        self.assertIn("AI-101", page)
        self.assertIn("LEC-01", page)

        # Inactive or nonexistent courses should return 404.
        response = self.client.get("/courses/999999")

        self.assertEqual(response.status_code, 404)

    # --------------------------------------------------------
    # Add sections
    # --------------------------------------------------------

    def test_add_section_creates_plan_and_prevents_duplicate_course(self):

        self._login(self.student_id)

        response = self._add("AI-101", "LEC-01")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Section added to My Plan.",
            response.get_data(as_text=True),
        )

        plan = self._plan(self.student_id)

        self.assertIsNotNone(plan)

        selected = self._selected_sections(self.student_id)

        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["course_code"], "AI-101")

        # A second section of the same course is not allowed.
        response = self._add("AI-101", "LEC-02")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "You already have a section for this course in My Plan.",
            response.get_data(as_text=True),
        )

        selected = self._selected_sections(self.student_id)

        self.assertEqual(len(selected), 1)

    def test_prerequisite_is_required_before_adding_course(self):

        self._login(self.student_id)

        response = self._add("AI-201", "LEC-01")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "You cannot add this section because you have not passed",
            response.get_data(as_text=True),
        )

        # A failed prerequisite check must not create an empty plan.
        self.assertIsNone(self._plan(self.student_id))

        # Record a PASSED attempt for the prerequisite AI-101.
        db = self._connect()
        try:
            db.execute("""
                INSERT INTO STUDENT_COMPLETED_COURSE (
                    student_id,
                    course_id,
                    semester_id,
                    completion_status,
                    completed_at
                )
                VALUES (?, ?, ?, 'PASSED', ?)
            """, (
                self.student_id,
                self.courses["AI-101"]["course_id"],
                self.semester_id,
                "2026-12-10T12:00:00",
            ))
            db.commit()
        finally:
            db.close()

        response = self._add("AI-201", "LEC-01")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Section added to My Plan.",
            response.get_data(as_text=True),
        )

        selected = self._selected_sections(self.student_id)

        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["course_code"], "AI-201")

    def test_full_section_is_rejected(self):

        section = self.sections["AI-101"]["LEC-01"]

        db = self._connect()
        try:
            db.execute("""
                UPDATE SECTION
                SET capacity = 1,
                    enrolled_count = 1
                WHERE section_id = ?
            """, (section["section_id"],))
            db.commit()
        finally:
            db.close()

        self._login(self.student_id)

        response = self._add("AI-101", "LEC-01")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "This section is full",
            response.get_data(as_text=True),
        )

        self.assertIsNone(self._plan(self.student_id))

    def test_schedule_conflict_is_rejected(self):

        first_section = self.sections["AI-101"]["LEC-01"]
        second_section = self.sections["AI-102"]["LEC-01"]

        # Create a deterministic overlap in this test's database copy.
        # AI-101 LEC-01 is scheduled Sunday 08:00–09:30.
        db = self._connect()
        try:
            db.execute("""
                UPDATE SECTION_MEETING
                SET day_of_week = 'SUNDAY',
                    start_time = '08:30',
                    end_time = '09:00'
                WHERE section_id = ?
            """, (second_section["section_id"],))
            db.commit()
        finally:
            db.close()

        self._login(self.student_id)

        response = self._add("AI-101", "LEC-01")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Section added to My Plan.",
            response.get_data(as_text=True),
        )

        response = self._add("AI-102", "LEC-01")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "This section conflicts with another section already",
            response.get_data(as_text=True),
        )

        selected = self._selected_sections(self.student_id)

        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["course_code"], "AI-101")

    # --------------------------------------------------------
    # Ownership and removal
    # --------------------------------------------------------

    def test_remove_section_is_scoped_to_student_plan(self):

        self._login(self.student_id)

        response = self._add("AI-101", "LEC-01")

        self.assertIn(
            "Section added to My Plan.",
            response.get_data(as_text=True),
        )

        # Another student cannot remove the owner's selection.
        self._login(self.other_student_id)

        response = self._remove("AI-101", "LEC-01")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "This section is not currently in your plan.",
            response.get_data(as_text=True),
        )

        self.assertEqual(
            len(self._selected_sections(self.student_id)),
            1,
        )

        # The owner can remove the selected section.
        self._login(self.student_id)

        response = self._remove("AI-101", "LEC-01")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Section removed from My Plan.",
            response.get_data(as_text=True),
        )

        self.assertEqual(
            len(self._selected_sections(self.student_id)),
            0,
        )

    def test_section_from_another_course_is_rejected(self):

        self._login(self.student_id)

        section = self.sections["AI-102"]["LEC-01"]
        course_id = self.courses["AI-101"]["course_id"]

        response = self.client.post(
            f"/courses/{course_id}/sections/{section['section_id']}/add",
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "This section is not available for this course",
            response.get_data(as_text=True),
        )

        self.assertIsNone(self._plan(self.student_id))


if __name__ == "__main__":
    unittest.main()
