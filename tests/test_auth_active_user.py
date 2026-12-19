import unittest

from app.models.user import User
from app.services.auth_service import AuthService


class FakeUserRepository:
    def __init__(self, users=None):
        self.users = users or {}
        self.lookups = []

    def get_by_id(self, db, user_id):
        self.lookups.append(user_id)
        return self.users.get(user_id)


class AuthActiveUserTests(unittest.TestCase):

    def make_user(self, is_active=True):
        return User(
            user_id=7,
            email="student@example.com",
            password_hash="test-hash",
            full_name="Test Student",
            role="STUDENT",
            is_active=is_active,
            created_at="2026-12-10T12:00:00+00:00",
        )

    def test_returns_active_user(self):
        expected_user = self.make_user(is_active=True)
        repository = FakeUserRepository({7: expected_user})
        service = AuthService(repository)

        result = service.get_active_user(object(), 7)

        self.assertEqual(result, expected_user)
        self.assertEqual(repository.lookups, [7])

    def test_rejects_inactive_user(self):
        inactive_user = self.make_user(is_active=False)
        repository = FakeUserRepository({7: inactive_user})
        service = AuthService(repository)

        result = service.get_active_user(object(), 7)

        self.assertIsNone(result)

    def test_rejects_missing_user(self):
        repository = FakeUserRepository()
        service = AuthService(repository)

        result = service.get_active_user(object(), 7)

        self.assertIsNone(result)

    def test_rejects_invalid_user_id_without_database_lookup(self):
        repository = FakeUserRepository()
        service = AuthService(repository)

        for invalid_id in (None, "", "not-an-id", 0, -1):
            with self.subTest(user_id=invalid_id):
                result = service.get_active_user(
                    object(),
                    invalid_id,
                )
                self.assertIsNone(result)

        self.assertEqual(repository.lookups, [])


if __name__ == "__main__":
    unittest.main()
