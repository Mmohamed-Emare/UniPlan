import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import create_app
from app.config import Config


class CourseOfferingRouteIntegrationTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(
            prefix="uniplan_offering_routes_"
        )
        self.database_path = (
            Path(self.temp_dir.name) / "offerings_test.db"
        )

        source_path = Path(Config.DATABASE_PATH).resolve()
        source = sqlite3.connect(
            f"{source_path.as_uri()}?mode=ro",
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
            admin = db.execute(
                """
                SELECT user_id
                FROM USER
                WHERE role = 'ADMIN' AND is_active = 1
                ORDER BY user_id
                LIMIT 1
                """
            ).fetchone()

            semester = db.execute(
                """
                SELECT semester_id
                FROM SEMESTER
                WHERE is_current = 1
                ORDER BY semester_id
                LIMIT 1
                """
            ).fetchone()

            self.assertIsNotNone(admin)
            self.assertIsNotNone(semester)

            self.admin_id = admin["user_id"]
            self.semester_id = semester["semester_id"]

            cursor = db.execute(
                """
                INSERT INTO COURSE (
                    course_code,
                    title,
                    credits,
                    department,
                    is_active,
                    department_id
                )
                VALUES (?, ?, 3, ?, 1, NULL)
                """,
                (
                    "MVC-OFFERING-TEST",
                    "MVC Course Offering Test",
                    "Faculty Requirements",
                ),
            )
            self.course_id = int(cursor.lastrowid)

            cursor = db.execute(
                """
                INSERT INTO COURSE_COMPONENT (
                    course_id,
                    component_code,
                    component_type,
                    component_name,
                    is_required,
                    display_order
                )
                VALUES (?, ?, ?, ?, 1, 1)
                """,
                (
                    self.course_id,
                    "LEC-TEST",
                    "LECTURE",
                    "Test Lecture",
                ),
            )
            self.component_id = int(cursor.lastrowid)

            cursor = db.execute(
                """
                INSERT INTO SECTION (
                    course_id,
                    semester_id,
                    section_code,
                    capacity,
                    enrolled_count,
                    is_active,
                    component_id
                )
                VALUES (?, ?, ?, 30, 10, 1, ?)
                """,
                (
                    self.course_id,
                    self.semester_id,
                    "LEC-01",
                    self.component_id,
                ),
            )
            self.section_id = int(cursor.lastrowid)

            first_meeting = db.execute(
                """
                INSERT INTO SECTION_MEETING (
                    section_id,
                    day_of_week,
                    start_time,
                    end_time,
                    location
                )
                VALUES (?, 'SUNDAY', '09:00', '10:00', 'Room A')
                """,
                (self.section_id,),
            )
            self.meeting_id = int(first_meeting.lastrowid)

            db.execute(
                """
                INSERT INTO SECTION_MEETING (
                    section_id,
                    day_of_week,
                    start_time,
                    end_time,
                    location
                )
                VALUES (?, 'TUESDAY', '09:00', '10:00', 'Room A')
                """,
                (self.section_id,),
            )

            db.commit()

        finally:
            db.close()

        self._login(self.admin_id)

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

    def _offerings_url(self):
        return f"/admin/courses/{self.course_id}/offerings"

    def _section_url(self, section_id):
        return (
            f"/admin/courses/{self.course_id}/offerings/"
            f"sections/{section_id}"
        )

    def test_admin_can_open_course_offerings(self):
        response = self.client.get(self._offerings_url())

        self.assertEqual(response.status_code, 200)

        page = response.get_data(as_text=True)
        self.assertIn("Course Offerings", page)
        self.assertIn("MVC-OFFERING-TEST", page)
        self.assertIn("LEC-01", page)

    def test_admin_can_create_course_section(self):
        response = self.client.post(
            f"{self._offerings_url()}/sections/create",
            data={
                "semester_id": str(self.semester_id),
                "component_id": str(self.component_id),
                "section_code": "LEC-02",
                "capacity": "25",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Course section created successfully.",
            response.get_data(as_text=True),
        )

        db = self._connect()
        try:
            row = db.execute(
                """
                SELECT capacity, enrolled_count, is_active
                FROM SECTION
                WHERE course_id = ?
                  AND semester_id = ?
                  AND section_code = 'LEC-02'
                """,
                (self.course_id, self.semester_id),
            ).fetchone()

            self.assertIsNotNone(row)
            self.assertEqual(row["capacity"], 25)
            self.assertEqual(row["enrolled_count"], 0)
            self.assertEqual(row["is_active"], 1)
        finally:
            db.close()

    def test_admin_can_update_course_section(self):
        response = self.client.post(
            f"{self._section_url(self.section_id)}/update",
            data={
                "semester_id": str(self.semester_id),
                "section_code": "LEC-UPDATED",
                "capacity": "35",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Section updated successfully.",
            response.get_data(as_text=True),
        )

        db = self._connect()
        try:
            row = db.execute(
                """
                SELECT section_code, capacity
                FROM SECTION
                WHERE section_id = ?
                """,
                (self.section_id,),
            ).fetchone()

            self.assertEqual(row["section_code"], "LEC-UPDATED")
            self.assertEqual(row["capacity"], 35)
        finally:
            db.close()

    def test_admin_can_toggle_course_section_status(self):
        response = self.client.post(
            f"{self._section_url(self.section_id)}/toggle-status",
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Section deactivated successfully.",
            response.get_data(as_text=True),
        )

        db = self._connect()
        try:
            row = db.execute(
                "SELECT is_active FROM SECTION WHERE section_id = ?",
                (self.section_id,),
            ).fetchone()

            self.assertEqual(row["is_active"], 0)
        finally:
            db.close()

    def test_admin_can_create_course_section_meeting(self):
        response = self.client.post(
            f"{self._section_url(self.section_id)}/meetings/create",
            data={
                "day_of_week": "WEDNESDAY",
                "start_time": "13:00",
                "end_time": "14:00",
                "location": "Room B",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Section meeting created successfully.",
            response.get_data(as_text=True),
        )

        db = self._connect()
        try:
            row = db.execute(
                """
                SELECT start_time, end_time, location
                FROM SECTION_MEETING
                WHERE section_id = ?
                  AND day_of_week = 'WEDNESDAY'
                """,
                (self.section_id,),
            ).fetchone()

            self.assertIsNotNone(row)
            self.assertEqual(row["start_time"], "13:00")
            self.assertEqual(row["end_time"], "14:00")
            self.assertEqual(row["location"], "Room B")
        finally:
            db.close()

    def test_admin_can_update_course_section_meeting(self):
        response = self.client.post(
            (
                f"{self._section_url(self.section_id)}/"
                f"meetings/{self.meeting_id}/update"
            ),
            data={
                "day_of_week": "WEDNESDAY",
                "start_time": "13:00",
                "end_time": "14:00",
                "location": "Updated Room",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Section meeting updated successfully.",
            response.get_data(as_text=True),
        )

        db = self._connect()
        try:
            row = db.execute(
                """
                SELECT day_of_week, start_time, end_time, location
                FROM SECTION_MEETING
                WHERE meeting_id = ?
                """,
                (self.meeting_id,),
            ).fetchone()

            self.assertEqual(row["day_of_week"], "WEDNESDAY")
            self.assertEqual(row["start_time"], "13:00")
            self.assertEqual(row["end_time"], "14:00")
            self.assertEqual(row["location"], "Updated Room")
        finally:
            db.close()

    def test_admin_can_remove_course_section_meeting(self):
        response = self.client.post(
            (
                f"{self._section_url(self.section_id)}/"
                f"meetings/{self.meeting_id}/remove"
            ),
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Section meeting removed successfully.",
            response.get_data(as_text=True),
        )

        db = self._connect()
        try:
            row = db.execute(
                """
                SELECT meeting_id
                FROM SECTION_MEETING
                WHERE meeting_id = ?
                  AND section_id = ?
                """,
                (self.meeting_id, self.section_id),
            ).fetchone()

            self.assertIsNone(row)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
