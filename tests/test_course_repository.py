import unittest

from app.models.course import (
    Course,
    CourseCatalogSection,
    CourseMeeting,
    CoursePrerequisite,
    CourseSemester,
)
from app.repositories.course_repository import CourseRepository
from course_test_support import create_course_db


class CourseRepositoryTests(unittest.TestCase):

    def setUp(self):
        self.db = create_course_db()
        self.repository = CourseRepository()

    def tearDown(self):
        self.db.close()

    def test_student_profile_and_current_semester_lookup(self):
        self.assertTrue(
            self.repository.has_student_profile(self.db, 1)
        )
        self.assertFalse(
            self.repository.has_student_profile(self.db, 999)
        )

        semester = self.repository.get_current_semester(self.db)

        self.assertIsInstance(semester, CourseSemester)
        self.assertEqual(semester.semester_id, 1)
        self.assertEqual(semester.code, "FALL-TEST")

        self.db.execute(
            "UPDATE SEMESTER SET is_current = 0"
        )
        self.db.commit()

        self.assertIsNone(
            self.repository.get_current_semester(self.db)
        )

    def test_list_departments(self):
        departments = self.repository.list_departments(self.db)

        values = [item.department for item in departments]

        self.assertEqual(values, ["Business", "Computing"])

    def test_catalog_course_search_and_department_filter(self):
        courses = self.repository.list_catalog_courses(
            self.db,
            semester_id=1,
            search_query="CS",
            selected_department="Computing",
        )

        self.assertEqual(
            [course.course_code for course in courses],
            ["CS101", "CS102", "CS201"],
        )
        self.assertTrue(
            all(isinstance(course, Course) for course in courses)
        )

        all_courses = self.repository.list_catalog_courses(
            self.db,
            semester_id=1,
        )

        self.assertEqual(len(all_courses), 5)

        cs101 = next(
            course for course in all_courses
            if course.course_code == "CS101"
        )

        self.assertEqual(cs101.section_count, 2)
        self.assertEqual(cs101.available_section_count, 2)

        full_course = next(
            course for course in all_courses
            if course.course_code == "FULL101"
        )

        self.assertEqual(full_course.section_count, 1)
        self.assertEqual(full_course.available_section_count, 0)

        no_semester_courses = self.repository.list_catalog_courses(
            self.db,
            semester_id=None,
        )

        self.assertTrue(
            all(course.section_count == 0 for course in no_semester_courses)
        )

    def test_catalog_sections_and_prerequisites(self):
        sections = self.repository.list_catalog_sections(
            self.db,
            [10],
            1,
        )

        self.assertEqual(len(sections), 2)
        self.assertTrue(
            all(
                isinstance(item, CourseCatalogSection)
                for item in sections
            )
        )

        first = next(
            item for item in sections
            if item.section_code == "LEC-01"
        )

        self.assertEqual(first.available_seats, 30)
        self.assertIn("MONDAY", first.meeting_times)
        self.assertIn("ROOM-A", first.locations)

        grouped = self.repository.list_catalog_prerequisites(
            self.db,
            [10, 12],
        )

        self.assertEqual(grouped[10], [])
        self.assertEqual(len(grouped[12]), 1)
        self.assertIsInstance(
            grouped[12][0],
            CoursePrerequisite,
        )
        self.assertEqual(grouped[12][0].course_code, "CS101")

        self.assertEqual(
            self.repository.list_catalog_sections(self.db, [], 1),
            [],
        )
        self.assertEqual(
            self.repository.list_catalog_prerequisites(self.db, []),
            {},
        )

    def test_course_details_and_section_meetings(self):
        course = self.repository.get_active_course(
            self.db,
            10,
        )

        self.assertIsInstance(course, Course)
        self.assertEqual(course.course_code, "CS101")

        self.assertIsNone(
            self.repository.get_active_course(self.db, 15)
        )
        self.assertIsNone(
            self.repository.get_active_course(self.db, 999)
        )

        prerequisites = self.repository.list_course_prerequisites(
            self.db,
            12,
        )

        self.assertEqual(len(prerequisites), 1)
        self.assertEqual(prerequisites[0].course_code, "CS101")
        self.assertEqual(prerequisites[0].credits, 3)

        sections = self.repository.list_active_sections(
            self.db,
            10,
            1,
        )

        self.assertEqual(len(sections), 2)

        meetings = self.repository.list_section_meetings(
            self.db,
            [100],
        )

        self.assertEqual(len(meetings), 1)
        self.assertIsInstance(meetings[0], CourseMeeting)
        self.assertEqual(meetings[0].day_of_week, "MONDAY")

        self.assertEqual(
            self.repository.list_section_meetings(self.db, []),
            [],
        )

    def test_plan_lookup_and_section_validation(self):
        plan_id = self.repository.create_student_plan(
            self.db,
            student_id=1,
            semester_id=1,
            created_at="2026-12-10T10:00:00",
        )
        self.db.commit()

        self.assertEqual(
            self.repository.get_student_plan_id(self.db, 1, 1),
            plan_id,
        )

        self.assertIsNone(
            self.repository.get_student_plan_id(self.db, 2, 1)
        )

        section = self.repository.get_planning_section(
            self.db,
            section_id=100,
            course_id=10,
            semester_id=1,
        )

        self.assertEqual(section.section_id, 100)

        self.assertIsNone(
            self.repository.get_planning_section(
                self.db, 100, 11, 1
            )
        )

        self.repository.add_plan_section(
            self.db,
            plan_id,
            100,
        )
        self.db.commit()

        self.assertEqual(
            self.repository.list_plan_section_ids(
                self.db,
                plan_id,
            ),
            {100},
        )

        self.assertTrue(
            self.repository.course_already_in_plan(
                self.db,
                plan_id,
                10,
            )
        )

        self.assertFalse(
            self.repository.course_already_in_plan(
                self.db,
                plan_id,
                11,
            )
        )

    def test_missing_prerequisites(self):
        missing = self.repository.list_missing_prerequisites(
            self.db,
            course_id=12,
            student_id=1,
        )

        self.assertEqual(len(missing), 1)
        self.assertEqual(missing[0].course_code, "CS101")

        self.db.execute("""
            INSERT INTO STUDENT_COMPLETED_COURSE (
                student_id, course_id, semester_id,
                completion_status, completed_at
            )
            VALUES (1, 10, 1, 'PASSED', '2026-12-10')
        """)
        self.db.commit()

        missing = self.repository.list_missing_prerequisites(
            self.db,
            course_id=12,
            student_id=1,
        )

        self.assertEqual(missing, [])

    def test_remove_plan_section_is_scoped_to_plan_and_course(self):
        plan_id = self.repository.create_student_plan(
            self.db,
            student_id=1,
            semester_id=1,
            created_at="2026-12-10T10:00:00",
        )
        self.repository.add_plan_section(
            self.db,
            plan_id,
            100,
        )
        self.db.commit()

        # Wrong course cannot remove the section.
        self.assertFalse(
            self.repository.remove_plan_section(
                self.db,
                plan_id,
                100,
                11,
            )
        )

        self.assertEqual(
            self.repository.list_plan_section_ids(
                self.db,
                plan_id,
            ),
            {100},
        )

        self.assertTrue(
            self.repository.remove_plan_section(
                self.db,
                plan_id,
                100,
                10,
            )
        )
        self.db.commit()

        self.assertEqual(
            self.repository.list_plan_section_ids(
                self.db,
                plan_id,
            ),
            set(),
        )

    def test_repository_transaction_rolls_back_on_error(self):
        with self.assertRaisesRegex(RuntimeError, "test rollback"):
            with self.repository.transaction(self.db):
                self.repository.create_student_plan(
                    self.db,
                    student_id=1,
                    semester_id=1,
                    created_at="2026-12-10T10:00:00",
                )
                raise RuntimeError("test rollback")

        self.assertIsNone(
            self.repository.get_student_plan_id(
                self.db,
                1,
                1,
            )
        )


if __name__ == "__main__":
    unittest.main()
