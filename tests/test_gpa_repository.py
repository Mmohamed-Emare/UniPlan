import sqlite3
import unittest
from datetime import datetime, timezone

from app.models.gpa import (
    GPAEntry,
    GPACourse,
    GPAScale,
    Semester,
)
from app.repositories.gpa_repository import GPARepository


class GPARepositoryTests(unittest.TestCase):

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")

        self.db.executescript(
            """
            CREATE TABLE STUDENT_PROFILE (
                user_id INTEGER PRIMARY KEY
            );

            CREATE TABLE COURSE (
                course_id INTEGER PRIMARY KEY,
                course_code TEXT NOT NULL,
                title TEXT NOT NULL,
                credits INTEGER NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE SEMESTER (
                semester_id INTEGER PRIMARY KEY,
                code TEXT NOT NULL,
                name TEXT NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                is_current INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE GPA_SCALE (
                grade_scale_id INTEGER PRIMARY KEY,
                letter_grade TEXT NOT NULL UNIQUE,
                min_score REAL NOT NULL,
                max_score REAL NOT NULL CHECK (max_score >= min_score),
                grade_points REAL NOT NULL CHECK (grade_points >= 0.0)
            );

            CREATE TABLE GPA_ENTRY (
                gpa_entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                course_id INTEGER NOT NULL,
                semester_id INTEGER NOT NULL,
                input_type TEXT NOT NULL,
                numeric_score REAL,
                grade_scale_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (student_id)
                    REFERENCES STUDENT_PROFILE(user_id),
                FOREIGN KEY (course_id)
                    REFERENCES COURSE(course_id),
                FOREIGN KEY (semester_id)
                    REFERENCES SEMESTER(semester_id),
                FOREIGN KEY (grade_scale_id)
                    REFERENCES GPA_SCALE(grade_scale_id)
            );

            INSERT INTO STUDENT_PROFILE (user_id)
            VALUES (1), (2);

            INSERT INTO COURSE (
                course_id, course_code, title, credits, is_active
            )
            VALUES
                (10, 'CS101', 'Computer Science', 4, 1),
                (11, 'CS102', 'Inactive Course', 3, 0),
                (12, 'CS103', 'Second Course', 3, 1);

            INSERT INTO SEMESTER (
                semester_id, code, name,
                start_date, end_date, is_current
            )
            VALUES
                (1, 'FALL', 'Fall Semester',
                 '2026-09-01', '2027-01-31', 1),
                (2, 'SPRING', 'Spring Semester',
                 '2027-02-01', '2027-06-30', 0);

            INSERT INTO GPA_SCALE (
                grade_scale_id, letter_grade,
                min_score, max_score, grade_points
            )
            VALUES
                (1, 'A+', 95, 100, 4.0),
                (2, 'A', 90, 94.99, 3.5),
                (3, 'A-', 88, 89.99, 3.0);
            """
        )

        self.db.commit()
        self.repository = GPARepository()

    def tearDown(self):
        self.db.close()

    def make_entry(
        self,
        *,
        student_id=1,
        course_id=10,
        semester_id=1,
        input_type="NUMERIC",
        numeric_score=96.5,
        grade_scale_id=1,
        created_at="2026-12-10T12:00:00+00:00",
    ):
        return GPAEntry(
            gpa_entry_id=None,
            student_id=student_id,
            course_id=course_id,
            semester_id=semester_id,
            input_type=input_type,
            numeric_score=numeric_score,
            grade_scale_id=grade_scale_id,
            created_at=created_at,
        )

    def test_authorization_lookup(self):
        self.assertTrue(
            self.repository.has_student_profile(self.db, 1)
        )
        self.assertFalse(
            self.repository.has_student_profile(self.db, 999)
        )

    def test_list_semesters_courses_and_scales(self):
        semesters = self.repository.list_semesters(self.db)
        courses = self.repository.list_active_courses(self.db)
        scales = self.repository.list_grade_scales(self.db)

        self.assertEqual(len(semesters), 2)
        self.assertIsInstance(semesters[0], Semester)
        self.assertEqual(semesters[0]["semester_id"], 2)

        self.assertEqual(len(courses), 2)
        self.assertTrue(all(isinstance(item, GPACourse) for item in courses))
        self.assertNotIn(11, {item.course_id for item in courses})

        self.assertEqual(len(scales), 3)
        self.assertTrue(all(isinstance(item, GPAScale) for item in scales))

        admin_scales = self.repository.list_grade_scales(
            self.db,
            include_usage=True,
        )
        self.assertEqual(admin_scales[0].usage_count, 0)

    def test_course_semester_and_scale_lookup(self):
        course = self.repository.get_active_course(self.db, 10)
        self.assertEqual(course.course_code, "CS101")

        self.assertIsNone(
            self.repository.get_active_course(self.db, 11)
        )

        semester = self.repository.get_semester(self.db, 1)
        self.assertEqual(semester.code, "FALL")

        self.assertIsNone(
            self.repository.get_semester(self.db, 999)
        )

        scale = self.repository.find_grade_scale_for_score(
            self.db,
            96.5,
        )
        self.assertEqual(scale.letter_grade, "A+")

        self.assertIsNone(
            self.repository.find_grade_scale_for_score(
                self.db,
                80,
            )
        )

    def test_save_numeric_and_letter_entries(self):
        operation, course_code = self.repository.save_entry(
            self.db,
            self.make_entry(),
        )

        self.assertEqual(operation, "saved")
        self.assertEqual(course_code, "CS101")

        operation, _ = self.repository.save_entry(
            self.db,
            self.make_entry(
                input_type="LETTER",
                numeric_score=None,
                grade_scale_id=2,
            ),
        )

        self.assertEqual(operation, "updated")

        rows = self.repository.list_student_entries(self.db, 1)

        self.assertEqual(len(rows), 1)
        self.assertIsInstance(rows[0], GPAEntry)
        self.assertEqual(rows[0].input_type, "LETTER")
        self.assertIsNone(rows[0].numeric_score)
        self.assertEqual(rows[0].letter_grade, "A")
        self.assertEqual(rows[0].course_code, "CS101")
        self.assertEqual(rows[0]["credits"], 4)

    def test_save_is_separate_for_student_and_semester(self):
        self.repository.save_entry(
            self.db,
            self.make_entry(student_id=1),
        )

        operation, _ = self.repository.save_entry(
            self.db,
            self.make_entry(student_id=2),
        )
        self.assertEqual(operation, "saved")

        operation, _ = self.repository.save_entry(
            self.db,
            self.make_entry(semester_id=2),
        )
        self.assertEqual(operation, "saved")

        rows_student_1 = self.repository.list_student_entries(
            self.db,
            1,
        )
        rows_student_2 = self.repository.list_student_entries(
            self.db,
            2,
        )

        self.assertEqual(len(rows_student_1), 2)
        self.assertEqual(len(rows_student_2), 1)

    def test_save_rejects_missing_related_records(self):
        cases = [
            (
                self.make_entry(course_id=11),
                "course_missing",
            ),
            (
                self.make_entry(course_id=999),
                "course_missing",
            ),
            (
                self.make_entry(semester_id=999),
                "semester_missing",
            ),
            (
                self.make_entry(numeric_score=80),
                "scale_missing",
            ),
            (
                self.make_entry(
                    input_type="LETTER",
                    numeric_score=None,
                    grade_scale_id=999,
                ),
                "scale_missing",
            ),
        ]

        for entry, expected_status in cases:
            with self.subTest(expected_status=expected_status):
                status, _ = self.repository.save_entry(
                    self.db,
                    entry,
                )
                self.assertEqual(status, expected_status)

        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM GPA_ENTRY"
            ).fetchone()[0],
            0,
        )

    def test_latest_entry_uses_created_at_and_entry_id(self):
        self.repository.save_entry(
            self.db,
            self.make_entry(
                created_at="2026-12-01T00:00:00+00:00",
            ),
        )

        # Simulate an older duplicate record already in the database.
        self.db.execute(
            """
            INSERT INTO GPA_ENTRY (
                student_id, course_id, semester_id,
                input_type, numeric_score, grade_scale_id, created_at
            )
            VALUES (1, 10, 1, 'LETTER', NULL, 2, ?)
            """,
            ("2026-12-05T00:00:00+00:00",),
        )
        self.db.commit()

        latest = self.repository.get_latest_entry(
            self.db,
            1,
            10,
            1,
        )

        self.assertIsNotNone(latest)
        self.assertEqual(latest.created_at, "2026-12-05T00:00:00+00:00")

    def test_remove_entry_is_scoped_to_student(self):
        self.repository.save_entry(
            self.db,
            self.make_entry(student_id=1),
        )

        self.assertFalse(
            self.repository.remove_entry(
                self.db,
                2,
                10,
                1,
            )
        )

        self.assertIsNotNone(
            self.repository.get_latest_entry(
                self.db,
                1,
                10,
                1,
            )
        )

        self.assertTrue(
            self.repository.remove_entry(
                self.db,
                1,
                10,
                1,
            )
        )

        self.assertIsNone(
            self.repository.get_latest_entry(
                self.db,
                1,
                10,
                1,
            )
        )

    def test_create_grade_scale_and_reject_overlap(self):
        new_scale = GPAScale(
            grade_scale_id=None,
            letter_grade="B+",
            min_score=80,
            max_score=84.99,
            grade_points=3.3,
        )

        status, conflict = self.repository.create_grade_scale(
            self.db,
            new_scale,
        )

        self.assertEqual(status, "created")
        self.assertIsNone(conflict)

        overlapping = GPAScale(
            grade_scale_id=None,
            letter_grade="B",
            min_score=84.5,
            max_score=87.99,
            grade_points=3.0,
        )

        status, conflict = self.repository.create_grade_scale(
            self.db,
            overlapping,
        )

        self.assertEqual(status, "overlap")
        self.assertEqual(conflict, "B+")

    def test_update_grade_scale_excludes_itself_from_overlap(self):
        scale = GPAScale(
            grade_scale_id=None,
            letter_grade="A+",
            min_score=95,
            max_score=100,
            grade_points=4.1,
        )

        status, _ = self.repository.update_grade_scale(
            self.db,
            1,
            scale,
        )

        self.assertEqual(status, "updated")

        updated = self.repository.get_grade_scale(self.db, 1)

        self.assertEqual(updated.grade_points, 4.1)

        overlapping = GPAScale(
            grade_scale_id=None,
            letter_grade="A+",
            min_score=89,
            max_score=92,
            grade_points=4.0,
        )

        status, conflict = self.repository.update_grade_scale(
            self.db,
            1,
            overlapping,
        )

        self.assertEqual(status, "overlap")
        self.assertEqual(conflict, "A")

        missing_status, _ = self.repository.update_grade_scale(
            self.db,
            999,
            scale,
        )
        self.assertEqual(missing_status, "not_found")

    def test_delete_grade_scale_protects_used_ranges(self):
        self.repository.save_entry(
            self.db,
            self.make_entry(),
        )

        status, letter, usage = self.repository.delete_grade_scale(
            self.db,
            1,
        )

        self.assertEqual(status, "in_use")
        self.assertEqual(letter, "A+")
        self.assertEqual(usage, 1)

        status, letter, usage = self.repository.delete_grade_scale(
            self.db,
            2,
        )

        self.assertEqual(status, "deleted")
        self.assertEqual(letter, "A")
        self.assertEqual(usage, 0)

        status, _, _ = self.repository.delete_grade_scale(
            self.db,
            999,
        )
        self.assertEqual(status, "not_found")

    def test_demo_scale_only_loads_into_empty_table(self):
        loaded = self.repository.load_demo_scale(self.db)
        self.assertFalse(loaded)

        self.db.execute("DELETE FROM GPA_SCALE")
        self.db.commit()

        loaded = self.repository.load_demo_scale(self.db)
        self.assertTrue(loaded)

        rows = self.db.execute(
            "SELECT COUNT(*) FROM GPA_SCALE"
        ).fetchone()[0]

        self.assertEqual(rows, 9)

        f_grade = self.db.execute(
            """
            SELECT min_score, max_score, grade_points
            FROM GPA_SCALE
            WHERE letter_grade = 'F'
            """
        ).fetchone()

        self.assertEqual(
            tuple(f_grade),
            (0.0, 49.99, 0.0),
        )


if __name__ == "__main__":
    unittest.main()
