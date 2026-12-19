import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import create_app
from app.config import Config


class GPARouteIntegrationTests(unittest.TestCase):

    def setUp(self):
        self.original_database = Path(Config.DATABASE_PATH)

        self.temp_dir = tempfile.TemporaryDirectory(
            prefix="uniplan_gpa_routes_"
        )
        self.database_path = (
            Path(self.temp_dir.name) / "uniplan_test.db"
        )

        # Create an isolated SQLite snapshot.
        source = sqlite3.connect(
            f"{self.original_database.resolve().as_uri()}?mode=ro",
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
            admin = db.execute("""
                SELECT user_id
                FROM USER
                WHERE UPPER(TRIM(role)) = 'ADMIN'
                  AND is_active = 1
                ORDER BY user_id
                LIMIT 1
            """).fetchone()

            students = db.execute("""
                SELECT sp.user_id
                FROM STUDENT_PROFILE sp
                JOIN USER u ON u.user_id = sp.user_id
                WHERE UPPER(TRIM(u.role)) = 'STUDENT'
                  AND u.is_active = 1
                ORDER BY sp.user_id
                LIMIT 2
            """).fetchall()

            semester = db.execute("""
                SELECT semester_id
                FROM SEMESTER
                ORDER BY is_current DESC, start_date DESC, semester_id DESC
                LIMIT 1
            """).fetchone()

            courses = db.execute("""
                SELECT course_id, course_code, credits
                FROM COURSE
                WHERE is_active = 1
                  AND credits > 0
                ORDER BY course_code
                LIMIT 2
            """).fetchall()

            scales = db.execute("""
                SELECT grade_scale_id, letter_grade
                FROM GPA_SCALE
                ORDER BY grade_scale_id
            """).fetchall()

            self.assertIsNotNone(admin)
            self.assertGreaterEqual(len(students), 2)
            self.assertIsNotNone(semester)
            self.assertEqual(len(courses), 2)

            self.admin_id = admin["user_id"]
            self.student_ids = [
                row["user_id"] for row in students
            ]
            self.semester_id = semester["semester_id"]
            self.courses = courses

            self.scale_ids = {
                row["letter_grade"]: row["grade_scale_id"]
                for row in scales
            }

            for grade in ("A+", "A", "A-"):
                self.assertIn(grade, self.scale_ids)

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

    def _fetchone(self, query, parameters=()):
        db = self._connect()
        try:
            return db.execute(query, parameters).fetchone()
        finally:
            db.close()

    def _fetchall(self, query, parameters=()):
        db = self._connect()
        try:
            return db.execute(query, parameters).fetchall()
        finally:
            db.close()

    def _login(self, user_id):
        with self.client.session_transaction() as session:
            session.clear()
            session["user_id"] = user_id
            session["server_run_id"] = (
                self.app.config["SERVER_RUN_ID"]
            )

    def _post_student_grade(
        self,
        *,
        student_id,
        course_id,
        input_type="NUMERIC",
        numeric_score="96.25",
        grade_scale_id=None,
    ):
        self._login(student_id)

        data = {
            "course_id": str(course_id),
            "semester_id": str(self.semester_id),
            "input_type": input_type,
            "numeric_score": numeric_score,
        }

        if grade_scale_id is not None:
            data["grade_scale_id"] = str(grade_scale_id)

        return self.client.post(
            "/gpa/save",
            data=data,
            follow_redirects=True,
        )

    # --------------------------------------------------------
    # Page rendering
    # --------------------------------------------------------

    def test_student_and_admin_pages_render(self):

        self._login(self.student_ids[0])

        response = self.client.get("/gpa/")

        self.assertEqual(response.status_code, 200)

        page = response.get_data(as_text=True)

        self.assertIn("GPA Calculator", page)
        self.assertIn(
            self.courses[0]["course_code"],
            page,
        )

        self._login(self.admin_id)

        response = self.client.get("/admin/gpa-scale")

        self.assertEqual(response.status_code, 200)

        page = response.get_data(as_text=True)

        self.assertIn("GPA Scale Management", page)
        self.assertIn("A+", page)

    # --------------------------------------------------------
    # Role authorization
    # --------------------------------------------------------

    def test_student_and_admin_route_authorization(self):

        # Unauthenticated users cannot enter Student GPA.
        response = self.client.get("/gpa/")

        self.assertEqual(response.status_code, 302)

        self._login(self.admin_id)

        # Admin cannot enter the Student GPA Calculator.
        response = self.client.get("/gpa/")

        self.assertEqual(response.status_code, 403)

        self._login(self.student_ids[0])

        # Student cannot enter Admin GPA management.
        response = self.client.get("/admin/gpa-scale")

        self.assertEqual(response.status_code, 403)

        self._login(self.admin_id)

        # Valid Admin can enter the Admin GPA page.
        response = self.client.get("/admin/gpa-scale")

        self.assertEqual(response.status_code, 200)

    # --------------------------------------------------------
    # Student: Numeric and Letter grades
    # --------------------------------------------------------

    def test_student_numeric_save_update_and_letter_save(self):

        student_id = self.student_ids[0]
        first_course = self.courses[0]
        second_course = self.courses[1]

        # Save a numeric score.
        response = self._post_student_grade(
            student_id=student_id,
            course_id=first_course["course_id"],
            numeric_score="96.25",
        )

        self.assertEqual(response.status_code, 200)

        page = response.get_data(as_text=True)

        self.assertIn(
            f"GPA entry saved successfully for {first_course['course_code']}",
            page,
        )

        saved = self._fetchall("""
            SELECT *
            FROM GPA_ENTRY
            WHERE student_id = ?
              AND course_id = ?
              AND semester_id = ?
        """, (
            student_id,
            first_course["course_id"],
            self.semester_id,
        ))

        self.assertEqual(len(saved), 1)
        self.assertAlmostEqual(saved[0]["numeric_score"], 96.25)
        self.assertEqual(
            saved[0]["grade_scale_id"],
            self.scale_ids["A+"],
        )

        original_entry_id = saved[0]["gpa_entry_id"]

        # Saving the same course and semester updates its latest entry.
        response = self._post_student_grade(
            student_id=student_id,
            course_id=first_course["course_id"],
            numeric_score="92.50",
        )

        self.assertEqual(response.status_code, 200)

        self.assertIn(
            f"GPA entry updated successfully for {first_course['course_code']}",
            response.get_data(as_text=True),
        )

        updated = self._fetchall("""
            SELECT *
            FROM GPA_ENTRY
            WHERE student_id = ?
              AND course_id = ?
              AND semester_id = ?
        """, (
            student_id,
            first_course["course_id"],
            self.semester_id,
        ))

        self.assertEqual(len(updated), 1)
        self.assertEqual(
            updated[0]["gpa_entry_id"],
            original_entry_id,
        )
        self.assertAlmostEqual(updated[0]["numeric_score"], 92.50)
        self.assertEqual(
            updated[0]["grade_scale_id"],
            self.scale_ids["A"],
        )

        # Save a letter grade for a different course.
        response = self._post_student_grade(
            student_id=student_id,
            course_id=second_course["course_id"],
            input_type="LETTER",
            grade_scale_id=self.scale_ids["A-"],
        )

        self.assertEqual(response.status_code, 200)

        letter_entry = self._fetchone("""
            SELECT input_type, numeric_score, grade_scale_id
            FROM GPA_ENTRY
            WHERE student_id = ?
              AND course_id = ?
              AND semester_id = ?
        """, (
            student_id,
            second_course["course_id"],
            self.semester_id,
        ))

        self.assertIsNotNone(letter_entry)
        self.assertEqual(letter_entry["input_type"], "LETTER")
        self.assertIsNone(letter_entry["numeric_score"])
        self.assertEqual(
            letter_entry["grade_scale_id"],
            self.scale_ids["A-"],
        )

    # --------------------------------------------------------
    # Student: Invalid grade submissions
    # --------------------------------------------------------

    def test_student_invalid_grades_are_rejected(self):

        student_id = self.student_ids[0]
        course_id = self.courses[0]["course_id"]

        # No configured scale range matches 80.
        response = self._post_student_grade(
            student_id=student_id,
            course_id=course_id,
            numeric_score="80",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "No configured GPA scale range matches this score",
            response.get_data(as_text=True),
        )

        # Non-finite scores are rejected.
        response = self._post_student_grade(
            student_id=student_id,
            course_id=course_id,
            numeric_score="inf",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Numeric score must be between 0 and 100",
            response.get_data(as_text=True),
        )

        # An inactive/nonexistent course is rejected.
        self._login(student_id)

        response = self.client.post(
            "/gpa/save",
            data={
                "course_id": "999999",
                "semester_id": str(self.semester_id),
                "input_type": "NUMERIC",
                "numeric_score": "96",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "The selected course does not exist or is inactive.",
            response.get_data(as_text=True),
        )

        count = self._fetchone("""
            SELECT COUNT(*) AS total
            FROM GPA_ENTRY
            WHERE student_id = ?
        """, (student_id,))["total"]

        self.assertEqual(count, 0)

    # --------------------------------------------------------
    # Student: Removal and ownership protection
    # --------------------------------------------------------

    def test_student_remove_is_scoped_to_authenticated_owner(self):

        owner_id = self.student_ids[1]
        other_id = self.student_ids[0]
        course_id = self.courses[0]["course_id"]

        # Student 2 creates a GPA entry.
        response = self._post_student_grade(
            student_id=owner_id,
            course_id=course_id,
            numeric_score="95",
        )

        self.assertEqual(response.status_code, 200)

        # Student 1 attempts to remove Student 2's GPA entry.
        self._login(other_id)

        response = self.client.post(
            "/gpa/remove",
            data={
                "course_id": str(course_id),
                "semester_id": str(self.semester_id),
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "The GPA entry was not found.",
            response.get_data(as_text=True),
        )

        remaining = self._fetchone("""
            SELECT COUNT(*) AS total
            FROM GPA_ENTRY
            WHERE student_id = ?
              AND course_id = ?
              AND semester_id = ?
        """, (
            owner_id,
            course_id,
            self.semester_id,
        ))["total"]

        self.assertEqual(remaining, 1)

        # The actual owner can remove the entry.
        self._login(owner_id)

        response = self.client.post(
            "/gpa/remove",
            data={
                "course_id": str(course_id),
                "semester_id": str(self.semester_id),
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "GPA entry removed successfully.",
            response.get_data(as_text=True),
        )

        remaining = self._fetchone("""
            SELECT COUNT(*) AS total
            FROM GPA_ENTRY
            WHERE student_id = ?
              AND course_id = ?
              AND semester_id = ?
        """, (
            owner_id,
            course_id,
            self.semester_id,
        ))["total"]

        self.assertEqual(remaining, 0)

    # --------------------------------------------------------
    # Admin: Grade scale CRUD and overlap validation
    # --------------------------------------------------------

    def test_admin_grade_scale_create_update_overlap_and_delete(self):

        self._login(self.admin_id)

        create_data = {
            "letter_grade": "B+",
            "min_score": "80",
            "max_score": "84.99",
            "grade_points": "3.30",
        }

        response = self.client.post(
            "/admin/gpa-scale/create",
            data=create_data,
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Grade B+ created successfully.",
            response.get_data(as_text=True),
        )

        created = self._fetchone("""
            SELECT grade_scale_id, letter_grade, grade_points
            FROM GPA_SCALE
            WHERE letter_grade = 'B+'
        """)

        self.assertIsNotNone(created)

        grade_scale_id = created["grade_scale_id"]

        # Overlapping ranges must be rejected.
        response = self.client.post(
            "/admin/gpa-scale/create",
            data={
                "letter_grade": "B",
                "min_score": "84.50",
                "max_score": "85",
                "grade_points": "3.00",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "overlaps the existing",
            response.get_data(as_text=True),
        )

        self.assertIsNone(
            self._fetchone("""
                SELECT grade_scale_id
                FROM GPA_SCALE
                WHERE letter_grade = 'B'
            """)
        )

        # Update the existing grade while retaining its own range.
        response = self.client.post(
            f"/admin/gpa-scale/{grade_scale_id}/update",
            data={
                "letter_grade": "B+",
                "min_score": "80",
                "max_score": "84.99",
                "grade_points": "3.25",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Grade B+ updated successfully.",
            response.get_data(as_text=True),
        )

        updated = self._fetchone("""
            SELECT grade_points
            FROM GPA_SCALE
            WHERE grade_scale_id = ?
        """, (grade_scale_id,))

        self.assertAlmostEqual(updated["grade_points"], 3.25)

        # Delete the unused grade.
        response = self.client.post(
            f"/admin/gpa-scale/{grade_scale_id}/delete",
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Grade B+ deleted successfully.",
            response.get_data(as_text=True),
        )

        self.assertIsNone(
            self._fetchone("""
                SELECT grade_scale_id
                FROM GPA_SCALE
                WHERE grade_scale_id = ?
            """, (grade_scale_id,))
        )

    # --------------------------------------------------------
    # Admin: Protect used grade scales
    # --------------------------------------------------------

    def test_admin_cannot_delete_grade_scale_used_by_gpa_entry(self):

        student_id = self.student_ids[0]
        course_id = self.courses[0]["course_id"]
        grade_scale_id = self.scale_ids["A+"]

        db = self._connect()
        try:
            db.execute("""
                INSERT INTO GPA_ENTRY (
                    student_id,
                    course_id,
                    semester_id,
                    input_type,
                    numeric_score,
                    grade_scale_id,
                    created_at
                )
                VALUES (?, ?, ?, 'LETTER', NULL, ?, ?)
            """, (
                student_id,
                course_id,
                self.semester_id,
                grade_scale_id,
                "2026-12-10T12:00:00+00:00",
            ))
            db.commit()
        finally:
            db.close()

        self._login(self.admin_id)

        response = self.client.post(
            f"/admin/gpa-scale/{grade_scale_id}/delete",
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "is used by 1 GPA record(s) and cannot be deleted.",
            response.get_data(as_text=True),
        )

        scale = self._fetchone("""
            SELECT grade_scale_id
            FROM GPA_SCALE
            WHERE grade_scale_id = ?
        """, (grade_scale_id,))

        self.assertIsNotNone(scale)

    # --------------------------------------------------------
    # Admin: Demo scale loading
    # --------------------------------------------------------

    def test_admin_demo_scale_only_loads_when_table_is_empty(self):

        db = self._connect()
        try:
            db.execute("DELETE FROM GPA_SCALE")
            db.commit()
        finally:
            db.close()

        self._login(self.admin_id)

        response = self.client.post(
            "/admin/gpa-scale/load-demo",
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Demo 4.0 GPA scale loaded successfully.",
            response.get_data(as_text=True),
        )

        count = self._fetchone("""
            SELECT COUNT(*) AS total
            FROM GPA_SCALE
        """)["total"]

        self.assertEqual(count, 9)

        # A second load must preserve the existing nine records.
        response = self.client.post(
            "/admin/gpa-scale/load-demo",
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "The demo scale can only be loaded when the GPA scale table is empty.",
            response.get_data(as_text=True),
        )

        count = self._fetchone("""
            SELECT COUNT(*) AS total
            FROM GPA_SCALE
        """)["total"]

        self.assertEqual(count, 9)


if __name__ == "__main__":
    unittest.main()
