import sqlite3
import unittest

from app.repositories.assignment_repository import AssignmentRepository
from tests.assignment_test_support import create_assignment_db


class AssignmentRepositoryTests(unittest.TestCase):

    def setUp(self):
        self.db = create_assignment_db()
        self.repository = AssignmentRepository()

    def tearDown(self):
        self.db.close()

    # --------------------------------------------------------
    # Student queries
    # --------------------------------------------------------

    def test_student_assignments_are_limited_to_plan_courses(self):
        assignments = self.repository.list_student_assignments(
            self.db,
            1,
        )

        self.assertEqual(
            {item.assignment_id for item in assignments},
            {500, 503, 504, 505},
        )

        self.assertTrue(
            all(item.course_code == "AI-101" for item in assignments)
        )

    def test_student_assignment_access_checks_plan_ownership(self):
        accessible = self.repository.get_student_assignment(
            self.db, 1, 500
        )
        inaccessible = self.repository.get_student_assignment(
            self.db, 1, 501
        )
        other_student = self.repository.get_student_assignment(
            self.db, 5, 500
        )

        self.assertIsNotNone(accessible)
        self.assertIsNone(inaccessible)
        self.assertIsNone(other_student)

    def test_student_submission_history_is_scoped_and_ordered(self):
        submissions = self.repository.list_student_submissions(
            self.db,
            500,
            1,
        )

        self.assertEqual(
            [item.version_number for item in submissions],
            [2, 1],
        )
        self.assertEqual(
            submissions[0].original_file_name,
            "work-v2.pdf",
        )

    def test_latest_submission_version_defaults_to_zero(self):
        latest = self.repository.get_latest_submission_version(
            self.db,
            500,
            1,
        )
        other_assignment = self.repository.get_latest_submission_version(
            self.db,
            501,
            1,
        )

        self.assertEqual(latest, 2)
        self.assertEqual(other_assignment, 0)

    def test_insert_submission_persists_new_version(self):
        self.repository.insert_submission(
            self.db,
            assignment_id=500,
            student_id=1,
            version_number=3,
            original_file_name="work-v3.pdf",
            stored_file_name="random-v3.pdf",
            file_extension="pdf",
            file_size_bytes=300,
            receipt_code="UP-TEST-004",
            submitted_at="2026-12-07T10:00:00",
        )
        self.db.commit()

        latest = self.repository.get_latest_submission_version(
            self.db,
            500,
            1,
        )

        self.assertEqual(latest, 3)

    # --------------------------------------------------------
    # Staff queries and access
    # --------------------------------------------------------

    def test_staff_sections_are_scoped_to_account(self):
        sections = self.repository.list_staff_sections(
            self.db,
            2,
        )

        self.assertEqual(
            {section.section_id for section in sections},
            {100, 101, 102},
        )

        self.assertTrue(
            all(section.staff_role == "TA" for section in sections)
        )

    def test_staff_assignments_are_scoped_by_course_and_semester(self):
        assignments = self.repository.list_staff_assignments(
            self.db,
            2,
        )

        self.assertEqual(
            {item.assignment_id for item in assignments},
            {500, 501, 502, 503, 504, 505},
        )

    def test_staff_can_manage_only_assigned_course_and_semester(self):
        self.assertTrue(
            self.repository.staff_can_manage_course(
                self.db, 2, 10, 1
            )
        )

        self.assertFalse(
            self.repository.staff_can_manage_course(
                self.db, 6, 10, 1
            )
        )

        self.assertFalse(
            self.repository.staff_can_manage_course(
                self.db, 2, 12, 1
            )
        )

    def test_staff_assignment_lookup_checks_access(self):
        allowed = self.repository.get_staff_assignment(
            self.db,
            2,
            500,
        )
        denied = self.repository.get_staff_assignment(
            self.db,
            6,
            500,
        )

        self.assertIsNotNone(allowed)
        self.assertIsNone(denied)

    def test_staff_submission_list_includes_student_identity(self):
        submissions = (
            self.repository.list_staff_assignment_submissions(
                self.db,
                500,
            )
        )

        self.assertEqual(len(submissions), 3)
        self.assertTrue(
            all(item.full_name for item in submissions)
        )
        self.assertTrue(
            all(item.student_number for item in submissions)
        )

    def test_download_lookup_checks_staff_authorization(self):
        allowed = self.repository.get_staff_submission_download(
            self.db,
            2,
            700,
        )
        denied = self.repository.get_staff_submission_download(
            self.db,
            6,
            700,
        )

        self.assertIsNotNone(allowed)
        self.assertEqual(
            allowed.stored_file_path,
            "stored-v1.pdf",
        )
        self.assertIsNone(denied)

    # --------------------------------------------------------
    # Admin page queries
    # --------------------------------------------------------

    def test_list_semesters_is_ordered_newest_first(self):
        semesters = self.repository.list_semesters(self.db)

        self.assertEqual(
            [item.semester_id for item in semesters],
            [1, 2],
        )

    def test_get_current_semester_id(self):
        self.assertEqual(
            self.repository.get_current_semester_id(self.db),
            1,
        )

    def test_list_active_courses_for_semester(self):
        courses = self.repository.list_active_courses_for_semester(
            self.db,
            1,
        )

        self.assertEqual(
            {course.course_id for course in courses},
            {10, 11},
        )

    def test_list_active_sections_for_course(self):
        sections = self.repository.list_active_sections_for_course(
            self.db,
            1,
            10,
        )

        self.assertEqual(
            [section.section_id for section in sections],
            [100],
        )

    def test_list_active_staff_users_excludes_inactive_accounts(self):
        staff = self.repository.list_active_staff_users(self.db)

        self.assertEqual(
            {item.user_id for item in staff},
            {2, 3, 6, 8},
        )

    def test_admin_assignment_filters(self):
        all_rows = self.repository.list_admin_staff_assignments(
            self.db,
            1,
            10,
            "ALL",
        )

        ta_rows = self.repository.list_admin_staff_assignments(
            self.db,
            1,
            10,
            "TA",
        )

        instructor_rows = (
            self.repository.list_admin_staff_assignments(
                self.db,
                1,
                10,
                "INSTRUCTOR",
            )
        )

        self.assertEqual(len(all_rows), 2)
        self.assertEqual(len(ta_rows), 1)
        self.assertEqual(len(instructor_rows), 1)

    def test_admin_assignment_list_without_filters(self):
        rows = self.repository.list_admin_staff_assignments(
            self.db,
            None,
            None,
            "ALL",
        )

        self.assertEqual(len(rows), 4)

    def test_admin_assignment_count(self):
        self.assertEqual(
            self.repository.count_admin_staff_assignments(self.db),
            4,
        )

    # --------------------------------------------------------
    # Admin writes and transactions
    # --------------------------------------------------------

    def test_admin_section_and_staff_lookups(self):
        section = self.repository.get_admin_section(self.db, 100)
        staff = self.repository.get_admin_staff_user(self.db, 2)

        self.assertEqual(section["course_id"], 10)
        self.assertEqual(staff["role"], "TA")

    def test_duplicate_staff_assignment_lookup(self):
        self.assertTrue(
            self.repository.staff_assignment_exists(
                self.db, 100, 2, "TA"
            )
        )

        self.assertFalse(
            self.repository.staff_assignment_exists(
                self.db, 100, 6, "TA"
            )
        )

    def test_primary_instructor_lookup(self):
        self.assertTrue(
            self.repository.primary_instructor_exists(
                self.db, 100
            )
        )

        self.assertFalse(
            self.repository.primary_instructor_exists(
                self.db, 101
            )
        )

    def test_insert_staff_assignment(self):
        self.repository.insert_staff_assignment(
            self.db,
            section_id=101,
            user_id=3,
            staff_role="INSTRUCTOR",
            is_primary=True,
        )
        self.db.commit()

        self.assertTrue(
            self.repository.primary_instructor_exists(
                self.db, 101
            )
        )

    def test_get_and_delete_staff_assignment(self):
        assignment = (
            self.repository.get_admin_staff_assignment_for_removal(
                self.db,
                1,
            )
        )

        self.assertEqual(assignment["staff_name"], "TA One")
        self.assertEqual(assignment["course_code"], "AI-101")

        self.repository.delete_staff_assignment(self.db, 1)
        self.db.commit()

        self.assertFalse(
            self.repository.staff_assignment_exists(
                self.db, 100, 2, "TA"
            )
        )

    def test_transaction_rolls_back_changes_on_error(self):
        with self.assertRaises(RuntimeError):
            with self.repository.transaction(self.db):
                self.repository.delete_staff_assignment(
                    self.db,
                    1,
                )
                raise RuntimeError("force rollback")

        self.assertTrue(
            self.repository.staff_assignment_exists(
                self.db, 100, 2, "TA"
            )
        )


if __name__ == "__main__":
    unittest.main()
