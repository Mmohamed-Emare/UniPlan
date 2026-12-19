import unittest

from semester_test_support import create_semester_db
from app.repositories.semester_repository import SemesterRepository
from app.services.semester_service import SemesterService


class SemesterServiceTests(unittest.TestCase):

    def setUp(self):
        self.db = create_semester_db()
        self.repository = SemesterRepository()
        self.service = SemesterService(self.repository)

    def tearDown(self):
        self.db.close()

    @staticmethod
    def valid_form(**overrides):
        values = {
            "code": "NEW-SEMESTER",
            "name": "New Semester",
            "start_date": "2028-01-01",
            "end_date": "2028-05-30",
        }
        values.update(overrides)
        return values

    def test_page_lists_semesters_in_descending_start_date_order(self):
        page = self.service.get_semesters(self.db)

        self.assertEqual(
            [row["code"] for row in page.semesters],
            [
                "SPRING-2027",
                "FALL-2026",
                "SPRING-2026",
            ],
        )

    def test_create_normalizes_values_and_defaults_to_not_current(self):
        result = self.service.create_semester(
            self.db,
            self.valid_form(
                code="  summer-2028  ",
                name="  Summer 2028  ",
            ),
        )

        self.assertEqual(result.status, "created")

        row = self.db.execute(
            """
            SELECT code, name, start_date, end_date, is_current
            FROM SEMESTER
            WHERE code = 'SUMMER-2028'
            """
        ).fetchone()

        self.assertIsNotNone(row)
        self.assertEqual(row["name"], "Summer 2028")
        self.assertEqual(row["is_current"], 0)

    def test_create_rejects_missing_required_fields(self):
        result = self.service.create_semester(
            self.db,
            {"code": "", "name": "", "start_date": "", "end_date": ""},
        )

        self.assertEqual(result.status, "invalid")
        self.assertEqual(
            result.message,
            "All semester fields are required.",
        )

    def test_create_rejects_long_code_or_name(self):
        result = self.service.create_semester(
            self.db,
            self.valid_form(code="X" * 31),
        )

        self.assertEqual(result.status, "invalid")
        self.assertEqual(
            result.message,
            "Semester code or name is too long.",
        )

    def test_create_rejects_invalid_dates(self):
        result = self.service.create_semester(
            self.db,
            self.valid_form(start_date="not-a-date"),
        )

        self.assertEqual(result.status, "invalid")
        self.assertEqual(
            result.message,
            "Enter valid semester dates.",
        )

    def test_create_rejects_end_date_before_or_equal_to_start_date(self):
        result = self.service.create_semester(
            self.db,
            self.valid_form(
                start_date="2028-05-30",
                end_date="2028-05-30",
            ),
        )

        self.assertEqual(result.status, "invalid")
        self.assertEqual(
            result.message,
            "The semester end date must be after its start date.",
        )

    def test_create_rejects_duplicate_code(self):
        result = self.service.create_semester(
            self.db,
            self.valid_form(code="fall-2026"),
        )

        self.assertEqual(result.status, "error")
        self.assertEqual(
            result.message,
            "The semester could not be created. Its code may already exist.",
        )

        count = self.db.execute(
            "SELECT COUNT(*) AS total FROM SEMESTER"
        ).fetchone()["total"]

        self.assertEqual(count, 3)

    def test_update_changes_semester_details(self):
        result = self.service.update_semester(
            self.db,
            1,
            self.valid_form(
                code="SPRING-UPDATED",
                name="Updated Spring",
            ),
        )

        self.assertEqual(result.status, "updated")

        row = self.db.execute(
            """
            SELECT code, name, is_current
            FROM SEMESTER
            WHERE semester_id = 1
            """
        ).fetchone()

        self.assertEqual(row["code"], "SPRING-UPDATED")
        self.assertEqual(row["name"], "Updated Spring")
        self.assertEqual(row["is_current"], 0)

    def test_update_returns_not_found_for_unknown_semester(self):
        result = self.service.update_semester(
            self.db,
            999,
            self.valid_form(),
        )

        self.assertEqual(result.status, "not_found")
        self.assertEqual(
            result.message,
            "The selected semester was not found.",
        )

    def test_update_rejects_duplicate_code(self):
        result = self.service.update_semester(
            self.db,
            1,
            self.valid_form(code="FALL-2026"),
        )

        self.assertEqual(result.status, "error")
        self.assertEqual(
            result.message,
            "The semester update was rejected. Check its code and dates.",
        )

    def test_set_current_semester_keeps_exactly_one_current_record(self):
        result = self.service.set_current_semester(self.db, 1)

        self.assertEqual(result.status, "updated")

        current_rows = self.db.execute(
            """
            SELECT semester_id
            FROM SEMESTER
            WHERE is_current = 1
            """
        ).fetchall()

        self.assertEqual(len(current_rows), 1)
        self.assertEqual(current_rows[0]["semester_id"], 1)

    def test_set_current_semester_returns_not_found_without_changing_selection(self):
        result = self.service.set_current_semester(self.db, 999)

        self.assertEqual(result.status, "not_found")

        current = self.db.execute(
            """
            SELECT semester_id
            FROM SEMESTER
            WHERE is_current = 1
            """
        ).fetchone()

        self.assertEqual(current["semester_id"], 2)


if __name__ == "__main__":
    unittest.main()
