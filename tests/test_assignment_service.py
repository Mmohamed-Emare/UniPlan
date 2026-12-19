from datetime import datetime
from io import BytesIO
from pathlib import Path
import tempfile
import unittest

from app.repositories.assignment_repository import AssignmentRepository
from app.services.assignment_service import AssignmentService
from tests.assignment_test_support import create_assignment_db


class FailingSubmissionRepository(AssignmentRepository):

    def insert_submission(self, *args, **kwargs):
        raise RuntimeError("Simulated submission persistence failure.")


class AssignmentServiceTests(unittest.TestCase):

    def setUp(self):
        self.db = create_assignment_db()
        self.repository = AssignmentRepository()
        self.service = AssignmentService(self.repository)
        self.temp_dir = tempfile.TemporaryDirectory(
            prefix="uniplan_assignment_service_"
        )
        self.storage_directory = Path(self.temp_dir.name)

    def tearDown(self):
        self.db.close()
        self.temp_dir.cleanup()

    @staticmethod
    def _assignment_form(**overrides):
        form = {
            "course_id": "10",
            "semester_id": "1",
            "title": "New AI Assignment",
            "description": "Complete the practical work.",
            "due_at": "2099-12-31T23:59",
            "allowed_extensions": ".PDF, docx",
            "max_file_size_mb": "5",
        }
        form.update(overrides)
        return form

    @staticmethod
    def _admin_assignment_form(**overrides):
        form = {
            "section_id": "101",
            "user_id": "8",
            "staff_role": "INSTRUCTOR",
            "is_primary": "1",
        }
        form.update(overrides)
        return form

    # --------------------------------------------------------
    # Shared validation
    # --------------------------------------------------------

    def test_allowed_extensions_are_normalized_and_deduplicated(self):
        result = self.service._allowed_extensions(
            ".PDF, pdf, docx, invalid-extension, , ZIP"
        )

        self.assertEqual(result, {"pdf", "docx", "zip"})

    def test_optional_integer_returns_none_for_invalid_values(self):
        self.assertEqual(
            self.service._optional_int("12"),
            12,
        )
        self.assertIsNone(
            self.service._optional_int("not-a-number")
        )
        self.assertIsNone(
            self.service._optional_int(None)
        )

    # --------------------------------------------------------
    # Student workspace
    # --------------------------------------------------------

    def test_student_assignment_list_is_scoped_to_plan(self):
        assignments = self.service.get_student_assignments(
            self.db,
            1,
        )

        self.assertEqual(
            {item.assignment_id for item in assignments},
            {500, 503, 504, 505},
        )

    def test_student_assignment_details_include_submission_history(self):
        details = self.service.get_student_assignment_details(
            self.db,
            1,
            500,
        )

        self.assertIsNotNone(details)
        self.assertEqual(details.assignment.title, "AI Assignment")
        self.assertEqual(
            [item.version_number for item in details.submissions],
            [2, 1],
        )

    def test_student_cannot_open_assignment_outside_plan(self):
        details = self.service.get_student_assignment_details(
            self.db,
            1,
            501,
        )

        self.assertIsNone(details)

    # --------------------------------------------------------
    # Student submissions
    # --------------------------------------------------------

    def test_submit_creates_file_record_version_and_receipt(self):
        result = self.service.submit_assignment(
            self.db,
            student_id=1,
            assignment_id=500,
            uploaded_stream=BytesIO(b"PDF test content"),
            original_filename="final-work.pdf",
            storage_directory=self.storage_directory,
        )

        self.assertEqual(result.status, "submitted")
        self.assertEqual(result.version_number, 3)
        self.assertTrue(result.receipt_code.startswith("UP-"))

        submissions = self.repository.list_student_submissions(
            self.db,
            500,
            1,
        )

        self.assertEqual(submissions[0].version_number, 3)
        self.assertEqual(
            submissions[0].original_file_name,
            "final-work.pdf",
        )
        self.assertEqual(
            submissions[0].receipt_code,
            result.receipt_code,
        )

        stored_files = list(self.storage_directory.iterdir())
        self.assertEqual(len(stored_files), 1)
        self.assertEqual(
            stored_files[0].read_bytes(),
            b"PDF test content",
        )

    def test_submission_creates_next_version_independently_per_student(self):
        result = self.service.submit_assignment(
            self.db,
            student_id=5,
            assignment_id=501,
            uploaded_stream=BytesIO(b"student two work"),
            original_filename="student-two.pdf",
            storage_directory=self.storage_directory,
        )

        self.assertEqual(result.status, "submitted")
        self.assertEqual(result.version_number, 1)

    def test_submission_rejects_assignment_outside_student_plan(self):
        result = self.service.submit_assignment(
            self.db,
            student_id=1,
            assignment_id=501,
            uploaded_stream=BytesIO(b"content"),
            original_filename="work.pdf",
            storage_directory=self.storage_directory,
        )

        self.assertEqual(result.status, "not_found")
        self.assertEqual(list(self.storage_directory.iterdir()), [])

    def test_submission_rejects_expired_deadline(self):
        result = self.service.submit_assignment(
            self.db,
            student_id=1,
            assignment_id=503,
            uploaded_stream=BytesIO(b"content"),
            original_filename="work.pdf",
            storage_directory=self.storage_directory,
        )

        self.assertEqual(result.status, "deadline_passed")
        self.assertEqual(list(self.storage_directory.iterdir()), [])

    def test_submission_rejects_invalid_deadline(self):
        result = self.service.submit_assignment(
            self.db,
            student_id=1,
            assignment_id=504,
            uploaded_stream=BytesIO(b"content"),
            original_filename="work.pdf",
            storage_directory=self.storage_directory,
        )

        self.assertEqual(result.status, "invalid_deadline")

    def test_submission_rejects_missing_file(self):
        result = self.service.submit_assignment(
            self.db,
            student_id=1,
            assignment_id=500,
            uploaded_stream=None,
            original_filename=None,
            storage_directory=self.storage_directory,
        )

        self.assertEqual(result.status, "missing_file")

    def test_submission_rejects_invalid_filename(self):
        result = self.service.submit_assignment(
            self.db,
            student_id=1,
            assignment_id=500,
            uploaded_stream=BytesIO(b"content"),
            original_filename="///",
            storage_directory=self.storage_directory,
        )

        self.assertEqual(result.status, "invalid_filename")

    def test_submission_rejects_disallowed_extension(self):
        result = self.service.submit_assignment(
            self.db,
            student_id=1,
            assignment_id=500,
            uploaded_stream=BytesIO(b"content"),
            original_filename="malware.exe",
            storage_directory=self.storage_directory,
        )

        self.assertEqual(result.status, "invalid_extension")

    def test_submission_rejects_empty_file(self):
        result = self.service.submit_assignment(
            self.db,
            student_id=1,
            assignment_id=500,
            uploaded_stream=BytesIO(b""),
            original_filename="empty.pdf",
            storage_directory=self.storage_directory,
        )

        self.assertEqual(result.status, "empty_file")

    def test_submission_rejects_file_above_size_limit(self):
        result = self.service.submit_assignment(
            self.db,
            student_id=1,
            assignment_id=505,
            uploaded_stream=BytesIO(b"x" * (1024 * 1024 + 1)),
            original_filename="large.pdf",
            storage_directory=self.storage_directory,
        )

        self.assertEqual(result.status, "file_too_large")
        self.assertEqual(list(self.storage_directory.iterdir()), [])

    def test_submission_removes_file_and_rolls_back_on_persistence_error(self):
        failing_service = AssignmentService(
            FailingSubmissionRepository()
        )

        with self.assertLogs(
            "app.services.assignment_service",
            level="ERROR",
        ):
            result = failing_service.submit_assignment(
                self.db,
                student_id=1,
                assignment_id=500,
                uploaded_stream=BytesIO(b"content"),
                original_filename="work.pdf",
                storage_directory=self.storage_directory,
            )

        self.assertEqual(result.status, "unexpected_error")
        self.assertEqual(list(self.storage_directory.iterdir()), [])

        latest_version = self.repository.get_latest_submission_version(
            self.db,
            500,
            1,
        )
        self.assertEqual(latest_version, 2)

    # --------------------------------------------------------
    # Staff workspace
    # --------------------------------------------------------

    def test_staff_dashboard_contains_assigned_sections_and_assignments(self):
        data = self.service.get_staff_dashboard(
            self.db,
            2,
        )

        self.assertEqual(
            {item.section_id for item in data.assigned_sections},
            {100, 101, 102},
        )
        self.assertIn(
            500,
            {item.assignment_id for item in data.assignments},
        )

    def test_staff_dashboard_does_not_expose_unassigned_course(self):
        data = self.service.get_staff_dashboard(
            self.db,
            6,
        )

        self.assertEqual(data.assigned_sections, [])
        self.assertEqual(data.assignments, [])

    def test_staff_can_create_assignment_for_assigned_course(self):
        result = self.service.create_assignment(
            self.db,
            2,
            self._assignment_form(
                course_id="11",
                semester_id="1",
            ),
        )

        self.assertEqual(result.status, "created")

        row = self.db.execute("""
            SELECT
                course_id,
                semester_id,
                created_by_user_id,
                title,
                description,
                allowed_extensions,
                max_file_size_mb
            FROM ASSIGNMENT
            WHERE title = 'New AI Assignment'
            ORDER BY assignment_id DESC
            LIMIT 1
        """).fetchone()

        self.assertIsNotNone(row)
        self.assertEqual(row["course_id"], 11)
        self.assertEqual(row["created_by_user_id"], 2)
        self.assertEqual(row["allowed_extensions"], "docx,pdf")

    def test_staff_cannot_create_assignment_for_unassigned_course(self):
        result = self.service.create_assignment(
            self.db,
            6,
            self._assignment_form(),
        )

        self.assertEqual(result.status, "forbidden")

        count = self.db.execute("""
            SELECT COUNT(*) AS total
            FROM ASSIGNMENT
            WHERE title = 'New AI Assignment'
        """).fetchone()["total"]

        self.assertEqual(count, 0)

    def test_staff_assignment_creation_rejects_invalid_selection(self):
        result = self.service.create_assignment(
            self.db,
            2,
            self._assignment_form(course_id="invalid"),
        )

        self.assertEqual(result.status, "invalid_selection")

    def test_staff_assignment_creation_rejects_invalid_title(self):
        result = self.service.create_assignment(
            self.db,
            2,
            self._assignment_form(title=" "),
        )

        self.assertEqual(result.status, "invalid_title")

        result = self.service.create_assignment(
            self.db,
            2,
            self._assignment_form(title="T" * 161),
        )

        self.assertEqual(result.status, "invalid_title")

    def test_staff_assignment_creation_rejects_long_description(self):
        result = self.service.create_assignment(
            self.db,
            2,
            self._assignment_form(description="D" * 5001),
        )

        self.assertEqual(result.status, "description_too_long")

    def test_staff_assignment_creation_rejects_invalid_file_size(self):
        result = self.service.create_assignment(
            self.db,
            2,
            self._assignment_form(max_file_size_mb="0"),
        )

        self.assertEqual(result.status, "invalid_file_size")

        result = self.service.create_assignment(
            self.db,
            2,
            self._assignment_form(max_file_size_mb="51"),
        )

        self.assertEqual(result.status, "invalid_file_size")

    def test_staff_assignment_creation_rejects_invalid_extensions(self):
        result = self.service.create_assignment(
            self.db,
            2,
            self._assignment_form(
                allowed_extensions="invalid-extension, !!!"
            ),
        )

        self.assertEqual(result.status, "invalid_extensions")

    def test_staff_assignment_creation_rejects_past_deadline(self):
        result = self.service.create_assignment(
            self.db,
            2,
            self._assignment_form(
                due_at="2000-01-01T00:00",
            ),
        )

        self.assertEqual(result.status, "invalid_due_date")

    def test_staff_assignment_details_require_assignment_access(self):
        details = self.service.get_staff_assignment_details(
            self.db,
            2,
            500,
        )

        denied = self.service.get_staff_assignment_details(
            self.db,
            6,
            500,
        )

        self.assertIsNotNone(details)
        self.assertEqual(len(details.submissions), 3)
        self.assertIsNone(denied)

    def test_staff_submission_download_requires_assignment_access(self):
        allowed = self.service.get_submission_download(
            self.db,
            2,
            700,
        )

        denied = self.service.get_submission_download(
            self.db,
            6,
            700,
        )

        self.assertIsNotNone(allowed)
        self.assertEqual(
            allowed.original_file_name,
            "work-v1.pdf",
        )
        self.assertIsNone(denied)

    # --------------------------------------------------------
    # Admin staff assignment workspace
    # --------------------------------------------------------

    def test_admin_page_uses_current_semester_by_default(self):
        page = self.service.get_admin_assignments_page(
            self.db,
            {},
        )

        self.assertEqual(page.selected_semester_id, 1)
        self.assertIsNone(page.selected_course_id)
        self.assertEqual(page.role_filter, "ALL")
        self.assertGreaterEqual(len(page.semesters), 2)
        self.assertEqual(len(page.staff_users), 4)

    def test_admin_page_filters_course_and_role(self):
        page = self.service.get_admin_assignments_page(
            self.db,
            {
                "semester_id": "1",
                "course_id": "10",
                "role": "TA",
            },
        )

        self.assertEqual(page.selected_semester_id, 1)
        self.assertEqual(page.selected_course_id, 10)
        self.assertEqual(page.role_filter, "TA")
        self.assertEqual(len(page.sections), 1)
        self.assertEqual(len(page.assignments), 1)
        self.assertEqual(
            page.assignments[0].staff_role,
            "TA",
        )

    def test_admin_page_normalizes_invalid_filters(self):
        page = self.service.get_admin_assignments_page(
            self.db,
            {
                "semester_id": "999",
                "course_id": "999",
                "role": "INVALID",
            },
        )

        self.assertEqual(page.selected_semester_id, 1)
        self.assertIsNone(page.selected_course_id)
        self.assertEqual(page.role_filter, "ALL")

    def test_admin_can_assign_primary_instructor(self):
        result = self.service.create_staff_assignment(
            self.db,
            self._admin_assignment_form(),
        )

        self.assertEqual(result.status, "created")
        self.assertEqual(result.context.section_id, 101)
        self.assertEqual(result.staff_name, "Instructor Two")

        self.assertTrue(
            self.repository.primary_instructor_exists(
                self.db,
                101,
            )
        )

    def test_admin_cannot_create_duplicate_staff_assignment(self):
        result = self.service.create_staff_assignment(
            self.db,
            self._admin_assignment_form(
                section_id="100",
                user_id="2",
                staff_role="TA",
                is_primary="0",
            ),
        )

        self.assertEqual(result.status, "duplicate")
        self.assertEqual(result.context.section_id, 100)

    def test_admin_cannot_create_second_primary_instructor(self):
        result = self.service.create_staff_assignment(
            self.db,
            self._admin_assignment_form(
                section_id="100",
            ),
        )

        self.assertEqual(result.status, "primary_exists")

    def test_admin_primary_role_must_be_instructor(self):
        result = self.service.create_staff_assignment(
            self.db,
            self._admin_assignment_form(
                user_id="2",
                staff_role="TA",
            ),
        )

        self.assertEqual(
            result.status,
            "primary_must_be_instructor",
        )

    def test_admin_rejects_invalid_staff_account(self):
        result = self.service.create_staff_assignment(
            self.db,
            self._admin_assignment_form(
                user_id="7",
            ),
        )

        self.assertEqual(result.status, "invalid_staff")

    def test_admin_rejects_staff_role_mismatch(self):
        result = self.service.create_staff_assignment(
            self.db,
            self._admin_assignment_form(
                user_id="2",
            ),
        )

        self.assertEqual(result.status, "role_mismatch")

    def test_admin_rejects_inactive_section(self):
        result = self.service.create_staff_assignment(
            self.db,
            self._admin_assignment_form(
                section_id="103",
            ),
        )

        self.assertEqual(result.status, "invalid_section")

    def test_admin_rejects_missing_section_or_user(self):
        result = self.service.create_staff_assignment(
            self.db,
            self._admin_assignment_form(section_id="invalid"),
        )

        self.assertEqual(result.status, "invalid_selection")

    def test_admin_removes_staff_assignment_and_returns_context(self):
        result = self.service.remove_staff_assignment(
            self.db,
            1,
        )

        self.assertEqual(result.status, "removed")
        self.assertEqual(result.staff_name, "TA One")
        self.assertEqual(result.course_code, "AI-101")
        self.assertEqual(result.section_code, "LEC-01")
        self.assertEqual(result.context.semester_id, 1)

        self.assertFalse(
            self.repository.staff_assignment_exists(
                self.db,
                100,
                2,
                "TA",
            )
        )

    def test_admin_remove_returns_not_found_for_unknown_assignment(self):
        result = self.service.remove_staff_assignment(
            self.db,
            999999,
        )

        self.assertEqual(result.status, "not_found")


if __name__ == "__main__":
    unittest.main()
