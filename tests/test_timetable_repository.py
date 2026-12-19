import unittest

from app.repositories.timetable_repository import TimetableRepository
from tests.timetable_test_support import (
    add_completed_course,
    create_saved_timetable,
    create_timetable_db,
)


class TimetableRepositoryTests(unittest.TestCase):

    def setUp(self):
        self.db = create_timetable_db()
        self.repository = TimetableRepository()

    def tearDown(self):
        self.db.close()

    # --------------------------------------------------------
    # Semester and plan lookups
    # --------------------------------------------------------

    def test_get_current_semester(self):
        semester = self.repository.get_current_semester(self.db)

        self.assertIsNotNone(semester)
        self.assertEqual(semester.semester_id, 1)
        self.assertEqual(semester.name, "Fall Test Semester")

    def test_get_current_semester_returns_none_when_missing(self):
        self.db.execute(
            "UPDATE SEMESTER SET is_current = 0"
        )

        semester = self.repository.get_current_semester(self.db)

        self.assertIsNone(semester)

    def test_get_student_plan_returns_latest_plan(self):
        self.db.execute(
            """
            INSERT INTO STUDENT_COURSE_PLAN (
                student_id, semester_id, title, created_at, updated_at
            )
            VALUES (1, 1, 'Latest Plan', '2026-09-02', '2026-09-02')
            """
        )
        self.db.commit()

        plan_id = self.repository.get_student_plan(
            self.db,
            student_id=1,
            semester_id=1,
        )

        self.assertEqual(plan_id, 3)

    def test_get_student_plan_is_scoped_to_student_and_semester(self):
        plan_id = self.repository.get_student_plan(
            self.db,
            student_id=2,
            semester_id=2,
        )

        self.assertIsNone(plan_id)

    # --------------------------------------------------------
    # Expiration cleanup
    # --------------------------------------------------------

    def test_delete_expired_options_preserves_selected_and_recent_options(self):
        old_selected = create_saved_timetable(
            self.db,
            1,
            [100, 102],
            name="Active",
            is_selected=True,
            generated_at="2026-12-01T10:00:00+00:00",
        )

        old_unselected = create_saved_timetable(
            self.db,
            1,
            [100, 102],
            name="Expired",
            generated_at="2026-12-01T10:00:00+00:00",
        )

        recent_unselected = create_saved_timetable(
            self.db,
            1,
            [100, 102],
            name="Recent",
            generated_at="2026-12-09T10:00:00+00:00",
        )

        deleted = self.repository.delete_expired_unselected_options(
            self.db,
            plan_id=1,
            cutoff="2026-12-08T10:00:00+00:00",
        )
        self.db.commit()

        self.assertEqual(deleted, 1)

        remaining = {
            row["timetable_id"]
            for row in self.db.execute(
                "SELECT timetable_id FROM TIMETABLE"
            ).fetchall()
        }

        self.assertIn(old_selected, remaining)
        self.assertNotIn(old_unselected, remaining)
        self.assertIn(recent_unselected, remaining)

    # --------------------------------------------------------
    # Course plan data
    # --------------------------------------------------------

    def test_get_plan_courses_groups_selected_sections_by_course(self):
        courses = self.repository.get_plan_courses(
            self.db,
            plan_id=1,
        )

        self.assertEqual(
            [course.course_code for course in courses],
            ["CS101", "CS102"],
        )

        cs101 = courses[0]

        self.assertEqual(cs101.course_id, 10)
        self.assertEqual(cs101.credits, 3)
        self.assertEqual(cs101.current_section_id, 100)

    def test_get_plan_courses_returns_empty_for_empty_plan(self):
        courses = self.repository.get_plan_courses(
            self.db,
            plan_id=999,
        )

        self.assertEqual(courses, [])

    def test_get_required_components_returns_only_required_components(self):
        components = self.repository.get_required_components(
            self.db,
            [10, 11],
        )

        self.assertEqual(
            [
                component.component_id
                for component in components
            ],
            [1001, 1002, 1101],
        )

        self.assertEqual(components[0].course_code, "CS101")
        self.assertEqual(components[0].component_type, "LECTURE")
        self.assertEqual(components[1].component_type, "LAB")

    def test_get_required_components_handles_empty_course_list(self):
        components = self.repository.get_required_components(
            self.db,
            [],
        )

        self.assertEqual(components, [])

    def test_get_missing_prerequisites_requires_a_passed_attempt(self):
        missing = self.repository.get_missing_prerequisites(
            self.db,
            student_id=1,
            course_ids=[12],
        )

        self.assertEqual(len(missing), 1)
        self.assertEqual(missing[0]["course_code"], "CS201")
        self.assertEqual(missing[0]["prerequisite_code"], "CS101")

        add_completed_course(
            self.db,
            student_id=1,
            course_id=10,
            status="PASSED",
        )

        missing_after_pass = (
            self.repository.get_missing_prerequisites(
                self.db,
                student_id=1,
                course_ids=[12],
            )
        )

        self.assertEqual(missing_after_pass, [])

    def test_failed_attempt_does_not_satisfy_prerequisite(self):
        add_completed_course(
            self.db,
            student_id=1,
            course_id=10,
            status="FAILED",
        )

        missing = self.repository.get_missing_prerequisites(
            self.db,
            student_id=1,
            course_ids=[12],
        )

        self.assertEqual(len(missing), 1)

    # --------------------------------------------------------
    # Meetings and component sections
    # --------------------------------------------------------

    def test_get_meetings_returns_ordered_typed_meetings(self):
        meetings = self.repository.get_meetings(
            self.db,
            [100, 110, 102],
        )

        self.assertEqual(len(meetings), 3)
        self.assertEqual(
            [meeting.section_id for meeting in meetings],
            [100, 110, 102],
        )

        self.assertEqual(meetings[0].day_of_week, "SUNDAY")
        self.assertEqual(meetings[0].course_code, "CS101")
        self.assertEqual(meetings[0].location, "ROOM-A")

    def test_get_meetings_handles_empty_section_list(self):
        meetings = self.repository.get_meetings(
            self.db,
            [],
        )

        self.assertEqual(meetings, [])

    def test_get_component_sections_filters_inactive_and_other_semester(self):
        result = self.repository.get_component_sections(
            self.db,
            semester_id=1,
            component_ids=[1001, 1002, 1301, 1401],
        )

        lecture_ids = {
            section.section_id
            for section in result[1001]
        }

        self.assertEqual(lecture_ids, {100, 101})
        self.assertNotIn(160, lecture_ids)
        self.assertNotIn(170, lecture_ids)

        full_section = result[1301][0]

        self.assertEqual(full_section.section_id, 130)
        self.assertEqual(full_section.available_seats, 0)
        self.assertFalse(full_section.is_selectable)

        no_meeting_section = result[1401][0]

        self.assertEqual(no_meeting_section.section_id, 140)
        self.assertFalse(no_meeting_section.has_meetings)

    def test_get_component_sections_handles_empty_component_list(self):
        result = self.repository.get_component_sections(
            self.db,
            semester_id=1,
            component_ids=[],
        )

        self.assertEqual(result, {})

    def test_get_section_for_component_checks_all_relationships(self):
        valid = self.repository.get_section_for_component(
            self.db,
            section_id=100,
            course_id=10,
            component_id=1001,
            semester_id=1,
        )

        self.assertIsNotNone(valid)

        wrong_component = self.repository.get_section_for_component(
            self.db,
            section_id=100,
            course_id=10,
            component_id=1002,
            semester_id=1,
        )

        wrong_semester = self.repository.get_section_for_component(
            self.db,
            section_id=100,
            course_id=10,
            component_id=1001,
            semester_id=2,
        )

        self.assertIsNone(wrong_component)
        self.assertIsNone(wrong_semester)

    # --------------------------------------------------------
    # Saved timetable queries
    # --------------------------------------------------------

    def test_get_saved_timetable_sections_returns_validation_fields(self):
        timetable_id = create_saved_timetable(
            self.db,
            1,
            [100, 102],
        )

        sections = self.repository.get_saved_timetable_sections(
            self.db,
            timetable_id,
        )

        self.assertEqual(
            {row["section_id"] for row in sections},
            {100, 102},
        )

        self.assertTrue(
            all("is_active" in row for row in sections)
        )
        self.assertTrue(
            all("semester_id" in row for row in sections)
        )

    def test_list_timetable_options_returns_section_counts(self):
        first = create_saved_timetable(
            self.db,
            1,
            [100, 102],
            name="First",
        )

        second = create_saved_timetable(
            self.db,
            1,
            [100, 102, 110],
            name="Second",
        )

        options = self.repository.list_timetable_options(
            self.db,
            plan_id=1,
        )

        by_id = {
            option.timetable_id: option
            for option in options
        }

        self.assertEqual(by_id[first].section_count, 2)
        self.assertEqual(by_id[second].section_count, 3)
        self.assertEqual(by_id[first].generation_mode, "AUTO")

    def test_get_saved_timetable_details_returns_component_information(self):
        timetable_id = create_saved_timetable(
            self.db,
            1,
            [100, 102],
        )

        sections = self.repository.get_saved_timetable_details(
            self.db,
            timetable_id,
        )

        self.assertEqual(len(sections), 2)

        lecture = next(
            section
            for section in sections
            if section.section_id == 100
        )

        self.assertEqual(lecture.course_code, "CS101")
        self.assertEqual(lecture.component_type, "LECTURE")
        self.assertEqual(lecture.component_code, "LEC")

    # --------------------------------------------------------
    # Persistence and ownership
    # --------------------------------------------------------

    def test_create_and_add_timetable_sections(self):
        timetable_id = self.repository.create_timetable(
            self.db,
            plan_id=1,
            name="Repository Created",
            generation_mode="MANUAL",
            generated_at="2026-12-10T10:00:00+00:00",
            is_selected=True,
        )

        self.repository.add_timetable_sections(
            self.db,
            timetable_id,
            [100, 102],
        )
        self.db.commit()

        saved = self.repository.get_owned_timetable(
            self.db,
            timetable_id,
            plan_id=1,
        )

        sections = self.repository.get_saved_timetable_sections(
            self.db,
            timetable_id,
        )

        self.assertIsNotNone(saved)
        self.assertTrue(saved["is_selected"])
        self.assertEqual(
            {row["section_id"] for row in sections},
            {100, 102},
        )

    def test_owned_timetable_lookup_is_scoped_to_plan(self):
        timetable_id = create_saved_timetable(
            self.db,
            1,
            [100, 102],
        )

        own = self.repository.get_owned_timetable(
            self.db,
            timetable_id,
            plan_id=1,
        )

        other_plan = self.repository.get_owned_timetable(
            self.db,
            timetable_id,
            plan_id=2,
        )

        self.assertIsNotNone(own)
        self.assertIsNone(other_plan)

    def test_delete_timetable_is_scoped_and_cascades_sections(self):
        timetable_id = create_saved_timetable(
            self.db,
            1,
            [100, 102],
        )

        deleted_wrong_plan = self.repository.delete_timetable(
            self.db,
            timetable_id,
            plan_id=2,
        )

        self.assertEqual(deleted_wrong_plan, 0)

        deleted = self.repository.delete_timetable(
            self.db,
            timetable_id,
            plan_id=1,
        )
        self.db.commit()

        self.assertEqual(deleted, 1)

        count = self.db.execute(
            """
            SELECT COUNT(*)
            FROM TIMETABLE_SECTION
            WHERE timetable_id = ?
            """,
            (timetable_id,),
        ).fetchone()[0]

        self.assertEqual(count, 0)

    def test_selection_operations_keep_one_active_timetable(self):
        first = create_saved_timetable(
            self.db,
            1,
            [100, 102],
            name="First",
            is_selected=True,
        )

        second = create_saved_timetable(
            self.db,
            1,
            [100, 102],
            name="Second",
        )

        self.repository.clear_selected_timetables(
            self.db,
            plan_id=1,
        )

        self.repository.select_timetable(
            self.db,
            second,
            plan_id=1,
        )

        self.repository.delete_other_timetables(
            self.db,
            plan_id=1,
            selected_timetable_id=second,
        )
        self.db.commit()

        remaining = self.db.execute(
            """
            SELECT timetable_id, is_selected
            FROM TIMETABLE
            WHERE plan_id = 1
            """
        ).fetchall()

        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0]["timetable_id"], second)
        self.assertEqual(remaining[0]["is_selected"], 1)

        self.assertIsNone(
            self.repository.get_owned_timetable(
                self.db,
                first,
                plan_id=1,
            )
        )

    # --------------------------------------------------------
    # Transactions
    # --------------------------------------------------------

    def test_transaction_rolls_back_all_changes_on_error(self):
        with self.assertRaises(RuntimeError):
            with self.repository.transaction(self.db):
                self.repository.create_timetable(
                    self.db,
                    plan_id=1,
                    name="Will Roll Back",
                    generation_mode="AUTO",
                    generated_at="2026-12-10T10:00:00+00:00",
                )

                self.repository.add_timetable_sections(
                    self.db,
                    1,
                    [100],
                )

                raise RuntimeError("Simulated failure")

        count = self.db.execute(
            """
            SELECT COUNT(*)
            FROM TIMETABLE
            WHERE name = 'Will Roll Back'
            """
        ).fetchone()[0]

        self.assertEqual(count, 0)

    def test_delete_other_timetables_preserves_selected_record(self):
        selected = create_saved_timetable(
            self.db,
            1,
            [100, 102],
            name="Selected",
            is_selected=True,
        )

        other = create_saved_timetable(
            self.db,
            1,
            [100, 102],
            name="Other",
        )

        deleted = self.repository.delete_other_timetables(
            self.db,
            plan_id=1,
            selected_timetable_id=selected,
        )
        self.db.commit()

        self.assertEqual(deleted, 1)

        remaining = self.db.execute(
            "SELECT timetable_id FROM TIMETABLE WHERE plan_id = 1"
        ).fetchall()

        self.assertEqual(
            [row["timetable_id"] for row in remaining],
            [selected],
        )

        self.assertIsNone(
            self.repository.get_owned_timetable(
                self.db,
                other,
                plan_id=1,
            )
        )


if __name__ == "__main__":
    unittest.main()
