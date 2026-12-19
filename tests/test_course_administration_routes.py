import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import create_app
from app.config import Config


class CourseAdministrationRouteIntegrationTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(
            prefix="uniplan_course_admin_"
        )

        self.database_path = (
            Path(self.temp_dir.name) / "course_admin_test.db"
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
            admin = db.execute("""
                SELECT user_id
                FROM USER
                WHERE role = 'ADMIN'
                  AND is_active = 1
                ORDER BY user_id
                LIMIT 1
            """).fetchone()

            student = db.execute("""
                SELECT user_id
                FROM USER
                WHERE role = 'STUDENT'
                  AND is_active = 1
                ORDER BY user_id
                LIMIT 1
            """).fetchone()

            department = db.execute("""
                SELECT department_id
                FROM DEPARTMENT
                WHERE is_active = 1
                ORDER BY department_id
                LIMIT 1
            """).fetchone()

            semester = db.execute("""
                SELECT semester_id
                FROM SEMESTER
                WHERE is_current = 1
                ORDER BY semester_id
                LIMIT 1
            """).fetchone()

            self.assertIsNotNone(admin)
            self.assertIsNotNone(student)
            self.assertIsNotNone(department)
            self.assertIsNotNone(semester)

            self.admin_id = admin["user_id"]
            self.student_id = student["user_id"]
            self.department_id = department["department_id"]
            self.semester_id = semester["semester_id"]

            cursor = db.execute(
                """
                INSERT INTO COURSE (
                    course_code, title, credits,
                    department, is_active, department_id
                )
                VALUES (?, ?, 3, ?, 1, ?)
                """,
                (
                    "MVC-ADM-A",
                    "MVC Administration Course A",
                    "Faculty Requirements",
                    None,
                ),
            )
            self.course_a_id = int(cursor.lastrowid)

            cursor = db.execute(
                """
                INSERT INTO COURSE (
                    course_code, title, credits,
                    department, is_active, department_id
                )
                VALUES (?, ?, 3, ?, 1, ?)
                """,
                (
                    "MVC-ADM-B",
                    "MVC Administration Course B",
                    "Faculty Requirements",
                    None,
                ),
            )
            self.course_b_id = int(cursor.lastrowid)

            db.commit()

        finally:
            db.close()

    def tearDown(self):
        self.temp_dir.cleanup()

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

    def test_admin_can_open_course_catalog(self):
        self._login(self.admin_id)

        response = self.client.get("/admin/courses")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Course Catalogue",
            response.get_data(as_text=True),
        )

    def test_admin_can_filter_course_catalog(self):
        self._login(self.admin_id)

        response = self.client.get(
            "/admin/courses?q=MVC-ADM-A&status=ACTIVE"
        )

        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("MVC-ADM-A", page)

    def test_admin_can_create_course(self):
        self._login(self.admin_id)

        response = self.client.post(
            "/admin/courses/create",
            data={
                "course_code": "MVC-NEW-101",
                "title": "MVC Created Course",
                "credits": "3",
                "department_choice": f"D:{self.department_id}",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "MVC-NEW-101 was added to the course catalogue.",
            response.get_data(as_text=True),
        )

        db = self._connect()
        try:
            course = db.execute(
                """
                SELECT course_code, department_id
                FROM COURSE
                WHERE course_code = 'MVC-NEW-101'
                """
            ).fetchone()
        finally:
            db.close()

        self.assertIsNotNone(course)
        self.assertEqual(course["department_id"], self.department_id)

    def test_admin_can_update_course(self):
        self._login(self.admin_id)

        response = self.client.post(
            f"/admin/courses/{self.course_a_id}/update",
            data={
                "course_code": "MVC-ADM-A",
                "title": "Updated MVC Course A",
                "credits": "4",
                "department_choice": f"D:{self.department_id}",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "MVC-ADM-A was updated successfully.",
            response.get_data(as_text=True),
        )

        db = self._connect()
        try:
            course = db.execute(
                "SELECT title, credits FROM COURSE WHERE course_id = ?",
                (self.course_a_id,),
            ).fetchone()
        finally:
            db.close()

        self.assertEqual(course["title"], "Updated MVC Course A")
        self.assertEqual(course["credits"], 4)

    def test_admin_can_toggle_course_status(self):
        self._login(self.admin_id)

        response = self.client.post(
            f"/admin/courses/{self.course_a_id}/toggle-status",
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "MVC-ADM-A was deactivated.",
            response.get_data(as_text=True),
        )

        db = self._connect()
        try:
            active = db.execute(
                "SELECT is_active FROM COURSE WHERE course_id = ?",
                (self.course_a_id,),
            ).fetchone()["is_active"]
        finally:
            db.close()

        self.assertEqual(active, 0)

    def test_admin_can_open_course_components(self):
        self._login(self.admin_id)

        response = self.client.get(
            f"/admin/courses/{self.course_a_id}/components"
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Course Components",
            response.get_data(as_text=True),
        )

    def test_admin_can_create_course_component(self):
        self._login(self.admin_id)

        response = self.client.post(
            f"/admin/courses/{self.course_a_id}/components/create",
            data={
                "component_code": "LEC-01",
                "component_name": "Lecture",
                "component_type": "LECTURE",
                "is_required": "1",
                "display_order": "1",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "LEC-01 was added to MVC-ADM-A.",
            response.get_data(as_text=True),
        )

        db = self._connect()
        try:
            component = db.execute(
                """
                SELECT component_id
                FROM COURSE_COMPONENT
                WHERE course_id = ?
                  AND component_code = 'LEC-01'
                """,
                (self.course_a_id,),
            ).fetchone()
        finally:
            db.close()

        self.assertIsNotNone(component)
        self.component_id = component["component_id"]

    def test_admin_can_update_course_component(self):
        self._login(self.admin_id)

        db = self._connect()
        try:
            cursor = db.execute(
                """
                INSERT INTO COURSE_COMPONENT (
                    course_id, component_code, component_type,
                    component_name, is_required, display_order
                )
                VALUES (?, 'LAB-01', 'LAB', 'Laboratory', 1, 2)
                """,
                (self.course_a_id,),
            )
            component_id = int(cursor.lastrowid)
            db.commit()
        finally:
            db.close()

        response = self.client.post(
            (
                f"/admin/courses/{self.course_a_id}/components/"
                f"{component_id}/update"
            ),
            data={
                "component_code": "LAB-02",
                "component_name": "Updated Laboratory",
                "component_type": "LAB",
                "is_required": "1",
                "display_order": "3",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "LAB-02 was updated successfully.",
            response.get_data(as_text=True),
        )

    def test_linked_component_type_cannot_be_changed(self):
        self._login(self.admin_id)

        db = self._connect()
        try:
            cursor = db.execute(
                """
                INSERT INTO COURSE_COMPONENT (
                    course_id, component_code, component_type,
                    component_name, is_required, display_order
                )
                VALUES (?, 'LEC-LINK', 'LECTURE', 'Lecture', 1, 1)
                """,
                (self.course_a_id,),
            )
            component_id = int(cursor.lastrowid)

            db.execute(
                """
                INSERT INTO SECTION (
                    course_id, semester_id, section_code,
                    capacity, enrolled_count, is_active, component_id
                )
                VALUES (?, ?, 'MVC-LEC-01', 30, 0, 1, ?)
                """,
                (
                    self.course_a_id,
                    self.semester_id,
                    component_id,
                ),
            )
            db.commit()
        finally:
            db.close()

        response = self.client.post(
            (
                f"/admin/courses/{self.course_a_id}/components/"
                f"{component_id}/update"
            ),
            data={
                "component_code": "LEC-LINK",
                "component_name": "Lecture",
                "component_type": "LAB",
                "is_required": "1",
                "display_order": "1",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Component type and required status cannot be changed",
            response.get_data(as_text=True),
        )

    def test_admin_can_open_course_prerequisites(self):
        self._login(self.admin_id)

        response = self.client.get(
            f"/admin/courses/{self.course_a_id}/prerequisites"
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Prerequisites",
            response.get_data(as_text=True),
        )

    def test_admin_can_create_and_remove_prerequisite(self):
        self._login(self.admin_id)

        create_response = self.client.post(
            f"/admin/courses/{self.course_a_id}/prerequisites/create",
            data={
                "prerequisite_course_id": str(self.course_b_id),
            },
            follow_redirects=True,
        )

        self.assertEqual(create_response.status_code, 200)
        self.assertIn(
            "MVC-ADM-B was added as a prerequisite for MVC-ADM-A.",
            create_response.get_data(as_text=True),
        )

        remove_response = self.client.post(
            (
                f"/admin/courses/{self.course_a_id}/prerequisites/"
                f"{self.course_b_id}/remove"
            ),
            follow_redirects=True,
        )

        self.assertEqual(remove_response.status_code, 200)
        self.assertIn(
            "MVC-ADM-B was removed from the prerequisites "
            "of MVC-ADM-A.",
            remove_response.get_data(as_text=True),
        )

    def test_admin_cannot_create_prerequisite_cycle(self):
        self._login(self.admin_id)

        first = self.client.post(
            f"/admin/courses/{self.course_a_id}/prerequisites/create",
            data={
                "prerequisite_course_id": str(self.course_b_id),
            },
            follow_redirects=True,
        )

        self.assertEqual(first.status_code, 200)

        second = self.client.post(
            f"/admin/courses/{self.course_b_id}/prerequisites/create",
            data={
                "prerequisite_course_id": str(self.course_a_id),
            },
            follow_redirects=True,
        )

        self.assertEqual(second.status_code, 200)
        self.assertIn(
            "This relationship would create a prerequisite cycle.",
            second.get_data(as_text=True),
        )

    def test_student_cannot_open_course_administration(self):
        self._login(self.student_id)

        response = self.client.get("/admin/courses")

        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
