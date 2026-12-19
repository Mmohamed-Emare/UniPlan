import sqlite3
import unittest

from app.models.student_profile_details import StudentProfileDetails
from app.repositories.profile_repository import ProfileRepository
from app.services.profile_service import (
    DuplicateProfileEmailError,
    ProfileService,
    ProfileValidationError,
)


class ProfileServiceTests(unittest.TestCase):

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")

        self.db.executescript("""
            CREATE TABLE USER (
                user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                full_name TEXT NOT NULL,
                role TEXT NOT NULL,
                is_active INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE STUDENT_PROFILE (
                user_id INTEGER PRIMARY KEY,
                student_number TEXT NOT NULL UNIQUE,
                program TEXT NOT NULL,
                academic_level INTEGER NOT NULL
                    CHECK (academic_level >= 1),
                FOREIGN KEY (user_id)
                    REFERENCES USER(user_id)
                    ON DELETE CASCADE
            );

            CREATE TABLE STUDENT_PREFERENCE (
                student_id INTEGER PRIMARY KEY,
                preferred_study_start TEXT,
                preferred_study_end TEXT,
                preferred_session_minutes INTEGER NOT NULL DEFAULT 50,
                preferred_break_minutes INTEGER NOT NULL DEFAULT 10,
                max_daily_study_minutes INTEGER NOT NULL DEFAULT 240,
                reminders_enabled INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (student_id) REFERENCES STUDENT_PROFILE(user_id)
                    ON DELETE CASCADE
            );

            CREATE TABLE STUDENT_AVAILABILITY (
                availability_id INTEGER PRIMARY KEY,
                student_id INTEGER NOT NULL,
                day_of_week INTEGER NOT NULL CHECK (day_of_week BETWEEN 0 AND 6),
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                availability_type TEXT NOT NULL DEFAULT 'AVAILABLE',
                notes TEXT,
                FOREIGN KEY (student_id) REFERENCES STUDENT_PROFILE(user_id)
                    ON DELETE CASCADE,
                CHECK (start_time < end_time)
            );

        """)

        cursor = self.db.execute("""
            INSERT INTO USER
                (email, password_hash, full_name, role, is_active, created_at)
            VALUES
                ('student@example.test', 'hash', 'Original Student',
                 'STUDENT', 1, '2026-12-10')
        """)

        self.student_id = cursor.lastrowid

        self.db.execute("""
            INSERT INTO STUDENT_PROFILE
                (user_id, student_number, program, academic_level)
            VALUES (?, 'STUDENT-100', 'Original Program', 1)
        """, (self.student_id,))

        self.db.execute("""
            INSERT INTO USER
                (email, password_hash, full_name, role, is_active, created_at)
            VALUES
                ('admin@example.test', 'hash', 'Test Admin',
                 'ADMIN', 1, '2026-12-10')
        """)

        self.db.commit()

        self.repository = ProfileRepository()
        self.service = ProfileService(self.repository)

    def tearDown(self):
        self.db.close()

    def update_profile(self, **overrides):
        values = {
            "full_name": "Updated Student",
            "email": "student@example.test",
            "program": "Data Science and AI",
            "academic_level": "2",
        }
        values.update(overrides)

        return self.service.update_student_profile(
            self.db,
            user_id=self.student_id,
            **values,
        )

    def test_get_student_profile(self):
        profile = self.service.get_student_profile(
            self.db, self.student_id
        )
        self.assertIsInstance(profile, StudentProfileDetails)
        self.assertEqual(profile.full_name, "Original Student")
        self.assertEqual(profile.student_number, "STUDENT-100")

    def test_valid_update_changes_both_tables(self):
        self.update_profile()

        user = self.db.execute(
            "SELECT full_name FROM USER WHERE user_id = ?",
            (self.student_id,)
        ).fetchone()

        profile = self.db.execute(
            """
            SELECT student_number, program, academic_level
            FROM STUDENT_PROFILE WHERE user_id = ?
            """,
            (self.student_id,)
        ).fetchone()

        self.assertEqual(user["full_name"], "Updated Student")
        self.assertEqual(profile["program"], "Data Science and AI")
        self.assertEqual(profile["academic_level"], 2)
        self.assertEqual(profile["student_number"], "STUDENT-100")

    def test_duplicate_email_is_rejected(self):
        with self.assertRaises(DuplicateProfileEmailError):
            self.update_profile(email="admin@example.test")

    def test_invalid_full_name_is_rejected(self):
        with self.assertRaises(ProfileValidationError):
            self.update_profile(full_name="")

    def test_long_full_name_is_rejected(self):
        with self.assertRaises(ProfileValidationError):
            self.update_profile(full_name="A" * 121)

    def test_invalid_email_is_rejected(self):
        with self.assertRaises(ProfileValidationError):
            self.update_profile(email="invalid-email")

    def test_program_validation(self):
        for program in ("", "A" * 121):
            with self.subTest(program=program):
                with self.assertRaises(ProfileValidationError):
                    self.update_profile(program=program)

    def test_academic_level_validation(self):
        for level in ("", "abc", "0", "-1"):
            with self.subTest(level=level):
                with self.assertRaises(ProfileValidationError):
                    self.update_profile(academic_level=level)


    def test_study_settings_are_saved_and_loaded(self):
        values = {
            "preferred_study_start": "08:00",
            "preferred_study_end": "20:00",
            "preferred_session_minutes": "50",
            "preferred_break_minutes": "10",
            "max_daily_study_minutes": "240",
            "reminders_enabled": 1,
        }

        self.service.save_study_settings(
            self.db,
            self.student_id,
            values=values,
            available_days=[0, 2, 4],
            availability_start="09:00",
            availability_end="14:00",
        )

        settings = self.service.get_study_settings(
            self.db, self.student_id
        )

        self.assertEqual(
            settings["preferences"]["preferred_session_minutes"], 50
        )
        self.assertEqual(settings["available_days"], [0, 2, 4])

    def test_invalid_study_session_duration_is_rejected(self):
        values = {
            "preferred_study_start": "",
            "preferred_study_end": "",
            "preferred_session_minutes": "5",
            "preferred_break_minutes": "10",
            "max_daily_study_minutes": "240",
            "reminders_enabled": 1,
        }

        with self.assertRaises(ProfileValidationError):
            self.service.save_study_settings(
                self.db,
                self.student_id,
                values=values,
                available_days=[],
                availability_start="",
                availability_end="",
            )


if __name__ == "__main__":
    unittest.main()
