import unittest
from unittest.mock import Mock
from datetime import datetime

from app.services.notification_service import NotificationService


class NotificationServiceTests(unittest.TestCase):

    def setUp(self):
        self.notification_repository = Mock()
        self.study_planner_repository = Mock()

        self.notification_repository.is_available.return_value = True
        self.notification_repository.get_reminders_enabled.return_value = True
        self.notification_repository.create_if_missing.return_value = True
        self.notification_repository.dispatch_due_notifications.return_value = 0

        self.study_planner_repository.list_open_tasks.return_value = []
        self.study_planner_repository.list_busy_sessions.return_value = []

        self.service = NotificationService(
            self.notification_repository,
            self.study_planner_repository,
        )

        self.db = object()
        self.student_id = 101
        self.fixed_now = datetime(2026, 1, 1, 8, 0)
        self.service._now = lambda: self.fixed_now

    def test_unavailable_schema_skips_processing(self):
        self.notification_repository.is_available.return_value = False

        result = self.service.process_student_reminders(
            self.db, self.student_id
        )

        self.assertFalse(result["available"])
        self.notification_repository.get_reminders_enabled.assert_not_called()

    def test_disabled_reminders_cancel_pending_notifications(self):
        self.notification_repository.get_reminders_enabled.return_value = False
        self.notification_repository.cancel_pending_notifications.return_value = 3

        result = self.service.process_student_reminders(
            self.db, self.student_id
        )

        self.assertEqual(result["cancelled"], 3)
        self.study_planner_repository.list_open_tasks.assert_not_called()
        self.notification_repository.dispatch_due_notifications.assert_not_called()

    def test_creates_task_deadline_reminder_with_correct_date(self):
        self.study_planner_repository.list_open_tasks.return_value = [{
            "task_id": 11,
            "title": "Review Calculus",
            "due_at": "2026-01-03",
        }]

        result = self.service.process_student_reminders(
            self.db, self.student_id
        )

        self.assertEqual(result["created"], 1)
        args = self.notification_repository.create_if_missing.call_args
        self.assertEqual(args.kwargs["notification_type"], "TASK_DEADLINE")
        self.assertEqual(args.kwargs["scheduled_at"], "2026-01-03T09:00")
        self.assertEqual(
            args.kwargs["message"],
            "Your task 'Review Calculus' is due on 2026-01-03.",
        )

    def test_creates_session_reminder_fifteen_minutes_before_start(self):
        self.study_planner_repository.list_busy_sessions.return_value = [{
            "session_id": 22,
            "status": "PLANNED",
            "scheduled_start": "2026-01-02T10:15",
        }]

        result = self.service.process_student_reminders(
            self.db, self.student_id
        )

        self.assertEqual(result["created"], 1)
        args = self.notification_repository.create_if_missing.call_args
        self.assertEqual(args.kwargs["notification_type"], "STUDY_SESSION")
        self.assertEqual(args.kwargs["scheduled_at"], "2026-01-02T10:00")
        self.assertEqual(
            args.kwargs["message"],
            "Your study session is scheduled to start at 2026-01-02T10:15.",
        )

    def test_skips_overdue_tasks(self):
        self.study_planner_repository.list_open_tasks.return_value = [{
            "task_id": 30,
            "title": "Past deadline",
            "due_at": "2025-12-31",
        }]

        result = self.service.process_student_reminders(
            self.db, self.student_id
        )

        self.assertEqual(result["created"], 0)
        self.notification_repository.create_if_missing.assert_not_called()

    def test_skips_sessions_that_have_already_started(self):
        self.study_planner_repository.list_busy_sessions.return_value = [{
            "session_id": 40,
            "status": "PLANNED",
            "scheduled_start": "2026-01-01T07:45",
        }]

        result = self.service.process_student_reminders(
            self.db, self.student_id
        )

        self.assertEqual(result["created"], 0)
        self.notification_repository.create_if_missing.assert_not_called()

    def test_skips_in_progress_sessions_and_invalid_dates(self):
        self.study_planner_repository.list_open_tasks.return_value = [{
            "task_id": 31,
            "title": "Invalid task",
            "due_at": "not-a-date",
        }]
        self.study_planner_repository.list_busy_sessions.return_value = [{
            "session_id": 41,
            "status": "IN_PROGRESS",
            "scheduled_start": "2026-01-02T10:15",
        }]

        result = self.service.process_student_reminders(
            self.db, self.student_id
        )

        self.assertEqual(result["created"], 0)
        self.notification_repository.create_if_missing.assert_not_called()

    def test_duplicate_notifications_are_not_counted_as_created(self):
        self.study_planner_repository.list_open_tasks.return_value = [{
            "task_id": 51,
            "title": "Read Chapter",
            "due_at": "2026-01-03",
        }]
        self.notification_repository.create_if_missing.return_value = False

        result = self.service.process_student_reminders(
            self.db, self.student_id
        )

        self.assertEqual(result["created"], 0)

    def test_dispatches_due_notifications(self):
        self.notification_repository.dispatch_due_notifications.return_value = 2

        result = self.service.process_student_reminders(
            self.db, self.student_id
        )

        self.assertEqual(result["dispatched"], 2)
        self.notification_repository.dispatch_due_notifications.assert_called_once_with(
            self.db,
            student_id=self.student_id,
            now="2026-01-01T08:00",
        )


if __name__ == "__main__":
    unittest.main()
