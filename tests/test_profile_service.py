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


if __name__ == "__main__":
    unittest.main()
