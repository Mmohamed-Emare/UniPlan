import unittest

from app.models.course import (
    CourseCatalogData,
    CourseDetailsData,
    CoursePlanOperationResult,
)
from app.repositories.course_repository import CourseRepository
from app.services.course_service import CourseService
from course_test_support import create_course_db


class CourseServiceTests(unittest.TestCase):

    def setUp(self):
        self.db = create_course_db()
        self.repository = CourseRepository()
        self.service = CourseService(self.repository)

    def tearDown(self):
        self.db.close()

    # --------------------------------------------------------
    # Catalog
    # --------------------------------------------------------

    def test_catalog_assembles_nested_courses_sections_and_prerequisites(self):

        catalog = self.service.get_catalog(
            self.db,
            {},
        )

        self.assertIsInstance(catalog, CourseCatalogData)
        self.assertEqual(catalog.current_semester.semester_id, 1)
        self.assertEqual(catalog.total_courses, 5)
        self.assertEqual(catalog.total_sections, 5)
        self.assertEqual(catalog.available_sections, 4)

        cs101 = next(
            course for course in catalog.courses
            if course.course_code == "CS101"
        )

        self.assertEqual(len(cs101.sections), 2)
        self.assertEqual(cs101.sections[0]["section_code"], "LEC-01")
        self.assertEqual(cs101.sections[0]["available_seats"], 30)
        self.assertEqual(cs101.prerequisites, [])

        cs201 = next(
            course for course in catalog.courses
            if course.course_code == "CS201"
        )

        self.assertEqual(len(cs201.prerequisites), 1)
        self.assertEqual(
            cs201.prerequisites[0].course_code,
            "CS101",
        )

        self.assertEqual(
            [item.department for item in catalog.departments],
            ["Business", "Computing"],
        )

    def test_catalog_normalizes_search_and_department_filters(self):

        catalog = self.service.get_catalog(
            self.db,
            {
                "q": "  CS  ",
                "department": "Computing",
            },
        )

        self.assertEqual(catalog.search_query, "CS")
        self.assertEqual(catalog.selected_department, "Computing")

        self.assertEqual(
            [course.course_code for course in catalog.courses],
            ["CS101", "CS102", "CS201"],
        )

        self.assertEqual(catalog.total_courses, 3)

    def test_catalog_without_current_semester(self):

        self.db.execute(
            "UPDATE SEMESTER SET is_current = 0"
        )
        self.db.commit()

        catalog = self.service.get_catalog(
            self.db,
            {},
        )

        self.assertIsNone(catalog.current_semester)
        self.assertEqual(catalog.total_courses, 5)
        self.assertEqual(catalog.total_sections, 0)
        self.assertEqual(catalog.available_sections, 0)

        self.assertTrue(
            all(
                course.section_count == 0
                and course.sections == []
                for course in catalog.courses
            )
        )

    # --------------------------------------------------------
    # Course details
    # --------------------------------------------------------

    def test_course_details_assembles_sections_meetings_and_plan(self):

        details = self.service.get_course_details(
            self.db,
            course_id=12,
            student_id=1,
        )

        self.assertIsInstance(details, CourseDetailsData)
        self.assertEqual(details.course.course_code, "CS201")
        self.assertEqual(len(details.prerequisites), 1)
        self.assertEqual(
            details.prerequisites[0].course_code,
            "CS101",
        )

        self.assertEqual(len(details.sections), 1)
        self.assertEqual(
            details.sections[0]["section_code"],
            "LEC-01",
        )
        self.assertEqual(len(details.sections[0].meetings), 1)
        self.assertEqual(
            details.sections[0].meetings[0]["day_of_week"],
            "WEDNESDAY",
        )
        self.assertEqual(details.planned_section_ids, set())

        added = self.service.add_section_to_plan(
            self.db,
            student_id=1,
            course_id=10,
            section_id=100,
        )
        self.assertEqual(added.status, "added")

        updated_details = self.service.get_course_details(
            self.db,
            course_id=10,
            student_id=1,
        )

        self.assertEqual(
            updated_details.planned_section_ids,
            {100},
        )

    def test_course_details_return_none_for_inactive_or_missing_course(self):

        self.assertIsNone(
            self.service.get_course_details(
                self.db,
                course_id=15,
                student_id=1,
            )
        )

        self.assertIsNone(
            self.service.get_course_details(
                self.db,
                course_id=999,
                student_id=1,
            )
        )

    def test_course_details_for_account_without_student_profile(self):

        details = self.service.get_course_details(
            self.db,
            course_id=10,
            student_id=999,
        )

        self.assertIsNotNone(details)
        self.assertEqual(details.planned_section_ids, set())

    def test_course_details_without_current_semester(self):

        self.db.execute(
            "UPDATE SEMESTER SET is_current = 0"
        )
        self.db.commit()

        details = self.service.get_course_details(
            self.db,
            course_id=10,
            student_id=1,
        )

        self.assertIsNotNone(details)
        self.assertIsNone(details.current_semester)
        self.assertEqual(details.sections, [])
        self.assertEqual(details.planned_section_ids, set())

    # --------------------------------------------------------
    # Authorization support
    # --------------------------------------------------------

    def test_student_profile_lookup(self):

        self.assertTrue(
            self.service.has_student_profile(self.db, 1)
        )
        self.assertFalse(
            self.service.has_student_profile(self.db, 999)
        )

    # --------------------------------------------------------
    # Add to plan
    # --------------------------------------------------------

    def test_add_section_creates_plan_and_selection(self):

        result = self.service.add_section_to_plan(
            self.db,
            student_id=1,
            course_id=10,
            section_id=100,
        )

        self.assertIsInstance(
            result,
            CoursePlanOperationResult,
        )
        self.assertEqual(result.status, "added")

        plan_id = self.repository.get_student_plan_id(
            self.db,
            1,
            1,
        )

        self.assertIsNotNone(plan_id)

        self.assertEqual(
            self.repository.list_plan_section_ids(
                self.db,
                plan_id,
            ),
            {100},
        )

        plan = self.db.execute("""
            SELECT title, created_at, updated_at
            FROM STUDENT_COURSE_PLAN
            WHERE plan_id = ?
        """, (plan_id,)).fetchone()

        self.assertEqual(plan["title"], "My Course Plan")
        self.assertTrue(plan["created_at"])
        self.assertTrue(plan["updated_at"])

    def test_add_section_prevents_second_section_of_same_course(self):

        first = self.service.add_section_to_plan(
            self.db,
            1,
            10,
            100,
        )
        self.assertEqual(first.status, "added")

        second = self.service.add_section_to_plan(
            self.db,
            1,
            10,
            101,
        )
        self.assertEqual(second.status, "already_planned")

        plan_id = self.repository.get_student_plan_id(
            self.db,
            1,
            1,
        )

        self.assertEqual(
            self.repository.list_plan_section_ids(
                self.db,
                plan_id,
            ),
            {100},
        )

    def test_add_section_requires_passed_prerequisite(self):

        result = self.service.add_section_to_plan(
            self.db,
            1,
            12,
            120,
        )

        self.assertEqual(result.status, "prerequisite")

        # Failed validation must not create an empty plan.
        self.assertIsNone(
            self.repository.get_student_plan_id(
                self.db,
                1,
                1,
            )
        )

        self.db.execute("""
            INSERT INTO STUDENT_COMPLETED_COURSE (
                student_id,
                course_id,
                semester_id,
                completion_status,
                completed_at
            )
            VALUES (1, 10, 1, 'PASSED', '2026-12-10')
        """)
        self.db.commit()

        result = self.service.add_section_to_plan(
            self.db,
            1,
            12,
            120,
        )

        self.assertEqual(result.status, "added")

    def test_add_section_rejects_full_section(self):

        result = self.service.add_section_to_plan(
            self.db,
            1,
            13,
            130,
        )

        self.assertEqual(result.status, "full")

        self.assertIsNone(
            self.repository.get_student_plan_id(
                self.db,
                1,
                1,
            )
        )

    def test_add_section_rejects_section_from_another_course(self):

        result = self.service.add_section_to_plan(
            self.db,
            student_id=1,
            course_id=11,
            section_id=100,
        )

        self.assertEqual(result.status, "invalid_section")

        self.assertIsNone(
            self.repository.get_student_plan_id(
                self.db,
                1,
                1,
            )
        )

    def test_add_section_rejects_schedule_conflict(self):

        first = self.service.add_section_to_plan(
            self.db,
            1,
            10,
            100,
        )
        self.assertEqual(first.status, "added")

        # Make CS102 overlap with the existing Monday meeting.
        self.db.execute("""
            UPDATE SECTION_MEETING
            SET day_of_week = 'MONDAY',
                start_time = '09:30',
                end_time = '10:30'
            WHERE section_id = 110
        """)
        self.db.commit()

        result = self.service.add_section_to_plan(
            self.db,
            1,
            11,
            110,
        )

        self.assertEqual(result.status, "conflict")

        plan_id = self.repository.get_student_plan_id(
            self.db,
            1,
            1,
        )

        self.assertEqual(
            self.repository.list_plan_section_ids(
                self.db,
                plan_id,
            ),
            {100},
        )

    def test_back_to_back_meetings_are_allowed(self):

        self.db.execute("""
            UPDATE SECTION_MEETING
            SET day_of_week = 'MONDAY',
                start_time = '10:00',
                end_time = '11:00'
            WHERE section_id = 110
        """)
        self.db.commit()

        first = self.service.add_section_to_plan(
            self.db,
            1,
            10,
            100,
        )
        second = self.service.add_section_to_plan(
            self.db,
            1,
            11,
            110,
        )

        self.assertEqual(first.status, "added")
        self.assertEqual(second.status, "added")

        plan_id = self.repository.get_student_plan_id(
            self.db,
            1,
            1,
        )

        self.assertEqual(
            self.repository.list_plan_section_ids(
                self.db,
                plan_id,
            ),
            {100, 110},
        )

    def test_add_section_without_current_semester(self):

        self.db.execute(
            "UPDATE SEMESTER SET is_current = 0"
        )
        self.db.commit()

        result = self.service.add_section_to_plan(
            self.db,
            1,
            10,
            100,
        )

        self.assertEqual(result.status, "no_semester")

        self.assertIsNone(
            self.repository.get_student_plan_id(
                self.db,
                1,
                1,
            )
        )

    def test_add_section_requires_student_profile(self):

        result = self.service.add_section_to_plan(
            self.db,
            999,
            10,
            100,
        )

        self.assertEqual(result.status, "student_only")

    # --------------------------------------------------------
    # Remove from plan
    # --------------------------------------------------------

    def test_remove_section_succeeds_for_plan_owner(self):

        added = self.service.add_section_to_plan(
            self.db,
            1,
            10,
            100,
        )
        self.assertEqual(added.status, "added")

        removed = self.service.remove_section_from_plan(
            self.db,
            1,
            10,
            100,
        )

        self.assertEqual(removed.status, "removed")

        plan_id = self.repository.get_student_plan_id(
            self.db,
            1,
            1,
        )

        self.assertEqual(
            self.repository.list_plan_section_ids(
                self.db,
                plan_id,
            ),
            set(),
        )

    def test_remove_section_cannot_change_another_student_plan(self):

        self.service.add_section_to_plan(
            self.db,
            1,
            10,
            100,
        )

        result = self.service.remove_section_from_plan(
            self.db,
            2,
            10,
            100,
        )

        self.assertEqual(result.status, "not_planned")

        owner_plan_id = self.repository.get_student_plan_id(
            self.db,
            1,
            1,
        )

        self.assertEqual(
            self.repository.list_plan_section_ids(
                self.db,
                owner_plan_id,
            ),
            {100},
        )

    def test_remove_section_rejects_missing_or_wrong_course_selection(self):

        no_plan = self.service.remove_section_from_plan(
            self.db,
            1,
            10,
            100,
        )
        self.assertEqual(no_plan.status, "not_planned")

        self.service.add_section_to_plan(
            self.db,
            1,
            10,
            100,
        )

        wrong_course = self.service.remove_section_from_plan(
            self.db,
            1,
            11,
            100,
        )
        self.assertEqual(wrong_course.status, "not_planned")

        plan_id = self.repository.get_student_plan_id(
            self.db,
            1,
            1,
        )

        self.assertEqual(
            self.repository.list_plan_section_ids(
                self.db,
                plan_id,
            ),
            {100},
        )

    def test_remove_section_without_current_semester(self):

        self.db.execute(
            "UPDATE SEMESTER SET is_current = 0"
        )
        self.db.commit()

        result = self.service.remove_section_from_plan(
            self.db,
            1,
            10,
            100,
        )

        self.assertEqual(result.status, "no_semester")

    def test_remove_section_requires_student_profile(self):

        result = self.service.remove_section_from_plan(
            self.db,
            999,
            10,
            100,
        )

        self.assertEqual(result.status, "student_only")


if __name__ == "__main__":
    unittest.main()
