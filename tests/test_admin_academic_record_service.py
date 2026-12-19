from datetime import datetime, timedelta, timezone
import unittest

from academic_record_test_support import create_academic_record_db
from app.repositories.academic_record_repository import (
    AcademicRecordRepository,
)
from app.services.academic_record_service import AcademicRecordService


class AcademicRecordServiceTests(unittest.TestCase):

    def setUp(self):
        self.db = create_academic_record_db()
        self.repository = AcademicRecordRepository()
        self.service = AcademicRecordService(self.repository)

    def tearDown(self):
        self.db.close()

    def create_record(
        self,
        *,
        student_id="2",
        course_id="10",
        semester_id="20",
        status="PASSED",
        completed_at="2020-01-01",
    ):
        return self.service.create_academic_record(
            self.db,
            student_id=student_id,
            course_id=course_id,
            semester_id=semester_id,
            completion_status=status,
            completed_date_value=completed_at,
        )

    def test_page_filters_records_and_preserves_selection(self):
        page = self.service.get_records_page(
            self.db,
            {
                "student_id": "2",
                "course_id": "10",
                "semester_id": "20",
                "status": "failed",
                "q": "ST-001",
            },
        )

        self.assertEqual(page.selected_student_id, 2)
        self.assertEqual(page.selected_course_id, 10)
        self.assertEqual(page.selected_semester_id, 20)
        self.assertEqual(page.status_filter, "FAILED")
        self.assertEqual(page.search_query, "ST-001")
        self.assertEqual(len(page.records), 1)
        self.assertEqual(
            page.records[0]["completion_status"],
            "FAILED",
        )
        self.assertEqual(page.record_stats, {
            "total": 1,
            "passed": 0,
            "failed": 1,
        })

    def test_page_resets_invalid_filters(self):
        page = self.service.get_records_page(
            self.db,
            {
                "student_id": "999999",
                "course_id": "invalid",
                "semester_id": "-999",
                "status": "UNKNOWN",
                "q": "  ",
            },
        )

        self.assertIsNone(page.selected_student_id)
        self.assertIsNone(page.selected_course_id)
        self.assertIsNone(page.selected_semester_id)
        self.assertEqual(page.status_filter, "ALL")
        self.assertEqual(page.search_query, "")
        self.assertEqual(len(page.records), 1)

    def test_page_limits_search_query_to_100_characters(self):
        page = self.service.get_records_page(
            self.db,
            {"q": "x" * 120},
        )

        self.assertEqual(len(page.search_query), 100)
        self.assertEqual(page.records, [])

    def test_page_lists_students_courses_and_semesters(self):
        page = self.service.get_records_page(self.db, {})

        self.assertEqual(len(page.students), 1)
        self.assertEqual(page.students[0]["student_number"], "ST-001")
        self.assertEqual(len(page.courses), 2)
        self.assertEqual(len(page.semesters), 2)
        self.assertTrue(page.today_utc)

    def test_create_passed_record_and_prerequisite_becomes_satisfied(self):
        result = self.create_record(status="PASSED")

        self.assertEqual(result.status, "created")
        self.assertEqual(result.completion_status, "PASSED")
        self.assertEqual(result.student_name, "Student One")
        self.assertEqual(result.course_code, "CS101")
        self.assertIsNotNone(result.completion_id)

        passed = self.db.execute(
            """
            SELECT 1
            FROM STUDENT_COMPLETED_COURSE
            WHERE student_id = 2
              AND course_id = 10
              AND completion_status = 'PASSED'
            LIMIT 1
            """
        ).fetchone()

        self.assertIsNotNone(passed)

    def test_failed_record_does_not_satisfy_prerequisite(self):
        result = self.create_record(status="FAILED")

        self.assertEqual(result.status, "created")

        passed = self.db.execute(
            """
            SELECT 1
            FROM STUDENT_COMPLETED_COURSE
            WHERE student_id = 2
              AND course_id = 10
              AND completion_status = 'PASSED'
            LIMIT 1
            """
        ).fetchone()

        self.assertIsNone(passed)

    def test_created_timestamp_preserves_selected_date_in_utc(self):
        result = self.create_record(
            status="PASSED",
            completed_at="2020-05-17",
        )

        self.assertEqual(result.status, "created")

        row = self.db.execute(
            """
            SELECT completed_at
            FROM STUDENT_COMPLETED_COURSE
            WHERE completion_id = ?
            """,
            (result.completion_id,),
        ).fetchone()

        self.assertEqual(
            row["completed_at"],
            "2020-05-17T00:00:00+00:00",
        )

    def test_create_record_rejects_missing_or_invalid_identifiers(self):
        result = self.create_record(student_id="not-an-id")

        self.assertEqual(result.status, "invalid_selection")
        self.assertFalse(self.db.in_transaction)

    def test_create_record_rejects_invalid_status(self):
        result = self.create_record(status="COMPLETED")

        self.assertEqual(result.status, "invalid_status")

    def test_create_record_rejects_invalid_date(self):
        result = self.create_record(completed_at="not-a-date")

        self.assertEqual(result.status, "invalid_date")

    def test_create_record_rejects_future_date(self):
        future_date = (
            datetime.now(timezone.utc).date()
            + timedelta(days=1)
        ).isoformat()

        result = self.create_record(completed_at=future_date)

        self.assertEqual(result.status, "future_date")

    def test_create_record_requires_student_role_and_profile(self):
        result = self.create_record(student_id="1")

        self.assertEqual(result.status, "invalid_student")
        self.assertFalse(self.db.in_transaction)

    def test_create_record_rejects_missing_course(self):
        result = self.create_record(course_id="999999")

        self.assertEqual(result.status, "invalid_course")
        self.assertFalse(self.db.in_transaction)

    def test_create_record_rejects_missing_semester(self):
        result = self.create_record(semester_id="999999")

        self.assertEqual(result.status, "invalid_semester")
        self.assertFalse(self.db.in_transaction)

    def test_integrity_error_rolls_back_the_transaction(self):
        self.db.execute("""
            CREATE TRIGGER reject_academic_record
            BEFORE INSERT ON STUDENT_COMPLETED_COURSE
            BEGIN
                SELECT RAISE(ABORT, 'test rejection');
            END
        """)
        self.db.commit()

        result = self.create_record(status="PASSED")

        self.assertEqual(result.status, "integrity_error")
        self.assertFalse(self.db.in_transaction)

        count = self.db.execute(
            "SELECT COUNT(*) AS total FROM STUDENT_COMPLETED_COURSE"
        ).fetchone()["total"]

        self.assertEqual(count, 1)


if __name__ == "__main__":
    unittest.main()
