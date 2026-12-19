import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import create_app
from app.config import Config
from tests.timetable_test_support import create_saved_timetable


class TimetableRouteIntegrationTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(
            prefix="uniplan_timetable_routes_"
        )

        self.database_path = (
            Path(self.temp_dir.name) / "timetable_test.db"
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
                SELECT semester_id, code, name
                FROM SEMESTER
                WHERE is_current = 1
                LIMIT 1
            """).fetchone()

            students = db.execute("""
                SELECT sp.user_id
                FROM STUDENT_PROFILE sp
                JOIN USER u
                    ON u.user_id = sp.user_id
                WHERE UPPER(TRIM(u.role)) = 'STUDENT'
                  AND u.is_active = 1
                  AND NOT EXISTS (
                      SELECT 1
                      FROM STUDENT_COURSE_PLAN p
                      WHERE p.student_id = sp.user_id
                        AND p.semester_id = ?
                  )
                ORDER BY sp.user_id
                LIMIT 2
            """, (
                semester["semester_id"] if semester else -1,
            )).fetchall()

            admin = db.execute("""
                SELECT user_id
                FROM USER
                WHERE UPPER(TRIM(role)) = 'ADMIN'
                  AND is_active = 1
                ORDER BY user_id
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
            self.components = {}
            self.sections = {}

            for course_code in ("AI-101", "AI-403"):
                course = db.execute("""
                    SELECT course_id, course_code, title
                    FROM COURSE
                    WHERE course_code = ?
                      AND is_active = 1
                    LIMIT 1
                """, (course_code,)).fetchone()

                self.assertIsNotNone(
                    course,
                    f"Required test course not found: {course_code}",
                )

                self.courses[course_code] = dict(course)

                component_rows = db.execute("""
                    SELECT component_id, component_code, component_type
                    FROM COURSE_COMPONENT
                    WHERE course_id = ?
                      AND is_required = 1
                    ORDER BY display_order, component_id
                """, (course["course_id"],)).fetchall()

                self.assertEqual(
                    len(component_rows),
                    1,
                    f"{course_code} should have one required component",
                )

                self.components[course_code] = dict(
                    component_rows[0]
                )

                section_rows = db.execute("""
                    SELECT
                        s.section_id,
                        s.section_code,
                        s.capacity,
                        s.enrolled_count
                    FROM SECTION s
                    WHERE s.course_id = ?
                      AND s.component_id = ?
                      AND s.semester_id = ?
                      AND s.is_active = 1
                      AND s.enrolled_count < s.capacity
                      AND EXISTS (
                          SELECT 1
                          FROM SECTION_MEETING sm
                          WHERE sm.section_id = s.section_id
                      )
                    ORDER BY s.section_code
                """, (
                    course["course_id"],
                    component_rows[0]["component_id"],
                    self.semester_id,
                )).fetchall()

                self.assertGreaterEqual(
                    len(section_rows),
                    2,
                    f"Expected at least two usable sections for {course_code}",
                )

                self.sections[course_code] = {
                    row["section_code"]: dict(row)
                    for row in section_rows
                }

            self.conflicting_sections = self._find_conflicting_sections()

            self.assertIsNotNone(
                self.conflicting_sections,
                "Expected an overlapping AI-101 and AI-403 section pair.",
            )

        finally:
            db.close()

    def tearDown(self):
        self.temp_dir.cleanup()

    # --------------------------------------------------------
    # Database and authentication helpers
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

    def _find_conflicting_sections(self):
        db = self._connect()

        try:
            ai101_sections = list(
                self.sections["AI-101"].values()
            )
            ai403_sections = list(
                self.sections["AI-403"].values()
            )

            for first in ai101_sections:
                first_meetings = db.execute("""
                    SELECT day_of_week, start_time, end_time
                    FROM SECTION_MEETING
                    WHERE section_id = ?
                """, (first["section_id"],)).fetchall()

                for second in ai403_sections:
                    second_meetings = db.execute("""
                        SELECT day_of_week, start_time, end_time
                        FROM SECTION_MEETING
                        WHERE section_id = ?
                    """, (second["section_id"],)).fetchall()

                    for left in first_meetings:
                        for right in second_meetings:
                            same_day = (
                                left["day_of_week"].upper()
                                == right["day_of_week"].upper()
                            )

                            overlaps = (
                                left["start_time"] < right["end_time"]
                                and left["end_time"] > right["start_time"]
                            )

                            if same_day and overlaps:
                                return (
                                    first["section_id"],
                                    second["section_id"],
                                )

            return None

        finally:
            db.close()

    def _ensure_prerequisites_passed(
        self,
        student_id,
        course_ids,
    ):
        db = self._connect()

        try:
            earlier_semester = db.execute("""
                SELECT semester_id
                FROM SEMESTER
                WHERE semester_id <> ?
                ORDER BY end_date DESC, semester_id DESC
                LIMIT 1
            """, (self.semester_id,)).fetchone()

            completion_semester_id = (
                earlier_semester["semester_id"]
                if earlier_semester
                else self.semester_id
            )

            for course_id in course_ids:
                prerequisites = db.execute("""
                    SELECT prerequisite_course_id
                    FROM COURSE_PREREQUISITE
                    WHERE course_id = ?
                """, (course_id,)).fetchall()

                for prerequisite in prerequisites:
                    prerequisite_id = prerequisite[
                        "prerequisite_course_id"
                    ]

                    existing = db.execute("""
                        SELECT 1
                        FROM STUDENT_COMPLETED_COURSE
                        WHERE student_id = ?
                          AND course_id = ?
                          AND completion_status = 'PASSED'
                        LIMIT 1
                    """, (
                        student_id,
                        prerequisite_id,
                    )).fetchone()

                    if existing is None:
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
                            student_id,
                            prerequisite_id,
                            completion_semester_id,
                            "2026-06-01",
                        ))

            db.commit()

        finally:
            db.close()

    def _create_plan(
        self,
        student_id,
        course_codes=("AI-101",),
        section_ids=None,
    ):
        if section_ids is None:
            section_ids = []

        course_ids = [
            self.courses[code]["course_id"]
            for code in course_codes
        ]

        self._ensure_prerequisites_passed(
            student_id,
            course_ids,
        )

        db = self._connect()

        try:
            cursor = db.execute("""
                INSERT INTO STUDENT_COURSE_PLAN (
                    student_id,
                    semester_id,
                    title,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                student_id,
                self.semester_id,
                "Timetable Integration Test",
                datetime.now(timezone.utc).isoformat(),
                datetime.now(timezone.utc).isoformat(),
            ))

            plan_id = cursor.lastrowid

            db.executemany("""
                INSERT INTO STUDENT_PLAN_SECTION (
                    plan_id,
                    section_id
                )
                VALUES (?, ?)
            """, [
                (plan_id, section_id)
                for section_id in section_ids
            ])

            db.commit()
            return plan_id

        finally:
            db.close()

    def _post(self, data):
        return self.client.post(
            "/timetable",
            data=data,
            follow_redirects=True,
        )

    def _options(self, plan_id):
        db = self._connect()

        try:
            return db.execute("""
                SELECT
                    timetable_id,
                    name,
                    is_selected,
                    generation_mode,
                    generated_at
                FROM TIMETABLE
                WHERE plan_id = ?
                ORDER BY timetable_id
            """, (plan_id,)).fetchall()

        finally:
            db.close()

    # --------------------------------------------------------
    # Authentication and page rendering
    # --------------------------------------------------------

    def test_unauthenticated_user_is_redirected_to_login(self):
        response = self.client.get("/timetable")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

    def test_non_student_account_is_forbidden(self):
        self._login(self.admin_id)

        response = self.client.get("/timetable")

        self.assertEqual(response.status_code, 403)
        self.assertIn(
            "student accounts only",
            response.get_data(as_text=True),
        )

    def test_student_without_current_plan_sees_empty_state(self):
        self._login(self.student_id)

        response = self.client.get("/timetable")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Add courses to My Plan before creating a timetable.",
            response.get_data(as_text=True),
        )

    def test_schedule_lab_renders_course_components_and_manual_builder(self):
        section_id = self.sections["AI-101"]["LEC-01"]["section_id"]

        plan_id = self._create_plan(
            self.student_id,
            ("AI-101",),
            [section_id],
        )

        self._login(self.student_id)

        response = self.client.get("/timetable")

        self.assertEqual(response.status_code, 200)

        page = response.get_data(as_text=True)

        self.assertIn("Generate Timetable Options", page)
        self.assertIn("Build a Timetable Manually", page)
        self.assertIn("AI-101", page)
        self.assertIn("Choose lecture section", page)
        self.assertIn("Timetable Alternatives", page)

        self.assertEqual(len(self._options(plan_id)), 0)

    # --------------------------------------------------------
    # Automatic timetable generation
    # --------------------------------------------------------

    def test_student_can_generate_automatic_options(self):
        section_id = self.sections["AI-101"]["LEC-01"]["section_id"]

        plan_id = self._create_plan(
            self.student_id,
            ("AI-101",),
            [section_id],
        )

        self._login(self.student_id)

        response = self._post({
            "action": "generate",
        })

        self.assertEqual(response.status_code, 200)

        options = self._options(plan_id)

        self.assertEqual(len(options), 2)

        self.assertTrue(
            all(row["generation_mode"] == "AUTO" for row in options)
        )

        self.assertTrue(
            all(row["is_selected"] == 0 for row in options)
        )

        self.assertIn(
            (
                "Generated and saved 2 valid timetable option(s). "
                "Fewer than three were possible with the current "
                "section availability and conflict constraints."
            ),
            response.get_data(as_text=True),
        )

    # --------------------------------------------------------
    # Manual timetable creation
    # --------------------------------------------------------

    def test_student_can_create_manual_timetable(self):
        section_id = self.sections["AI-101"]["LEC-01"]["section_id"]
        component_id = self.components["AI-101"]["component_id"]

        plan_id = self._create_plan(
            self.student_id,
            ("AI-101",),
            [section_id],
        )

        second_section_id = self.sections["AI-101"]["LEC-02"]["section_id"]

        self._login(self.student_id)

        response = self._post({
            "action": "create",
            "name": "My Manual Schedule",
            f"component_{component_id}": str(second_section_id),
        })

        self.assertEqual(response.status_code, 200)

        options = self._options(plan_id)

        self.assertEqual(len(options), 1)
        self.assertEqual(options[0]["name"], "My Manual Schedule")
        self.assertEqual(options[0]["generation_mode"], "MANUAL")
        self.assertEqual(options[0]["is_selected"], 1)

        self.assertIn(
            "Your manual timetable alternative has been saved.",
            response.get_data(as_text=True),
        )

    def test_manual_creation_rejects_overlapping_sections(self):
        first_section, second_section = self.conflicting_sections

        plan_id = self._create_plan(
            self.student_id,
            ("AI-101", "AI-403"),
            [first_section, second_section],
        )

        first_component = self.components["AI-101"]["component_id"]
        second_component = self.components["AI-403"]["component_id"]

        self._login(self.student_id)

        response = self._post({
            "action": "create",
            "name": "Conflicting Schedule",
            f"component_{first_component}": str(first_section),
            f"component_{second_component}": str(second_section),
        })

        self.assertEqual(response.status_code, 200)

        self.assertEqual(len(self._options(plan_id)), 0)

        self.assertIn(
            "overlapping meetings",
            response.get_data(as_text=True),
        )

    # --------------------------------------------------------
    # Timetable selection
    # --------------------------------------------------------

    def test_student_can_activate_an_option_and_remove_other_options(self):
        section_id = self.sections["AI-101"]["LEC-01"]["section_id"]
        other_section_id = self.sections["AI-101"]["LEC-02"]["section_id"]

        plan_id = self._create_plan(
            self.student_id,
            ("AI-101",),
            [section_id],
        )

        db = self._connect()

        try:
            first = create_saved_timetable(
                db,
                plan_id,
                [section_id],
                name="First Option",
                generated_at=datetime.now(timezone.utc).isoformat(),
            )

            second = create_saved_timetable(
                db,
                plan_id,
                [other_section_id],
                name="Second Option",
                generated_at=datetime.now(timezone.utc).isoformat(),
            )

        finally:
            db.close()

        self._login(self.student_id)

        response = self._post({
            "action": "select",
            "timetable_id": str(second),
        })

        self.assertEqual(response.status_code, 200)

        options = self._options(plan_id)

        self.assertEqual(len(options), 1)
        self.assertEqual(options[0]["timetable_id"], second)
        self.assertEqual(options[0]["is_selected"], 1)

        self.assertIn(
            "Your active timetable has been saved.",
            response.get_data(as_text=True),
        )

    def test_student_cannot_select_another_students_timetable(self):
        own_section = self.sections["AI-101"]["LEC-01"]["section_id"]
        foreign_section = self.sections["AI-101"]["LEC-02"]["section_id"]

        own_plan = self._create_plan(
            self.student_id,
            ("AI-101",),
            [own_section],
        )

        foreign_plan = self._create_plan(
            self.other_student_id,
            ("AI-101",),
            [foreign_section],
        )

        db = self._connect()

        try:
            foreign_timetable = create_saved_timetable(
                db,
                foreign_plan,
                [foreign_section],
                name="Private Option",
            )

        finally:
            db.close()

        self._login(self.student_id)

        response = self._post({
            "action": "select",
            "timetable_id": str(foreign_timetable),
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "does not belong to your course plan",
            response.get_data(as_text=True),
        )

        options = self._options(foreign_plan)

        self.assertEqual(len(options), 1)
        self.assertEqual(
            options[0]["timetable_id"],
            foreign_timetable,
        )

        self.assertEqual(len(self._options(own_plan)), 0)

    def test_expired_option_is_removed_when_student_selects_it(self):
        section_id = self.sections["AI-101"]["LEC-01"]["section_id"]

        plan_id = self._create_plan(
            self.student_id,
            ("AI-101",),
            [section_id],
        )

        expired_at = (
            datetime.now(timezone.utc)
            - timedelta(hours=60)
        ).isoformat()

        db = self._connect()

        try:
            timetable_id = create_saved_timetable(
                db,
                plan_id,
                [section_id],
                name="Expired Option",
                generated_at=expired_at,
            )

        finally:
            db.close()

        self._login(self.student_id)

        response = self._post({
            "action": "select",
            "timetable_id": str(timetable_id),
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "expired after 48 hours",
            response.get_data(as_text=True),
        )

        self.assertEqual(len(self._options(plan_id)), 0)

    # --------------------------------------------------------
    # Invalid actions
    # --------------------------------------------------------

    def test_unknown_post_action_is_rejected(self):
        section_id = self.sections["AI-101"]["LEC-01"]["section_id"]

        self._create_plan(
            self.student_id,
            ("AI-101",),
            [section_id],
        )

        self._login(self.student_id)

        response = self._post({
            "action": "unknown",
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Unknown Schedule Lab action.",
            response.get_data(as_text=True),
        )


if __name__ == "__main__":
    unittest.main()
