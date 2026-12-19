from datetime import datetime, time, timedelta
import sqlite3

from app.repositories.notification_repository import (
    NotificationRepository,
)
from app.repositories.study_planner_repository import (
    StudyPlannerRepository,
)


class NotificationService:
    """Coordinates student in-app reminder generation and delivery."""

    SESSION_REMINDER_MINUTES = 15
    TASK_REMINDER_TIME = time(9, 0)

    def __init__(
        self,
        notification_repository: NotificationRepository,
        study_planner_repository: StudyPlannerRepository,
    ):
        self.notification_repository = notification_repository
        self.study_planner_repository = study_planner_repository

    @staticmethod
    def _now() -> datetime:
        """Use the application's local naive datetime convention."""

        return datetime.now().replace(second=0, microsecond=0)

    @staticmethod
    def _format_datetime(value: datetime) -> str:
        return value.isoformat(timespec="minutes")

    @staticmethod
    def _parse_datetime(value) -> datetime | None:
        try:
            parsed = datetime.fromisoformat(str(value).strip())
        except (TypeError, ValueError):
            return None

        if parsed.tzinfo is not None:
            return None

        return parsed.replace(second=0, microsecond=0)

    @staticmethod
    def _parse_date(value):
        try:
            return datetime.strptime(
                str(value).strip(),
                "%Y-%m-%d",
            ).date()
        except (TypeError, ValueError):
            return None

    def process_student_reminders(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> dict:
        """
        Generate and dispatch reminders for one authenticated student.

        Returns counts useful for tests and monitoring.
        """

        result = {
            "available": False,
            "enabled": False,
            "created": 0,
            "dispatched": 0,
            "cancelled": 0,
        }

        if not self.notification_repository.is_available(db):
            return result

        result["available"] = True

        if not self.notification_repository.get_reminders_enabled(
            db,
            student_id,
        ):
            result["cancelled"] = (
                self.notification_repository.cancel_pending_notifications(
                    db,
                    student_id,
                )
            )
            return result

        result["enabled"] = True

        now = self._now()
        now_text = self._format_datetime(now)

        result["created"] += self._create_task_reminders(
            db,
            student_id,
            now,
        )

        result["created"] += self._create_session_reminders(
            db,
            student_id,
            now,
        )

        result["dispatched"] = (
            self.notification_repository.dispatch_due_notifications(
                db,
                student_id=student_id,
                now=now_text,
            )
        )

        return result

    def _create_task_reminders(
        self,
        db: sqlite3.Connection,
        student_id: int,
        now: datetime,
    ) -> int:
        tasks = self.study_planner_repository.list_open_tasks(
            db,
            student_id,
        )

        created = 0

        for task in tasks:
            due_date = self._parse_date(task.get("due_at"))

            if due_date is None or due_date < now.date():
                continue

            scheduled_at = datetime.combine(
                due_date,
                self.TASK_REMINDER_TIME,
            )

            created_at = self._format_datetime(now)

            if self.notification_repository.create_if_missing(
                db,
                student_id=student_id,
                title="Task deadline reminder",
                message=(
                    f"Your task '{task['title']}' is due on "
                    f"{due_date.isoformat()}."
                ),
                notification_type="TASK_DEADLINE",
                related_entity_type="PERSONAL_TASK",
                related_entity_id=task["task_id"],
                scheduled_at=self._format_datetime(scheduled_at),
                created_at=created_at,
            ):
                created += 1

        return created

    def _create_session_reminders(
        self,
        db: sqlite3.Connection,
        student_id: int,
        now: datetime,
    ) -> int:
        sessions = self.study_planner_repository.list_busy_sessions(
            db,
            student_id,
        )

        created = 0

        for study_session in sessions:
            if study_session.get("status") != "PLANNED":
                continue

            scheduled_start = self._parse_datetime(
                study_session.get("scheduled_start")
            )

            if scheduled_start is None or scheduled_start <= now:
                continue

            reminder_at = scheduled_start - timedelta(
                minutes=self.SESSION_REMINDER_MINUTES
            )

            created_at = self._format_datetime(now)

            if self.notification_repository.create_if_missing(
                db,
                student_id=student_id,
                title="Upcoming study session",
                message=(
                    "Your study session is scheduled to start at "
                    f"{scheduled_start.isoformat(timespec='minutes')}."
                ),
                notification_type="STUDY_SESSION",
                related_entity_type="STUDY_SESSION",
                related_entity_id=study_session["session_id"],
                scheduled_at=self._format_datetime(reminder_at),
                created_at=created_at,
            ):
                created += 1

        return created
