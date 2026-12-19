import unittest
from unittest.mock import Mock

from datetime import date, datetime

from app.services.study_planner_service import StudyPlannerService


class StudyPlannerServiceTests(unittest.TestCase):

    def setUp(self):
        self.repository = Mock()
        self.repository.get_student_preferences.return_value = {
            "preferred_study_start": None,
            "preferred_study_end": None,
            "preferred_session_minutes": 50,
            "preferred_break_minutes": 10,
            "max_daily_study_minutes": 240,
        }
        self.repository.list_student_availability.return_value = []
        self.service = StudyPlannerService(self.repository)
        self.db = object()
        self.student_id = 101
        self.fixed_now = datetime(2026, 1, 1, 10, 0)
        self.service._now = lambda: self.fixed_now

    def active_plan(self):
        return {
            "plan_id": 5,
            "student_id": self.student_id,
            "title": "Test Study Plan",
            "start_date": "2026-01-01",
            "end_date": "2026-01-05",
            "status": "ACTIVE",
        }

    def test_rejects_plan_with_end_date_before_start_date(self):
        result, error = self.service.validate_plan_form({
            "title": "Invalid Plan",
            "start_date": "2026-01-04",
            "end_date": "2026-01-03",
        })

        self.assertIsNone(result)
        self.assertIn("end date", error.lower())

    def test_rejects_plan_starting_in_the_past(self):
        result, error = self.service.validate_plan_form({
            "title": "Past Plan",
            "start_date": "2025-12-31",
            "end_date": "2026-01-03",
        })

        self.assertIsNone(result)
        self.assertIn("past", error.lower())

    def test_rejects_plan_longer_than_ninety_days(self):
        result, error = self.service.validate_plan_form({
            "title": "Long Plan",
            "start_date": "2026-01-01",
            "end_date": "2026-04-01",
        })

        self.assertIsNone(result)
        self.assertIn("90 days", error)

    def test_generating_plan_requires_open_tasks(self):
        self.repository.list_open_tasks.return_value = []

        result, error = self.service.generate_plan(
            self.db,
            self.student_id,
            {
                "title": "No Tasks",
                "start_date": "2026-01-02",
                "end_date": "2026-01-04",
            },
        )

        self.assertIsNone(result)
        self.assertIn("open personal task", error.lower())
        self.repository.create_plan_with_sessions.assert_not_called()

    def test_generation_avoids_selected_timetable_meetings(self):
        self.repository.get_student_preferences.return_value = {
            "preferred_study_start": None,
            "preferred_study_end": None,
            "preferred_session_minutes": 60,
            "preferred_break_minutes": 15,
            "max_daily_study_minutes": 180,
        }

        self.repository.list_open_tasks.return_value = [{
            "task_id": 11,
            "course_id": 3,
            "title": "Review Calculus",
            "estimated_minutes": 60,
            "due_at": "2026-01-03",
        }]
        self.repository.list_selected_timetable_meetings.return_value = [{
            "day_of_week": "FRIDAY",
            "start_time": "08:00",
            "end_time": "21:00",
        }]
        self.repository.list_busy_sessions.return_value = []
        self.repository.create_plan_with_sessions.return_value = 77

        result, error = self.service.generate_plan(
            self.db,
            self.student_id,
            {
                "title": "Weekend Plan",
                "start_date": "2026-01-02",
                "end_date": "2026-01-03",
            },
        )

        self.assertIsNone(error)
        self.assertEqual(result["plan_id"], 77)

        sessions = self.repository.create_plan_with_sessions.call_args.kwargs[
            "sessions"
        ]
        self.assertEqual(len(sessions), 1)
        self.assertEqual(
            sessions[0]["scheduled_start"],
            "2026-01-03T08:00",
        )

    def test_generation_counts_existing_sessions_toward_daily_limit(self):
        self.repository.get_student_preferences.return_value = {
            "preferred_study_start": None,
            "preferred_study_end": None,
            "preferred_session_minutes": 60,
            "preferred_break_minutes": 15,
            "max_daily_study_minutes": 180,
        }

        self.repository.list_open_tasks.return_value = [{
            "task_id": 12,
            "course_id": None,
            "title": "Read Chapter",
            "estimated_minutes": 60,
            "due_at": "2026-01-03",
        }]
        self.repository.list_selected_timetable_meetings.return_value = []
        self.repository.list_busy_sessions.return_value = [{
            "scheduled_start": "2026-01-02T08:00",
            "scheduled_end": "2026-01-02T11:00",
            "status": "PLANNED",
        }]
        self.repository.create_plan_with_sessions.return_value = 78

        result, error = self.service.generate_plan(
            self.db,
            self.student_id,
            {
                "title": "Limited Plan",
                "start_date": "2026-01-02",
                "end_date": "2026-01-03",
            },
        )

        self.assertIsNone(error)
        sessions = self.repository.create_plan_with_sessions.call_args.kwargs[
            "sessions"
        ]
        self.assertEqual(
            sessions[0]["scheduled_start"],
            "2026-01-03T08:00",
        )

    def test_manual_session_rejects_class_conflict(self):
        self.repository.get_owned_plan.return_value = self.active_plan()
        self.repository.list_selected_timetable_meetings.return_value = [{
            "day_of_week": "FRIDAY",
            "start_time": "09:00",
            "end_time": "10:00",
        }]
        self.repository.list_busy_sessions.return_value = []

        session_id, error = self.service.create_session(
            self.db,
            self.student_id,
            5,
            {
                "title": "Conflicting Session",
                "scheduled_start": "2026-01-02T09:30",
                "scheduled_end": "2026-01-02T10:30",
            },
        )

        self.assertIsNone(session_id)
        self.assertIn("conflicts", error.lower())
        self.repository.create_session.assert_not_called()

    def test_manual_session_respects_daily_three_hour_limit(self):
        self.repository.get_owned_plan.return_value = self.active_plan()
        self.repository.list_selected_timetable_meetings.return_value = []
        self.repository.list_busy_sessions.return_value = [{
            "scheduled_start": "2026-01-02T08:00",
            "scheduled_end": "2026-01-02T11:00",
            "status": "PLANNED",
        }]

        session_id, error = self.service.create_session(
            self.db,
            self.student_id,
            5,
            {
                "title": "Extra Session",
                "scheduled_start": "2026-01-02T11:30",
                "scheduled_end": "2026-01-02T12:30",
            },
        )

        self.assertIsNone(session_id)
        self.assertIn("3 hours", error)
        self.repository.create_session.assert_not_called()

    def test_manual_session_can_be_created_when_slot_is_valid(self):
        self.repository.get_owned_plan.return_value = self.active_plan()
        self.repository.list_selected_timetable_meetings.return_value = []
        self.repository.list_busy_sessions.return_value = []
        self.repository.create_session.return_value = 99

        session_id, error = self.service.create_session(
            self.db,
            self.student_id,
            5,
            {
                "title": "Valid Study Session",
                "scheduled_start": "2026-01-02T09:00",
                "scheduled_end": "2026-01-02T10:00",
            },
        )

        self.assertIsNone(error)
        self.assertEqual(session_id, 99)
        self.repository.create_session.assert_called_once()

    def test_recovery_suggestions_stay_inside_original_plan_dates(self):
        self.repository.get_owned_session.return_value = {
            "session_id": 20,
            "plan_id": 5,
            "title": "Missed Review",
            "status": "MISSED",
            "scheduled_start": "2026-01-01T08:00",
            "scheduled_end": "2026-01-01T09:00",
        }

        plan = self.active_plan()
        plan["end_date"] = "2026-01-01"
        self.repository.get_owned_plan.return_value = plan
        self.repository.list_selected_timetable_meetings.return_value = []
        self.repository.list_busy_sessions.return_value = []

        suggestions, error = self.service.suggest_recovery(
            self.db,
            20,
            self.student_id,
        )

        self.assertIsNone(error)
        self.assertTrue(suggestions)
        for suggestion in suggestions:
            self.assertEqual(
                suggestion["scheduled_start"][:10],
                "2026-01-01",
            )

    def test_recovery_suggestions_respect_daily_study_limit(self):
        self.repository.get_owned_session.return_value = {
            "session_id": 27,
            "plan_id": 5,
            "title": "Missed Review",
            "status": "MISSED",
            "scheduled_start": "2026-01-01T08:00",
            "scheduled_end": "2026-01-01T09:00",
        }

        plan = self.active_plan()
        plan["end_date"] = "2026-01-02"
        self.repository.get_owned_plan.return_value = plan
        self.repository.list_selected_timetable_meetings.return_value = []
        self.repository.list_busy_sessions.return_value = [
            {
                "scheduled_start": "2026-01-01T10:00",
                "scheduled_end": "2026-01-01T21:00",
                "status": "PLANNED",
            },
            {
                "scheduled_start": "2026-01-02T08:00",
                "scheduled_end": "2026-01-02T11:00",
                "status": "PLANNED",
            },
        ]

        suggestions, error = self.service.suggest_recovery(
            self.db,
            27,
            self.student_id,
        )

        self.assertEqual(suggestions, [])
        self.assertIn("No available recovery slots", error)

    def test_recovery_cannot_be_approved_outside_plan_dates(self):
        self.repository.get_owned_session.return_value = {
            "session_id": 21,
            "plan_id": 5,
            "title": "Missed Review",
            "course_id": None,
            "task_id": None,
            "status": "MISSED",
            "scheduled_start": "2026-01-01T08:00",
            "scheduled_end": "2026-01-01T09:00",
            "notes": None,
        }
        plan = self.active_plan()
        plan["end_date"] = "2026-01-02"
        self.repository.get_owned_plan.return_value = plan

        new_session_id, error = self.service.approve_recovery(
            self.db,
            21,
            self.student_id,
            "2026-01-03T10:00",
        )

        self.assertIsNone(new_session_id)
        self.assertIn("within its study plan dates", error.lower())
        self.repository.create_session.assert_not_called()

    def test_session_cannot_be_marked_missed_before_its_end(self):
        self.repository.get_owned_session.return_value = {
            "session_id": 23,
            "plan_id": 5,
            "status": "PLANNED",
            "scheduled_start": "2026-01-01T09:00",
            "scheduled_end": "2026-01-01T11:00",
            "notes": None,
        }

        updated, error = self.service.update_session_status(
            self.db, self.student_id, 23, "MISSED", {}
        )

        self.assertFalse(updated)
        self.assertIn("before it ends", error.lower())
        self.repository.update_session_status.assert_not_called()

    def test_future_session_cannot_be_started(self):
        self.repository.get_owned_session.return_value = {
            "session_id": 24,
            "plan_id": 5,
            "status": "PLANNED",
            "scheduled_start": "2026-01-01T11:00",
            "scheduled_end": "2026-01-01T12:00",
            "notes": None,
        }

        updated, error = self.service.update_session_status(
            self.db, self.student_id, 24, "IN_PROGRESS", {}
        )

        self.assertFalse(updated)
        self.assertIn("future", error.lower())
        self.repository.update_session_status.assert_not_called()

    def test_in_progress_session_cannot_be_edited(self):
        self.repository.get_owned_session.return_value = {
            "session_id": 25,
            "plan_id": 5,
            "status": "IN_PROGRESS",
        }

        updated, error = self.service.update_session(
            self.db, self.student_id, 25, {}
        )

        self.assertFalse(updated)
        self.assertIn("only planned", error.lower())
        self.repository.update_session.assert_not_called()

    def test_in_progress_session_cannot_be_deleted(self):
        self.repository.get_owned_session.return_value = {
            "session_id": 26,
            "plan_id": 5,
            "status": "IN_PROGRESS",
        }

        deleted, error = self.service.delete_session(
            self.db, 26, self.student_id
        )

        self.assertFalse(deleted)
        self.assertIn("only planned", error.lower())
        self.repository.delete_session.assert_not_called()

    def test_future_session_cannot_be_marked_as_missed(self):
        self.repository.get_owned_session.return_value = {
            "session_id": 22,
            "plan_id": 5,
            "status": "PLANNED",
            "scheduled_start": "2026-01-02T09:00",
            "scheduled_end": "2026-01-02T10:00",
            "notes": None,
        }

        updated, error = self.service.update_session_status(
            self.db,
            self.student_id,
            22,
            "MISSED",
            {},
        )

        self.assertFalse(updated)
        self.assertIn("before it ends", error.lower())
        self.repository.update_session_status.assert_not_called()


    def test_generation_uses_student_preferences_and_availability(self):
        self.repository.list_open_tasks.return_value = [{
            "task_id": 20,
            "course_id": 3,
            "title": "Study Calculus",
            "estimated_minutes": 50,
            "due_at": "2026-01-02",
        }]
        self.repository.list_selected_timetable_meetings.return_value = []
        self.repository.list_busy_sessions.return_value = []
        self.repository.get_student_preferences.return_value = {
            "preferred_study_start": None,
            "preferred_study_end": None,
            "preferred_session_minutes": 50,
            "preferred_break_minutes": 10,
            "max_daily_study_minutes": 240,
        }
        self.repository.list_student_availability.return_value = [{
            "day_of_week": 4,
            "start_time": "10:00",
            "end_time": "12:00",
            "availability_type": "AVAILABLE",
        }]
        self.repository.create_plan_with_sessions.return_value = 99

        result, error = self.service.generate_plan(
            self.db,
            self.student_id,
            {
                "title": "Preference Test",
                "start_date": "2026-01-02",
                "end_date": "2026-01-02",
            },
        )

        self.assertIsNone(error)
        sessions = self.repository.create_plan_with_sessions.call_args.kwargs["sessions"]
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0]["scheduled_start"], "2026-01-02T10:00")
        self.assertEqual(sessions[0]["scheduled_end"], "2026-01-02T10:50")


if __name__ == "__main__":
    unittest.main()
