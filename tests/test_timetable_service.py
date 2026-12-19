import unittest

from app.models.timetable import TimetableMeeting
from app.repositories.timetable_repository import TimetableRepository
from app.services.timetable_service import TimetableService
from tests.timetable_test_support import (
    add_completed_course,
    create_plan,
    create_saved_timetable,
    create_timetable_db,
)


class TimetableServiceTests(unittest.TestCase):

    def setUp(self):
        self.db = create_timetable_db()
        self.repository = TimetableRepository()
        self.service = TimetableService(self.repository)

    def tearDown(self):
        self.db.close()

    # --------------------------------------------------------
    # Schedule conflict rules
    # --------------------------------------------------------

    def test_detects_overlapping_meetings(self):
        meetings = self.repository.get_meetings(
            self.db,
            [101, 111],
        )

        self.assertTrue(
            self.service.has_conflict(meetings)
        )

    def test_allows_back_to_back_meetings(self):
        meetings = self.repository.get_meetings(
            self.db,
            [100, 110],
        )

        self.assertFalse(
            self.service.has_conflict(meetings)
        )

    def test_different_days_do_not_conflict(self):
        meetings = self.repository.get_meetings(
            self.db,
            [100, 101],
        )

        self.assertFalse(
            self.service.has_conflict(meetings)
        )

    def test_calculates_schedule_metrics(self):
        meetings = [
            TimetableMeeting(
                meeting_id=1,
                section_id=1,
                day_of_week="MONDAY",
                start_time="09:00",
                end_time="10:00",
                location="ROOM-A",
                course_code="CS101",
                course_title="Computing",
                section_code="LEC-01",
            ),
            TimetableMeeting(
                meeting_id=2,
                section_id=2,
                day_of_week="MONDAY",
                start_time="11:00",
                end_time="12:30",
                location="ROOM-B",
                course_code="CS102",
                course_title="Data Structures",
                section_code="LEC-01",
            ),
            TimetableMeeting(
                meeting_id=3,
                section_id=3,
                day_of_week="WEDNESDAY",
                start_time="08:30",
                end_time="09:30",
                location="ROOM-C",
                course_code="CS201",
                course_title="Advanced Computing",
                section_code="LEC-01",
            ),
        ]

        metrics = self.service.calculate_schedule_metrics(
            meetings
        )

        self.assertEqual(metrics.class_days, 2)
        self.assertEqual(
            metrics.days,
            ["MONDAY", "WEDNESDAY"],
        )
        self.assertEqual(metrics.earliest_start, "08:30")
        self.assertEqual(metrics.latest_end, "12:30")
        self.assertEqual(metrics.total_gap_minutes, 60)

    def test_empty_schedule_has_safe_metrics(self):
        metrics = self.service.calculate_schedule_metrics([])

        self.assertEqual(metrics.class_days, 0)
        self.assertEqual(metrics.days, [])
        self.assertIsNone(metrics.earliest_start)
        self.assertIsNone(metrics.latest_end)
        self.assertEqual(metrics.total_gap_minutes, 0)

    # --------------------------------------------------------
    # Expiration policy
    # --------------------------------------------------------

    def test_detects_expired_unselected_option(self):
        self.assertTrue(
            self.service.is_option_expired(
                "2026-12-01T10:00:00+00:00"
            )
        )

    def test_keeps_recent_option(self):
        from datetime import datetime, timedelta, timezone

        recent = (
            datetime.now(timezone.utc)
            - timedelta(hours=12)
        ).isoformat()

        self.assertFalse(
            self.service.is_option_expired(recent)
        )

    def test_malformed_timestamp_is_not_automatically_expired(self):
        self.assertFalse(
            self.service.is_option_expired("invalid-timestamp")
        )

    def test_cleanup_expired_options_preserves_active_timetable(self):
        active = create_saved_timetable(
            self.db,
            1,
            [100, 102, 110],
            name="Active",
            is_selected=True,
            generated_at="2026-12-01T10:00:00+00:00",
        )

        expired = create_saved_timetable(
            self.db,
            1,
            [100, 102, 110],
            name="Expired",
            generated_at="2026-12-01T10:00:00+00:00",
        )

        deleted = self.service.cleanup_expired_options(
            self.db,
            plan_id=1,
        )

        self.assertEqual(deleted, 1)

        self.assertIsNotNone(
            self.repository.get_owned_timetable(
                self.db,
                active,
                plan_id=1,
            )
        )

        self.assertIsNone(
            self.repository.get_owned_timetable(
                self.db,
                expired,
                plan_id=1,
            )
        )

    # --------------------------------------------------------
    # Candidate preparation
    # --------------------------------------------------------

    def test_candidate_builder_reports_full_and_missing_meeting_sections(self):
        components = self.repository.get_required_components(
            self.db,
            [13, 14],
        )

        sections = self.service._load_component_sections(
            self.db,
            semester_id=1,
            component_rows=components,
        )

        groups, blockers = self.service._build_auto_candidates(
            components,
            sections,
        )

        self.assertEqual(groups, [])
        self.assertEqual(len(blockers), 2)

        self.assertTrue(
            any("all active sections are full" in item for item in blockers)
        )

        self.assertTrue(
            any(
                "no meeting-time records" in item
                for item in blockers
            )
        )

    # --------------------------------------------------------
    # Automatic generation algorithm
    # --------------------------------------------------------

    def test_generates_conflict_free_component_combinations(self):
        options, error, limit_reached = (
            self.service._generate_options_for_plan(
                self.db,
                student_id=1,
                semester_id=1,
                plan_id=1,
            )
        )

        self.assertIsNone(error)
        self.assertFalse(limit_reached)
        self.assertEqual(len(options), 5)

        for option in options:
            self.assertEqual(len(option), 3)

            component_ids = [
                section.component_id
                for section in option
            ]

            self.assertEqual(len(set(component_ids)), 3)

            meetings = [
                meeting
                for section in option
                for meeting in section.meetings
            ]

            self.assertFalse(
                self.service.has_conflict(meetings)
            )

    def test_generation_rejects_empty_course_plan(self):
        plan_id = create_plan(
            self.db,
            student_id=2,
            section_ids=[],
        )

        options, error, limit_reached = (
            self.service._generate_options_for_plan(
                self.db,
                student_id=2,
                semester_id=1,
                plan_id=plan_id,
            )
        )

        self.assertEqual(options, [])
        self.assertIn("course plan is empty", error)
        self.assertFalse(limit_reached)

    def test_generation_rejects_unmet_prerequisites(self):
        self.db.execute(
            """
            INSERT INTO STUDENT_PLAN_SECTION (plan_id, section_id)
            VALUES (1, 120)
            """
        )
        self.db.commit()

        options, error, limit_reached = (
            self.service._generate_options_for_plan(
                self.db,
                student_id=1,
                semester_id=1,
                plan_id=1,
            )
        )

        self.assertEqual(options, [])
        self.assertIn("Unmet prerequisites", error)
        self.assertIn("CS201 requires CS101", error)
        self.assertFalse(limit_reached)

    def test_generation_allows_student_with_passed_prerequisite(self):
        self.db.execute(
            """
            INSERT INTO STUDENT_PLAN_SECTION (plan_id, section_id)
            VALUES (1, 120)
            """
        )
        self.db.commit()

        add_completed_course(
            self.db,
            student_id=1,
            course_id=10,
            status="PASSED",
        )

        options, error, limit_reached = (
            self.service._generate_options_for_plan(
                self.db,
                student_id=1,
                semester_id=1,
                plan_id=1,
            )
        )

        self.assertIsNone(error)
        self.assertGreater(len(options), 0)
        self.assertFalse(limit_reached)

    def test_generation_rejects_course_without_required_components(self):
        plan_id = create_plan(
            self.db,
            student_id=2,
            section_ids=[150],
        )

        options, error, limit_reached = (
            self.service._generate_options_for_plan(
                self.db,
                student_id=2,
                semester_id=1,
                plan_id=plan_id,
            )
        )

        self.assertEqual(options, [])
        self.assertIn(
            "Required component definitions are missing",
            error,
        )
        self.assertIn("NOCOMP101", error)
        self.assertFalse(limit_reached)

    def test_generation_reports_component_blockers(self):
        plan_id = create_plan(
            self.db,
            student_id=2,
            section_ids=[130, 140],
        )

        options, error, limit_reached = (
            self.service._generate_options_for_plan(
                self.db,
                student_id=2,
                semester_id=1,
                plan_id=plan_id,
            )
        )

        self.assertEqual(options, [])
        self.assertIn("Timetable generation was blocked", error)
        self.assertIn("all active sections are full", error)
        self.assertIn("no meeting-time records", error)
        self.assertFalse(limit_reached)

    def test_generation_stops_when_search_limit_is_reached(self):
        limited_service = TimetableService(
            self.repository,
            max_auto_options=5,
            max_search_nodes=1,
        )

        options, error, limit_reached = (
            limited_service._generate_options_for_plan(
                self.db,
                student_id=1,
                semester_id=1,
                plan_id=1,
            )
        )

        self.assertEqual(options, [])
        self.assertIsNotNone(error)
        self.assertTrue(limit_reached)
        self.assertIn("search limit", error)

    def test_auto_generation_persists_options_atomically(self):
        result = self.service.generate_auto_options(
            self.db,
            student_id=1,
            semester_id=1,
            plan_id=1,
        )

        self.assertEqual(result.status, "completed")
        self.assertEqual(result.category, "success")
        self.assertIn("5 timetable alternatives", result.message)

        options = self.repository.list_timetable_options(
            self.db,
            plan_id=1,
        )

        self.assertEqual(len(options), 5)
        self.assertTrue(
            all(not option.is_selected for option in options)
        )
        self.assertTrue(
            all(option.generation_mode == "AUTO" for option in options)
        )
        self.assertTrue(
            all(option.section_count == 3 for option in options)
        )

    # --------------------------------------------------------
    # Saved timetable validation
    # --------------------------------------------------------

    def test_valid_saved_timetable_passes_validation(self):
        timetable_id = create_saved_timetable(
            self.db,
            1,
            [100, 102, 110],
        )

        error = self.service._validate_saved_timetable(
            self.db,
            student_id=1,
            semester_id=1,
            plan_id=1,
            timetable_id=timetable_id,
        )

        self.assertIsNone(error)

    def test_saved_timetable_missing_component_is_rejected(self):
        timetable_id = create_saved_timetable(
            self.db,
            1,
            [100, 102],
        )

        error = self.service._validate_saved_timetable(
            self.db,
            1,
            1,
            1,
            timetable_id,
        )

        self.assertIn("does not contain every required", error)

    def test_saved_timetable_duplicate_component_is_rejected(self):
        timetable_id = create_saved_timetable(
            self.db,
            1,
            [100, 101, 102, 110],
        )

        error = self.service._validate_saved_timetable(
            self.db,
            1,
            1,
            1,
            timetable_id,
        )

        self.assertIn("more than one section", error)

    def test_saved_timetable_section_outside_plan_is_rejected(self):
        timetable_id = create_saved_timetable(
            self.db,
            1,
            [100, 102, 110, 120],
        )

        error = self.service._validate_saved_timetable(
            self.db,
            1,
            1,
            1,
            timetable_id,
        )

        self.assertIn("outside your current course plan", error)

    def test_saved_timetable_inactive_or_wrong_semester_section_is_rejected(self):
        timetable_id = create_saved_timetable(
            self.db,
            1,
            [160, 102, 110],
        )

        error = self.service._validate_saved_timetable(
            self.db,
            1,
            1,
            1,
            timetable_id,
        )

        self.assertIn("no longer active for the current semester", error)

    def test_saved_timetable_full_section_is_rejected(self):
        self.db.execute(
            "UPDATE SECTION SET enrolled_count = capacity WHERE section_id = 100"
        )
        self.db.commit()

        timetable_id = create_saved_timetable(
            self.db,
            1,
            [100, 102, 110],
        )

        error = self.service._validate_saved_timetable(
            self.db,
            1,
            1,
            1,
            timetable_id,
        )

        self.assertIn("now full", error)

    def test_saved_timetable_unmapped_section_is_rejected(self):
        self.db.execute(
            "UPDATE SECTION SET component_id = NULL WHERE section_id = 100"
        )
        self.db.commit()

        timetable_id = create_saved_timetable(
            self.db,
            1,
            [100, 102, 110],
        )

        error = self.service._validate_saved_timetable(
            self.db,
            1,
            1,
            1,
            timetable_id,
        )

        self.assertIn("older timetable with unmapped sections", error)

    def test_saved_timetable_missing_meeting_is_rejected(self):
        self.db.execute(
            "DELETE FROM SECTION_MEETING WHERE section_id = 110"
        )
        self.db.commit()

        timetable_id = create_saved_timetable(
            self.db,
            1,
            [100, 102, 110],
        )

        error = self.service._validate_saved_timetable(
            self.db,
            1,
            1,
            1,
            timetable_id,
        )

        self.assertIn("missing meeting-time information", error)

    def test_saved_timetable_with_new_overlap_is_rejected(self):
        self.db.execute(
            """
            UPDATE SECTION_MEETING
            SET day_of_week = 'SUNDAY',
                start_time = '09:30',
                end_time = '10:30'
            WHERE section_id = 110
            """
        )
        self.db.commit()

        timetable_id = create_saved_timetable(
            self.db,
            1,
            [100, 102, 110],
        )

        error = self.service._validate_saved_timetable(
            self.db,
            1,
            1,
            1,
            timetable_id,
        )

        self.assertIn("overlapping class meetings", error)

    # --------------------------------------------------------
    # Schedule Lab page data
    # --------------------------------------------------------

    def test_page_data_assembles_courses_components_and_alternatives(self):
        timetable_id = create_saved_timetable(
            self.db,
            1,
            [100, 102, 110],
            name="Complete Option",
        )

        page_data = self.service.get_page_data(
            self.db,
            student_id=1,
            semester_id=1,
            plan_id=1,
        )

        self.assertEqual(len(page_data.courses), 2)
        self.assertEqual(
            page_data.total_required_components,
            3,
        )
        self.assertTrue(page_data.can_generate)

        cs101 = next(
            course
            for course in page_data.courses
            if course.course_code == "CS101"
        )

        self.assertEqual(len(cs101.components), 2)
        self.assertTrue(cs101.components[0].sections)

        self.assertEqual(len(page_data.alternatives), 1)

        details = page_data.alternative_details[timetable_id]

        self.assertTrue(details.component_complete)
        self.assertEqual(len(details.sections), 3)
        self.assertEqual(len(details.meetings), 3)
        self.assertEqual(details.metrics.class_days, 2)
        self.assertEqual(details.metrics.total_gap_minutes, 0)

    # --------------------------------------------------------
    # Manual timetable creation
    # --------------------------------------------------------

    def test_manual_creation_saves_complete_timetable_and_selects_first(self):
        result = self.service.create_manual_option(
            self.db,
            student_id=1,
            semester_id=1,
            plan_id=1,
            name="My Manual Schedule",
            component_selections={
                "component_1001": "100",
                "component_1002": "102",
                "component_1101": "110",
            },
        )

        self.assertEqual(result.status, "completed")
        self.assertEqual(result.category, "success")

        options = self.repository.list_timetable_options(
            self.db,
            plan_id=1,
        )

        self.assertEqual(len(options), 1)

        saved = options[0]

        self.assertEqual(saved.name, "My Manual Schedule")
        self.assertEqual(saved.generation_mode, "MANUAL")
        self.assertTrue(saved.is_selected)
        self.assertEqual(saved.section_count, 3)

    def test_manual_creation_does_not_replace_existing_active_timetable(self):
        existing = create_saved_timetable(
            self.db,
            1,
            [100, 102, 110],
            name="Existing Active",
            is_selected=True,
        )

        result = self.service.create_manual_option(
            self.db,
            student_id=1,
            semester_id=1,
            plan_id=1,
            name="Second Manual",
            component_selections={
                "component_1001": "101",
                "component_1002": "103",
                "component_1101": "110",
            },
        )

        self.assertEqual(result.status, "completed")

        active = self.db.execute(
            """
            SELECT timetable_id
            FROM TIMETABLE
            WHERE plan_id = 1 AND is_selected = 1
            """
        ).fetchone()

        self.assertEqual(active["timetable_id"], existing)

    def test_manual_creation_rejects_missing_component_selection(self):
        result = self.service.create_manual_option(
            self.db,
            1,
            1,
            1,
            "Incomplete",
            {
                "component_1001": "100",
                "component_1101": "110",
            },
        )

        self.assertEqual(result.status, "rejected")
        self.assertIn("Choose a section", result.message)

        count = self.db.execute(
            "SELECT COUNT(*) FROM TIMETABLE WHERE plan_id = 1"
        ).fetchone()[0]

        self.assertEqual(count, 0)

    def test_manual_creation_rejects_full_section(self):
        plan_id = create_plan(
            self.db,
            student_id=2,
            section_ids=[130],
        )

        result = self.service.create_manual_option(
            self.db,
            student_id=2,
            semester_id=1,
            plan_id=plan_id,
            name="Full Section",
            component_selections={
                "component_1301": "130",
            },
        )

        self.assertEqual(result.status, "rejected")
        self.assertIn("is full", result.message)

    def test_manual_creation_rejects_invalid_section_mapping(self):
        result = self.service.create_manual_option(
            self.db,
            student_id=1,
            semester_id=1,
            plan_id=1,
            name="Wrong Component",
            component_selections={
                "component_1001": "110",
                "component_1002": "102",
                "component_1101": "100",
            },
        )

        self.assertEqual(result.status, "rejected")
        self.assertIn("invalid or inactive", result.message)

    def test_manual_creation_rejects_schedule_conflict(self):
        result = self.service.create_manual_option(
            self.db,
            student_id=1,
            semester_id=1,
            plan_id=1,
            name="Conflicting Schedule",
            component_selections={
                "component_1001": "101",
                "component_1002": "102",
                "component_1101": "111",
            },
        )

        self.assertEqual(result.status, "rejected")
        self.assertIn("overlapping meetings", result.message)

        count = self.db.execute(
            "SELECT COUNT(*) FROM TIMETABLE WHERE plan_id = 1"
        ).fetchone()[0]

        self.assertEqual(count, 0)

    def test_manual_creation_rejects_invalid_name(self):
        result = self.service.create_manual_option(
            self.db,
            1,
            1,
            1,
            "   ",
            {},
        )

        self.assertEqual(result.status, "rejected")
        self.assertEqual(
            result.message,
            "Enter a name for your timetable.",
        )

    # --------------------------------------------------------
    # Activate a saved timetable
    # --------------------------------------------------------

    def test_select_timetable_activates_option_and_removes_others(self):
        selected = create_saved_timetable(
            self.db,
            1,
            [100, 102, 110],
            name="Selected Option",
        )

        other = create_saved_timetable(
            self.db,
            1,
            [101, 103, 111],
            name="Other Option",
        )

        result = self.service.select_timetable(
            self.db,
            student_id=1,
            semester_id=1,
            plan_id=1,
            raw_timetable_id=str(selected),
        )

        self.assertEqual(result.status, "completed")
        self.assertEqual(result.category, "success")

        remaining = self.repository.list_timetable_options(
            self.db,
            plan_id=1,
        )

        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0].timetable_id, selected)
        self.assertTrue(remaining[0].is_selected)

        self.assertIsNone(
            self.repository.get_owned_timetable(
                self.db,
                other,
                plan_id=1,
            )
        )

    def test_select_rejects_timetable_owned_by_another_plan(self):
        other_plan_timetable = create_saved_timetable(
            self.db,
            2,
            [120],
            name="Other Student Option",
        )

        result = self.service.select_timetable(
            self.db,
            student_id=1,
            semester_id=1,
            plan_id=1,
            raw_timetable_id=other_plan_timetable,
        )

        self.assertEqual(result.status, "rejected")
        self.assertIn("does not belong", result.message)

        self.assertIsNotNone(
            self.repository.get_owned_timetable(
                self.db,
                other_plan_timetable,
                plan_id=2,
            )
        )

    def test_select_rejects_invalid_timetable_identifier(self):
        result = self.service.select_timetable(
            self.db,
            1,
            1,
            1,
            "not-a-number",
        )

        self.assertEqual(result.status, "rejected")
        self.assertEqual(
            result.message,
            "Invalid timetable selection.",
        )

    def test_select_deletes_expired_unselected_option(self):
        timetable_id = create_saved_timetable(
            self.db,
            1,
            [100, 102, 110],
            name="Old Option",
            generated_at="2026-12-01T10:00:00+00:00",
        )

        result = self.service.select_timetable(
            self.db,
            1,
            1,
            1,
            timetable_id,
        )

        self.assertEqual(result.status, "expired")
        self.assertEqual(result.category, "warning")

        self.assertIsNone(
            self.repository.get_owned_timetable(
                self.db,
                timetable_id,
                plan_id=1,
            )
        )

    def test_invalid_selection_does_not_replace_existing_active_timetable(self):
        active = create_saved_timetable(
            self.db,
            1,
            [100, 102, 110],
            name="Current Active",
            is_selected=True,
        )

        incomplete = create_saved_timetable(
            self.db,
            1,
            [100, 102],
            name="Incomplete Option",
        )

        result = self.service.select_timetable(
            self.db,
            1,
            1,
            1,
            incomplete,
        )

        self.assertEqual(result.status, "rejected")
        self.assertIn("does not contain every required", result.message)

        active_rows = self.db.execute(
            """
            SELECT timetable_id
            FROM TIMETABLE
            WHERE plan_id = 1 AND is_selected = 1
            """
        ).fetchall()

        self.assertEqual(
            [row["timetable_id"] for row in active_rows],
            [active],
        )

        self.assertIsNotNone(
            self.repository.get_owned_timetable(
                self.db,
                incomplete,
                plan_id=1,
            )
        )


if __name__ == "__main__":
    unittest.main()
