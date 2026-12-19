import sqlite3
import unittest

from app.models.gpa import (
    GPAEntry,
    GPAEntryInput,
    GPAScale,
    GPASummary,
)
from app.repositories.gpa_repository import GPARepository
from app.services.gpa_service import GPAService


class GPAServiceTests(unittest.TestCase):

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
        self.service = GPAService(self.repository)

    def tearDown(self):
        self.db.close()

    # --------------------------------------------------------
    # Test data helpers
    # --------------------------------------------------------

    def entry_form(self, **overrides):
        data = {
            "course_id": "10",
            "semester_id": "1",
            "input_type": "NUMERIC",
            "numeric_score": "96.50",
        }
        data.update(overrides)
        return data

    def save_raw_entry(
        self,
        *,
        student_id=1,
        course_id=10,
        semester_id=1,
        grade_scale_id=1,
        created_at="2026-12-10T12:00:00+00:00",
        input_type="LETTER",
        numeric_score=None,
    ):
        self.db.execute(
            """
            INSERT INTO GPA_ENTRY (
                student_id,
                course_id,
                semester_id,
                input_type,
                numeric_score,
                grade_scale_id,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                student_id,
                course_id,
                semester_id,
                input_type,
                numeric_score,
                grade_scale_id,
                created_at,
            ),
        )
        self.db.commit()

    # --------------------------------------------------------
    # Authorization
    # --------------------------------------------------------

    def test_student_profile_check(self):
        self.assertTrue(
            self.service.has_student_profile(self.db, 1)
        )
        self.assertFalse(
            self.service.has_student_profile(self.db, 999)
        )

    # --------------------------------------------------------
    # GPA calculation
    # --------------------------------------------------------

    def test_weighted_gpa_calculation(self):
        entries = [
            GPAEntry(
                gpa_entry_id=1,
                student_id=1,
                course_id=10,
                semester_id=1,
                input_type="LETTER",
                numeric_score=None,
                grade_scale_id=1,
                created_at="2026-12-10",
                grade_points=4.0,
                credits=4,
            ),
            GPAEntry(
                gpa_entry_id=2,
                student_id=1,
                course_id=12,
                semester_id=1,
                input_type="LETTER",
                numeric_score=None,
                grade_scale_id=2,
                created_at="2026-12-10",
                grade_points=3.5,
                credits=3,
            ),
        ]

        summary = self.service.calculate_gpa(entries)

        self.assertIsInstance(summary, GPASummary)
        self.assertAlmostEqual(summary.weighted_points, 26.5)
        self.assertAlmostEqual(summary.credits, 7.0)
        self.assertAlmostEqual(summary.gpa, 26.5 / 7.0)

    def test_empty_gpa_calculation(self):
        summary = self.service.calculate_gpa([])

        self.assertIsNone(summary.gpa)
        self.assertEqual(summary.credits, 0)
        self.assertEqual(summary.weighted_points, 0)

    def test_build_calculator_uses_latest_entry_per_course_and_semester(self):
        # Older entry for CS101: A-
        self.save_raw_entry(
            course_id=10,
            semester_id=1,
            grade_scale_id=3,
            created_at="2026-10-01T00:00:00+00:00",
        )

        # Newer entry for CS101: A+
        self.save_raw_entry(
            course_id=10,
            semester_id=1,
            grade_scale_id=1,
            created_at="2026-12-01T00:00:00+00:00",
        )

        # Another course in the same semester: A
        self.save_raw_entry(
            course_id=12,
            semester_id=1,
            grade_scale_id=2,
            created_at="2026-12-02T00:00:00+00:00",
        )

        # Same course, separate semester.
        self.save_raw_entry(
            course_id=10,
            semester_id=2,
            grade_scale_id=1,
            created_at="2027-03-01T00:00:00+00:00",
        )

        calculator = self.service.build_calculator(
            self.db,
            1,
            "1",
        )

        self.assertEqual(calculator.selected_semester_id, 1)
        self.assertEqual(len(calculator.entries), 2)

        self.assertEqual(
            calculator.semester_summary.credits,
            7,
        )
        self.assertAlmostEqual(
            calculator.semester_summary.gpa,
            26.5 / 7,
        )

        self.assertEqual(
            calculator.cumulative_summary.credits,
            11,
        )

        self.assertAlmostEqual(
            calculator.cumulative_summary.gpa,
            42.5 / 11,
        )

        cs101 = next(
            entry for entry in calculator.entries
            if entry.course_id == 10
        )

        self.assertEqual(cs101.letter_grade, "A+")

        # Invalid requested semester falls back to current.
        fallback = self.service.build_calculator(
            self.db,
            1,
            "999",
        )

        self.assertEqual(fallback.selected_semester_id, 1)

        # Valid second semester selection.
        second_semester = self.service.build_calculator(
            self.db,
            1,
            "2",
        )

        self.assertEqual(second_semester.selected_semester_id, 2)
        self.assertEqual(len(second_semester.entries), 1)
        self.assertAlmostEqual(
            second_semester.semester_summary.gpa,
            4.0,
        )

    def test_calculator_falls_back_to_most_recent_when_no_current_semester(self):
        self.db.execute(
            "UPDATE SEMESTER SET is_current = 0"
        )
        self.db.commit()

        calculator = self.service.build_calculator(
            self.db,
            1,
            None,
        )

        self.assertEqual(calculator.selected_semester_id, 2)

    def test_calculator_handles_no_semesters(self):
        self.db.execute("DELETE FROM SEMESTER")
        self.db.commit()

        calculator = self.service.build_calculator(
            self.db,
            1,
            None,
        )

        self.assertIsNone(calculator.selected_semester)
        self.assertIsNone(calculator.selected_semester_id)
        self.assertIsNone(calculator.semester_summary.gpa)
        self.assertIsNone(calculator.cumulative_summary.gpa)

    # --------------------------------------------------------
    # Entry validation
    # --------------------------------------------------------

    def test_valid_numeric_entry_form(self):
        data, error = self.service.validate_entry_form(
            self.db,
            self.entry_form(numeric_score="96.50"),
        )

        self.assertIsNone(error)
        self.assertIsInstance(data, GPAEntryInput)
        self.assertEqual(data.input_type, "NUMERIC")
        self.assertEqual(data.numeric_score, 96.5)
        self.assertEqual(data.grade_scale_id, 1)

    def test_numeric_score_is_rounded_to_two_decimal_places(self):
        # A value differing by less than the existing tolerance
        # is accepted and normalized to two decimal places.
        data, error = self.service.validate_entry_form(
            self.db,
            self.entry_form(numeric_score="96.500000001"),
        )

        self.assertIsNone(error)
        self.assertEqual(data.numeric_score, 96.5)

    def test_numeric_validation_errors(self):
        cases = [
            (
                {"numeric_score": "not-a-number"},
                "Enter a valid numeric score.",
            ),
            (
                {"numeric_score": "-1"},
                "Numeric score must be between 0 and 100, "
                "with no more than two decimal places.",
            ),
            (
                {"numeric_score": "100.01"},
                "Numeric score must be between 0 and 100, "
                "with no more than two decimal places.",
            ),
            (
                {"numeric_score": "93.251"},
                "Numeric score must be between 0 and 100, "
                "with no more than two decimal places.",
            ),
            (
                {"numeric_score": "nan"},
                "Numeric score must be between 0 and 100, "
                "with no more than two decimal places.",
            ),
            (
                {"numeric_score": "inf"},
                "Numeric score must be between 0 and 100, "
                "with no more than two decimal places.",
            ),
            (
                {"numeric_score": "80"},
                "No configured GPA scale range matches this score. "
                "Contact the administrator.",
            ),
        ]

        for overrides, expected_error in cases:
            with self.subTest(overrides=overrides):
                data, error = self.service.validate_entry_form(
                    self.db,
                    self.entry_form(**overrides),
                )

                self.assertIsNone(data)
                self.assertEqual(error, expected_error)

    def test_entry_validation_rejects_invalid_identifiers_and_types(self):
        cases = [
            (
                {"course_id": "invalid"},
                "Select a valid course and semester.",
            ),
            (
                {"semester_id": ""},
                "Select a valid course and semester.",
            ),
            (
                {"input_type": "UNKNOWN"},
                "Select a valid grade input type.",
            ),
            (
                {"course_id": "11"},
                "The selected course does not exist or is inactive.",
            ),
            (
                {"course_id": "999"},
                "The selected course does not exist or is inactive.",
            ),
            (
                {"semester_id": "999"},
                "The selected semester does not exist.",
            ),
        ]

        for overrides, expected_error in cases:
            with self.subTest(overrides=overrides):
                data, error = self.service.validate_entry_form(
                    self.db,
                    self.entry_form(**overrides),
                )

                self.assertIsNone(data)
                self.assertEqual(error, expected_error)

    def test_valid_letter_grade_entry_form(self):
        data, error = self.service.validate_entry_form(
            self.db,
            self.entry_form(
                input_type="LETTER",
                grade_scale_id="2",
            ),
        )

        self.assertIsNone(error)
        self.assertEqual(data.input_type, "LETTER")
        self.assertIsNone(data.numeric_score)
        self.assertEqual(data.grade_scale_id, 2)

    def test_letter_grade_validation_errors(self):
        cases = [
            (
                {"grade_scale_id": ""},
                "Select a valid letter grade.",
            ),
            (
                {"grade_scale_id": "invalid"},
                "Select a valid letter grade.",
            ),
            (
                {"grade_scale_id": "999"},
                "The selected grade is not configured.",
            ),
        ]

        for overrides, expected_error in cases:
            with self.subTest(overrides=overrides):
                data, error = self.service.validate_entry_form(
                    self.db,
                    self.entry_form(
                        input_type="LETTER",
                        **overrides,
                    ),
                )

                self.assertIsNone(data)
                self.assertEqual(error, expected_error)

    # --------------------------------------------------------
    # Entry save and remove workflows
    # --------------------------------------------------------

    def test_save_numeric_entry_and_update_it(self):
        form, error = self.service.validate_entry_form(
            self.db,
            self.entry_form(),
        )

        self.assertIsNone(error)

        operation, course_code = self.service.save_entry(
            self.db,
            1,
            form,
        )

        self.assertEqual(operation, "saved")
        self.assertEqual(course_code, "CS101")

        updated_form, error = self.service.validate_entry_form(
            self.db,
            self.entry_form(numeric_score="92.50"),
        )

        self.assertIsNone(error)

        operation, course_code = self.service.save_entry(
            self.db,
            1,
            updated_form,
        )

        self.assertEqual(operation, "updated")
        self.assertEqual(course_code, "CS101")

        entries = self.repository.list_student_entries(
            self.db,
            1,
        )

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].numeric_score, 92.5)
        self.assertEqual(entries[0].letter_grade, "A")

    def test_remove_form_and_ownership(self):
        remove_data, error = self.service.validate_remove_form(
            {
                "course_id": "invalid",
                "semester_id": "1",
            }
        )

        self.assertIsNone(remove_data)
        self.assertEqual(error, "Invalid GPA entry selection.")

        form, error = self.service.validate_entry_form(
            self.db,
            self.entry_form(),
        )

        self.assertIsNone(error)

        self.service.save_entry(
            self.db,
            1,
            form,
        )

        remove_data, error = self.service.validate_remove_form(
            {
                "course_id": "10",
                "semester_id": "1",
            }
        )

        self.assertIsNone(error)

        # Student 2 cannot remove Student 1's entry.
        removed = self.service.remove_entry(
            self.db,
            2,
            remove_data,
        )

        self.assertFalse(removed)

        self.assertIsNotNone(
            self.repository.get_latest_entry(
                self.db,
                1,
                10,
                1,
            )
        )

        removed = self.service.remove_entry(
            self.db,
            1,
            remove_data,
        )

        self.assertTrue(removed)

    # --------------------------------------------------------
    # Grade Scale validation
    # --------------------------------------------------------

    def valid_scale_form(self, **overrides):
        data = {
            "letter_grade": "B+",
            "min_score": "80",
            "max_score": "84.99",
            "grade_points": "3.30",
        }
        data.update(overrides)
        return data

    def test_valid_grade_scale_form_normalization(self):
        scale, error = self.service.validate_grade_scale_form(
            self.valid_scale_form(letter_grade="  b+  ")
        )

        self.assertIsNone(error)
        self.assertIsInstance(scale, GPAScale)
        self.assertEqual(scale.letter_grade, "B+")
        self.assertEqual(scale.min_score, 80)
        self.assertEqual(scale.max_score, 84.99)
        self.assertEqual(scale.grade_points, 3.3)

    def test_grade_scale_validation_errors(self):
        cases = [
            (
                {"letter_grade": ""},
                "All GPA scale fields are required.",
            ),
            (
                {"letter_grade": "ABCDEFGHIJK"},
                "Letter grade cannot exceed 10 characters.",
            ),
            (
                {"min_score": "abc"},
                "Enter valid numeric values.",
            ),
            (
                {"grade_points": "nan"},
                "All numeric values must be finite.",
            ),
            (
                {"min_score": "-1"},
                "Score ranges must be between 0 and 100.",
            ),
            (
                {"max_score": "101"},
                "Score ranges must be between 0 and 100.",
            ),
            (
                {"min_score": "90", "max_score": "80"},
                "Maximum score must be greater than or equal to minimum score.",
            ),
            (
                {"grade_points": "-0.1"},
                "Grade points cannot be negative.",
            ),
        ]

        for overrides, expected_error in cases:
            with self.subTest(overrides=overrides):
                scale, error = self.service.validate_grade_scale_form(
                    self.valid_scale_form(**overrides)
                )

                self.assertIsNone(scale)
                self.assertEqual(error, expected_error)

    # --------------------------------------------------------
    # Administrator workflows
    # --------------------------------------------------------

    def test_grade_scale_management_and_operations(self):
        scales = self.service.get_grade_scale_management(
            self.db
        )

        self.assertEqual(len(scales), 3)
        self.assertTrue(
            all(scale.usage_count == 0 for scale in scales)
        )

        new_scale, error = self.service.validate_grade_scale_form(
            self.valid_scale_form()
        )

        self.assertIsNone(error)

        status, conflict = self.service.create_grade_scale(
            self.db,
            new_scale,
        )

        self.assertEqual(status, "created")
        self.assertIsNone(conflict)

        created = next(
            scale
            for scale in self.service.get_grade_scale_management(
                self.db
            )
            if scale.letter_grade == "B+"
        )

        updated_scale, error = self.service.validate_grade_scale_form(
            self.valid_scale_form(grade_points="3.25")
        )

        self.assertIsNone(error)

        status, previous_letter = self.service.update_grade_scale(
            self.db,
            created.grade_scale_id,
            updated_scale,
        )

        self.assertEqual(status, "updated")
        self.assertEqual(previous_letter, "B+")

        status, letter, usage = self.service.delete_grade_scale(
            self.db,
            created.grade_scale_id,
        )

        self.assertEqual(status, "deleted")
        self.assertEqual(letter, "B+")
        self.assertEqual(usage, 0)

    def test_demo_scale_loading(self):
        self.assertFalse(
            self.service.load_demo_scale(self.db)
        )

        self.db.execute("DELETE FROM GPA_SCALE")
        self.db.commit()

        self.assertTrue(
            self.service.load_demo_scale(self.db)
        )

        scales = self.repository.list_grade_scales(self.db)

        self.assertEqual(len(scales), 9)


if __name__ == "__main__":
    unittest.main()
