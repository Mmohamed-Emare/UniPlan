import unittest

from course_offering_test_support import create_course_offering_db
from app.repositories.course_offering_repository import (
    CourseOfferingRepository,
)
from app.services.course_offering_service import (
    CourseOfferingService,
)


class CourseOfferingServiceTests(unittest.TestCase):

    def setUp(self):
        self.db = create_course_offering_db()
        self.repository = CourseOfferingRepository()
        self.service = CourseOfferingService(self.repository)

    def tearDown(self):
        self.db.close()

    @staticmethod
    def section_form(**overrides):
        values = {
            "semester_id": "1",
            "component_id": "1",
            "section_code": "LEC-03",
            "capacity": "30",
        }
        values.update(overrides)
        return values

    def test_page_uses_current_semester_by_default(self):
        page = self.service.get_offerings_page(self.db, 1)

        self.assertEqual(page.course["course_code"], "CS101")
        self.assertEqual(page.selected_semester["semester_id"], 1)
        self.assertEqual(len(page.components), 2)
        self.assertEqual(len(page.sections), 2)

    def test_page_uses_requested_valid_semester(self):
        page = self.service.get_offerings_page(
            self.db,
            1,
            requested_semester_id="2",
        )

        self.assertEqual(page.selected_semester["semester_id"], 2)
        self.assertEqual(len(page.sections), 1)
        self.assertEqual(page.sections[0]["section_code"], "LEC-02")

    def test_page_falls_back_to_current_semester_for_invalid_selection(self):
        page = self.service.get_offerings_page(
            self.db,
            1,
            requested_semester_id="999",
        )

        self.assertEqual(page.selected_semester["semester_id"], 1)

    def test_page_groups_section_meetings(self):
        page = self.service.get_offerings_page(self.db, 1)

        lecture = next(
            section
            for section in page.sections
            if section["section_code"] == "LEC-01"
        )

        self.assertEqual(len(lecture["meetings"]), 2)
        self.assertEqual(
            lecture["meetings"][0]["location"],
            "Room A",
        )

    def test_page_returns_none_for_unknown_course(self):
        page = self.service.get_offerings_page(self.db, 999)

        self.assertIsNone(page)

    def test_page_falls_back_to_latest_semester_when_none_is_current(self):
        self.db.execute(
            "UPDATE SEMESTER SET is_current = 0"
        )
        self.db.commit()

        page = self.service.get_offerings_page(self.db, 1)

        self.assertEqual(page.selected_semester["semester_id"], 2)

    def test_create_section_normalizes_code_and_persists_it(self):
        result = self.service.create_section(
            self.db,
            1,
            self.section_form(section_code="  lec-03  "),
        )

        self.assertEqual(result.status, "created")
        self.assertEqual(result.message, "Course section created successfully.")

        row = self.db.execute(
            """
            SELECT section_code, capacity, enrolled_count, is_active
            FROM SECTION
            WHERE course_id = 1
              AND semester_id = 1
              AND section_code = 'LEC-03'
            """
        ).fetchone()

        self.assertIsNotNone(row)
        self.assertEqual(row["capacity"], 30)
        self.assertEqual(row["enrolled_count"], 0)
        self.assertEqual(row["is_active"], 1)

    def test_create_section_rejects_missing_required_fields(self):
        result = self.service.create_section(
            self.db,
            1,
            self.section_form(section_code="", capacity=""),
        )

        self.assertEqual(result.status, "invalid")
        self.assertEqual(
            result.message,
            "Section code and capacity are required.",
        )

    def test_create_section_rejects_invalid_capacity(self):
        result = self.service.create_section(
            self.db,
            1,
            self.section_form(capacity="0"),
        )

        self.assertEqual(result.status, "invalid")
        self.assertEqual(
            result.message,
            "Capacity must be greater than zero.",
        )

    def test_create_section_rejects_code_with_spaces(self):
        result = self.service.create_section(
            self.db,
            1,
            self.section_form(section_code="LEC 03"),
        )

        self.assertEqual(result.status, "invalid")
        self.assertEqual(
            result.message,
            "Section code cannot contain spaces.",
        )

    def test_create_section_rejects_duplicate_code(self):
        result = self.service.create_section(
            self.db,
            1,
            self.section_form(section_code="lec-01"),
        )

        self.assertEqual(result.status, "duplicate")
        self.assertIn("already used", result.message)

    def test_create_section_rejects_inactive_course(self):
        result = self.service.create_section(
            self.db,
            2,
            self.section_form(component_id="3"),
        )

        self.assertEqual(result.status, "inactive_course")

    def test_create_section_rejects_component_from_another_course(self):
        result = self.service.create_section(
            self.db,
            1,
            self.section_form(component_id="3"),
        )

        self.assertEqual(result.status, "invalid")
        self.assertEqual(
            result.message,
            "The selected semester or component is invalid.",
        )

    def test_create_section_rejects_missing_semester_or_component(self):
        result = self.service.create_section(
            self.db,
            1,
            self.section_form(semester_id="", component_id=""),
        )

        self.assertEqual(result.status, "invalid")
        self.assertEqual(
            result.message,
            "Select a semester and course component.",
        )

    def test_update_section_changes_code_and_capacity(self):
        result = self.service.update_section(
            self.db,
            1,
            1,
            self.section_form(
                section_code="LEC-UPDATED",
                capacity="35",
            ),
        )

        self.assertEqual(result.status, "updated")
        self.assertEqual(result.semester_id, 1)

        row = self.db.execute(
            """
            SELECT section_code, capacity, enrolled_count
            FROM SECTION
            WHERE section_id = 1
            """
        ).fetchone()

        self.assertEqual(row["section_code"], "LEC-UPDATED")
        self.assertEqual(row["capacity"], 35)
        self.assertEqual(row["enrolled_count"], 10)

    def test_update_section_rejects_capacity_below_enrollment(self):
        result = self.service.update_section(
            self.db,
            1,
            1,
            self.section_form(capacity="9"),
        )

        self.assertEqual(result.status, "invalid")
        self.assertEqual(
            result.message,
            "Capacity cannot be lower than the current enrolled count.",
        )

    def test_update_section_rejects_duplicate_code(self):
        result = self.service.update_section(
            self.db,
            1,
            1,
            self.section_form(section_code="LAB-01"),
        )

        self.assertEqual(result.status, "duplicate")
        self.assertEqual(result.semester_id, 1)

    def test_update_section_returns_not_found_for_wrong_course(self):
        result = self.service.update_section(
            self.db,
            2,
            1,
            self.section_form(),
        )

        self.assertEqual(result.status, "not_found")


    def test_toggle_deactivates_unreferenced_section(self):
        result = self.service.toggle_section_status(
            self.db,
            1,
            1,
        )

        self.assertEqual(result.status, "deactivated")
        self.assertEqual(
            result.message,
            "Section deactivated successfully.",
        )

        row = self.db.execute(
            "SELECT is_active FROM SECTION WHERE section_id = 1"
        ).fetchone()

        self.assertEqual(row["is_active"], 0)

    def test_toggle_rejects_deactivation_when_student_plan_references_section(self):
        self.db.execute(
            """
            INSERT INTO STUDENT_PLAN_SECTION (section_id)
            VALUES (1)
            """
        )
        self.db.commit()

        result = self.service.toggle_section_status(
            self.db,
            1,
            1,
        )

        self.assertEqual(result.status, "referenced")
        self.assertEqual(
            result.message,
            (
                "This section is used in a saved student plan or timetable. "
                "Remove those references before deactivating it."
            ),
        )

        row = self.db.execute(
            "SELECT is_active FROM SECTION WHERE section_id = 1"
        ).fetchone()

        self.assertEqual(row["is_active"], 1)

    def test_toggle_rejects_deactivation_when_timetable_references_section(self):
        self.db.execute(
            """
            INSERT INTO TIMETABLE_SECTION (section_id)
            VALUES (1)
            """
        )
        self.db.commit()

        result = self.service.toggle_section_status(
            self.db,
            1,
            1,
        )

        self.assertEqual(result.status, "referenced")

        row = self.db.execute(
            "SELECT is_active FROM SECTION WHERE section_id = 1"
        ).fetchone()

        self.assertEqual(row["is_active"], 1)

    def test_toggle_allows_reactivation_when_section_is_referenced(self):
        self.db.execute(
            "UPDATE SECTION SET is_active = 0 WHERE section_id = 1"
        )
        self.db.execute(
            """
            INSERT INTO STUDENT_PLAN_SECTION (section_id)
            VALUES (1)
            """
        )
        self.db.commit()

        result = self.service.toggle_section_status(
            self.db,
            1,
            1,
        )

        self.assertEqual(result.status, "activated")
        self.assertEqual(
            result.message,
            "Section activated successfully.",
        )

        row = self.db.execute(
            "SELECT is_active FROM SECTION WHERE section_id = 1"
        ).fetchone()

        self.assertEqual(row["is_active"], 1)


    def meeting_form(self, **overrides):
        values = {
            "day_of_week": "WEDNESDAY",
            "start_time": "13:00",
            "end_time": "14:00",
            "location": "Room B",
        }
        values.update(overrides)
        return values

    def test_create_meeting_persists_valid_meeting(self):
        result = self.service.create_section_meeting(
            self.db,
            1,
            1,
            self.meeting_form(),
        )

        self.assertEqual(result.status, "created")
        self.assertEqual(
            result.message,
            "Section meeting created successfully.",
        )
        self.assertEqual(result.semester_id, 1)

        row = self.db.execute(
            """
            SELECT day_of_week, start_time, end_time, location
            FROM SECTION_MEETING
            WHERE section_id = 1
              AND day_of_week = 'WEDNESDAY'
            """
        ).fetchone()

        self.assertIsNotNone(row)
        self.assertEqual(row["start_time"], "13:00")
        self.assertEqual(row["end_time"], "14:00")
        self.assertEqual(row["location"], "Room B")

    def test_create_meeting_normalizes_day_and_empty_location(self):
        result = self.service.create_section_meeting(
            self.db,
            1,
            1,
            self.meeting_form(
                day_of_week="  wednesday  ",
                location="   ",
            ),
        )

        self.assertEqual(result.status, "created")

        row = self.db.execute(
            """
            SELECT day_of_week, location
            FROM SECTION_MEETING
            WHERE section_id = 1
              AND day_of_week = 'WEDNESDAY'
            """
        ).fetchone()

        self.assertIsNone(row["location"])

    def test_create_meeting_rejects_invalid_day(self):
        result = self.service.create_section_meeting(
            self.db,
            1,
            1,
            self.meeting_form(day_of_week="FUNDAY"),
        )

        self.assertEqual(result.status, "invalid")
        self.assertEqual(
            result.message,
            "Select a valid day of the week.",
        )

    def test_create_meeting_rejects_invalid_time_format(self):
        result = self.service.create_section_meeting(
            self.db,
            1,
            1,
            self.meeting_form(start_time="9:00"),
        )

        self.assertEqual(result.status, "invalid")
        self.assertEqual(
            result.message,
            "Enter the start time in HH:MM format.",
        )

    def test_create_meeting_rejects_end_time_not_after_start(self):
        result = self.service.create_section_meeting(
            self.db,
            1,
            1,
            self.meeting_form(
                start_time="14:00",
                end_time="14:00",
            ),
        )

        self.assertEqual(result.status, "invalid")
        self.assertEqual(
            result.message,
            "Meeting end time must be after its start time.",
        )

    def test_create_meeting_rejects_location_above_150_characters(self):
        result = self.service.create_section_meeting(
            self.db,
            1,
            1,
            self.meeting_form(location="R" * 151),
        )

        self.assertEqual(result.status, "invalid")
        self.assertEqual(
            result.message,
            "Meeting location cannot exceed 150 characters.",
        )

    def test_create_meeting_rejects_overlapping_time(self):
        result = self.service.create_section_meeting(
            self.db,
            1,
            1,
            self.meeting_form(
                day_of_week="SUNDAY",
                start_time="10:00",
                end_time="11:00",
            ),
        )

        self.assertEqual(result.status, "overlap")
        self.assertEqual(
            result.message,
            "This meeting overlaps another meeting of the same section.",
        )

    def test_create_meeting_rejects_student_plan_reference(self):
        self.db.execute(
            """
            INSERT INTO STUDENT_PLAN_SECTION (section_id)
            VALUES (1)
            """
        )
        self.db.commit()

        result = self.service.create_section_meeting(
            self.db,
            1,
            1,
            self.meeting_form(),
        )

        self.assertEqual(result.status, "referenced")
        self.assertIn("saved student plan or timetable", result.message)

    def test_create_meeting_rejects_timetable_reference(self):
        self.db.execute(
            """
            INSERT INTO TIMETABLE_SECTION (section_id)
            VALUES (1)
            """
        )
        self.db.commit()

        result = self.service.create_section_meeting(
            self.db,
            1,
            1,
            self.meeting_form(),
        )

        self.assertEqual(result.status, "referenced")
        self.assertIn("saved student plan or timetable", result.message)

    def test_create_meeting_returns_not_found_for_wrong_course(self):
        result = self.service.create_section_meeting(
            self.db,
            2,
            1,
            self.meeting_form(),
        )

        self.assertEqual(result.status, "not_found")
        self.assertEqual(
            result.message,
            "The selected section was not found.",
        )


    def test_update_meeting_changes_existing_meeting(self):
        result = self.service.update_section_meeting(
            self.db,
            1,
            1,
            1,
            self.meeting_form(
                day_of_week="WEDNESDAY",
                start_time="13:00",
                end_time="14:00",
                location="Updated Room",
            ),
        )

        self.assertEqual(result.status, "updated")
        self.assertEqual(result.semester_id, 1)

        row = self.db.execute(
            """
            SELECT day_of_week, start_time, end_time, location
            FROM SECTION_MEETING
            WHERE meeting_id = 1
            """
        ).fetchone()

        self.assertEqual(row["day_of_week"], "WEDNESDAY")
        self.assertEqual(row["start_time"], "13:00")
        self.assertEqual(row["end_time"], "14:00")
        self.assertEqual(row["location"], "Updated Room")

    def test_update_meeting_excludes_itself_from_overlap_check(self):
        result = self.service.update_section_meeting(
            self.db,
            1,
            1,
            1,
            self.meeting_form(
                day_of_week="SUNDAY",
                start_time="09:00",
                end_time="10:30",
                location="Room A",
            ),
        )

        self.assertEqual(result.status, "updated")

    def test_update_meeting_rejects_overlap_with_another_meeting(self):
        result = self.service.update_section_meeting(
            self.db,
            1,
            1,
            1,
            self.meeting_form(
                day_of_week="TUESDAY",
                start_time="10:00",
                end_time="11:00",
            ),
        )

        self.assertEqual(result.status, "overlap")
        self.assertEqual(
            result.message,
            "This meeting overlaps another meeting of the same section.",
        )

    def test_update_meeting_rejects_student_plan_reference(self):
        self.db.execute(
            """
            INSERT INTO STUDENT_PLAN_SECTION (section_id)
            VALUES (1)
            """
        )
        self.db.commit()

        result = self.service.update_section_meeting(
            self.db,
            1,
            1,
            1,
            self.meeting_form(),
        )

        self.assertEqual(result.status, "referenced")
        self.assertIn(
            "Its meeting cannot be changed",
            result.message,
        )

    def test_update_meeting_rejects_timetable_reference(self):
        self.db.execute(
            """
            INSERT INTO TIMETABLE_SECTION (section_id)
            VALUES (1)
            """
        )
        self.db.commit()

        result = self.service.update_section_meeting(
            self.db,
            1,
            1,
            1,
            self.meeting_form(),
        )

        self.assertEqual(result.status, "referenced")

    def test_update_meeting_returns_not_found_for_wrong_section_or_course(self):
        result = self.service.update_section_meeting(
            self.db,
            2,
            1,
            1,
            self.meeting_form(),
        )

        self.assertEqual(result.status, "not_found")
        self.assertEqual(
            result.message,
            "The selected meeting was not found.",
        )


    def test_remove_meeting_successfully(self):
        result = self.service.remove_section_meeting(
            self.db,
            1,
            1,
            1,
        )

        self.assertEqual(result.status, "removed")
        self.assertEqual(
            result.message,
            "Section meeting removed successfully.",
        )
        self.assertEqual(result.semester_id, 1)

        row = self.db.execute(
            "SELECT meeting_id FROM SECTION_MEETING WHERE meeting_id = 1"
        ).fetchone()

        self.assertIsNone(row)

    def test_remove_meeting_rejects_last_meeting_of_active_section(self):
        result = self.service.remove_section_meeting(
            self.db,
            1,
            2,
            3,
        )

        self.assertEqual(result.status, "last_meeting")
        self.assertEqual(
            result.message,
            (
                "The last meeting of an active section cannot be removed. "
                "Deactivate the section first if it should no longer be offered."
            ),
        )

        row = self.db.execute(
            "SELECT meeting_id FROM SECTION_MEETING WHERE meeting_id = 3"
        ).fetchone()

        self.assertIsNotNone(row)

    def test_remove_last_meeting_is_allowed_for_inactive_section(self):
        self.db.execute(
            "UPDATE SECTION SET is_active = 0 WHERE section_id = 2"
        )
        self.db.commit()

        result = self.service.remove_section_meeting(
            self.db,
            1,
            2,
            3,
        )

        self.assertEqual(result.status, "removed")

        row = self.db.execute(
            "SELECT meeting_id FROM SECTION_MEETING WHERE meeting_id = 3"
        ).fetchone()

        self.assertIsNone(row)

    def test_remove_meeting_rejects_student_plan_reference(self):
        self.db.execute(
            """
            INSERT INTO STUDENT_PLAN_SECTION (section_id)
            VALUES (1)
            """
        )
        self.db.commit()

        result = self.service.remove_section_meeting(
            self.db,
            1,
            1,
            1,
        )

        self.assertEqual(result.status, "referenced")
        self.assertEqual(
            result.message,
            (
                "This section is referenced by a saved student plan or timetable. "
                "Its meeting cannot be removed."
            ),
        )

        row = self.db.execute(
            "SELECT meeting_id FROM SECTION_MEETING WHERE meeting_id = 1"
        ).fetchone()

        self.assertIsNotNone(row)

    def test_remove_meeting_rejects_timetable_reference(self):
        self.db.execute(
            """
            INSERT INTO TIMETABLE_SECTION (section_id)
            VALUES (1)
            """
        )
        self.db.commit()

        result = self.service.remove_section_meeting(
            self.db,
            1,
            1,
            1,
        )

        self.assertEqual(result.status, "referenced")

        row = self.db.execute(
            "SELECT meeting_id FROM SECTION_MEETING WHERE meeting_id = 1"
        ).fetchone()

        self.assertIsNotNone(row)

    def test_remove_meeting_returns_not_found_for_unknown_section(self):
        result = self.service.remove_section_meeting(
            self.db,
            1,
            999,
            1,
        )

        self.assertEqual(result.status, "section_not_found")
        self.assertEqual(
            result.message,
            "The selected section was not found.",
        )

    def test_remove_meeting_returns_not_found_for_wrong_section(self):
        result = self.service.remove_section_meeting(
            self.db,
            1,
            2,
            1,
        )

        self.assertEqual(result.status, "meeting_not_found")
        self.assertEqual(
            result.message,
            "The selected meeting was not found.",
        )


if __name__ == "__main__":
    unittest.main()
