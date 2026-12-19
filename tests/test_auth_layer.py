import sqlite3
import unittest

from app.repositories.user_repository import UserRepository
from app.services.auth_service import (
    AuthService,
    DuplicateEmailError,
    DuplicateStudentNumberError,
)


class AuthServiceTests(unittest.TestCase):

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")

        self.db.executescript(
            """
            CREATE TABLE USER (
                user_id INTEGER PRIMARY KEY,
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
                academic_level INTEGER NOT NULL,
                FOREIGN KEY (user_id)
                    REFERENCES USER(user_id)
            );
            """
        )

        self.repository = UserRepository()
        self.service = AuthService(self.repository)

    def tearDown(self):
        self.db.close()

    def register(self, email="student@example.com",
                 student_number="STU-001"):
        return self.service.register_student(
            self.db,
            full_name="Test Student",
            email=email,
            password="StrongPass123",
            student_number=student_number,
            program="Data Science",
            academic_level=1,
        )

    def test_registration_and_valid_login(self):
        user_id = self.register()

        user = self.service.authenticate(
            self.db,
            "STUDENT@example.com",
            "StrongPass123",
        )

        self.assertEqual(user.user_id, user_id)
        self.assertEqual(user.role, "STUDENT")
        self.assertTrue(user.is_active)

        profile = self.db.execute(
            """
            SELECT student_number
            FROM STUDENT_PROFILE
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()

        self.assertEqual(profile["student_number"], "STU-001")

    def test_wrong_password_is_rejected(self):
        self.register()

        user = self.service.authenticate(
            self.db,
            "student@example.com",
            "WrongPassword",
        )

        self.assertIsNone(user)

    def test_inactive_account_is_rejected(self):
        user_id = self.register()

        self.db.execute(
            "UPDATE USER SET is_active = 0 WHERE user_id = ?",
            (user_id,),
        )
        self.db.commit()

        user = self.service.authenticate(
            self.db,
            "student@example.com",
            "StrongPass123",
        )

        self.assertIsNone(user)

    def test_duplicate_email_is_rejected(self):
        self.register()

        with self.assertRaises(DuplicateEmailError):
            self.register(
                email="student@example.com",
                student_number="STU-002",
            )

    def test_duplicate_student_number_is_rejected(self):
        self.register()

        with self.assertRaises(DuplicateStudentNumberError):
            self.register(
                email="another@example.com",
                student_number="STU-001",
            )


if __name__ == "__main__":
    unittest.main()
