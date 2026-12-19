from datetime import date, datetime, time, timedelta
import sqlite3

from app.repositories.study_planner_repository import (
    StudyPlannerRepository,
)


class StudyPlannerService:
    """
    Coordinates study-plan generation and study-session business rules.

    This service does not execute SQL. All persistence is delegated
    to StudyPlannerRepository.
    """

    WORKDAY_START = time(8, 0)
    WORKDAY_END = time(21, 0)

    SESSION_BLOCK_MINUTES = 60
    BREAK_MINUTES = 15
    MAX_DAILY_STUDY_MINUTES = 180
    MAX_PLAN_DAYS = 90
    RECOVERY_WINDOW_DAYS = 7

    SESSION_STATUSES = {
        "PLANNED",
        "IN_PROGRESS",
        "COMPLETED",
        "MISSED",
        "SKIPPED",
    }

    def __init__(self, repository: StudyPlannerRepository):
        self.repository = repository

    # --------------------------------------------------------
    # Shared helpers
    # --------------------------------------------------------

    @staticmethod
    def _text(value) -> str:
        return str(value or "").strip()

    @staticmethod
    def _now() -> datetime:
        return datetime.now().replace(second=0, microsecond=0)

    @staticmethod
    def _parse_date(value) -> date | None:
        try:
            return date.fromisoformat(str(value).strip())
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _parse_datetime(value) -> datetime | None:
        try:
            parsed = datetime.fromisoformat(str(value).strip())
        except (TypeError, ValueError):
            return None

        # The local prototype stores naive local date/time values.
        if parsed.tzinfo is not None:
            return None

        return parsed.replace(second=0, microsecond=0)

    @staticmethod
    def _format_datetime(value: datetime) -> str:
        return value.isoformat(timespec="minutes")

    @staticmethod
    def _overlaps(
        first_start: datetime,
        first_end: datetime,
        second_start: datetime,
        second_end: datetime,
    ) -> bool:
        return first_start < second_end and second_start < first_end

    @staticmethod
    def _overlaps_meeting(
        start: datetime,
        end: datetime,
        meeting: dict,
    ) -> bool:
        if start.strftime("%A").upper() != str(
            meeting["day_of_week"]
        ).upper():
            return False

        try:
            meeting_start = time.fromisoformat(
                str(meeting["start_time"])
            )
            meeting_end = time.fromisoformat(
                str(meeting["end_time"])
            )
        except (TypeError, ValueError):
            return True

        candidate_start = start.time()
        candidate_end = end.time()

        return (
            candidate_start < meeting_end
            and meeting_start < candidate_end
        )

    def _daily_study_minutes(
        self,
        busy_sessions: list[dict],
        target_day: date,
    ) -> int:

        total_minutes = 0

        for session in busy_sessions:
            start = self._parse_datetime(
                session["scheduled_start"]
            )
            end = self._parse_datetime(
                session["scheduled_end"]
            )

            if (
                start is not None
                and end is not None
                and start.date() == target_day
                and end.date() == target_day
                and end > start
            ):
                total_minutes += int(
                    (end - start).total_seconds() // 60
                )

        return total_minutes

    def _slot_conflict(
        self,
        start: datetime,
        end: datetime,
        meetings: list[dict],
        busy_sessions: list[dict],
    ) -> bool:

        for meeting in meetings:
            if self._overlaps_meeting(start, end, meeting):
                return True

        for session in busy_sessions:
            busy_start = self._parse_datetime(
                session["scheduled_start"]
            )
            busy_end = self._parse_datetime(
                session["scheduled_end"]
            )

            if busy_start is None or busy_end is None:
                continue

            if self._overlaps(
                start,
                end,
                busy_start,
                busy_end,
            ):
                return True

        return False

    # --------------------------------------------------------
    # Student authorization
    # --------------------------------------------------------

    def has_student_profile(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> bool:

        return self.repository.has_student_profile(
            db,
            student_id,
        )

    # --------------------------------------------------------
    # Study-plan retrieval
    # --------------------------------------------------------

    def list_plans(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> list[dict]:

        return self.repository.list_plans(
            db,
            student_id,
        )

    def get_owned_plan(
        self,
        db: sqlite3.Connection,
        plan_id: int,
        student_id: int,
    ) -> dict | None:

        return self.repository.get_owned_plan(
            db,
            plan_id,
            student_id,
        )

    def get_open_tasks(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> list[dict]:

        return self.repository.list_open_tasks(
            db,
            student_id,
        )

    def get_workspace(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> dict:

        return {
            "plans": self.repository.list_plans(
                db,
                student_id,
            ),
            "sessions": self.repository.list_sessions(
                db,
                student_id,
            ),
            "tasks": self.repository.list_open_tasks(
                db,
                student_id,
            ),
        }

    # --------------------------------------------------------
    # Plan input validation
    # --------------------------------------------------------

    def validate_plan_form(
        self,
        form_data,
    ) -> tuple[dict | None, str | None]:

        title = self._text(form_data.get("title"))
        start_date = self._parse_date(
            form_data.get("start_date")
        )
        end_date = self._parse_date(
            form_data.get("end_date")
        )

        if not title:
            title = "Personal Study Plan"

        if len(title) > 150:
            return None, "Plan title must not exceed 150 characters."

        if start_date is None or end_date is None:
            return None, "Enter valid plan start and end dates."

        today = self._now().date()

        if start_date < today:
            return None, "A study plan cannot start in the past."

        if end_date < start_date:
            return None, "The plan end date must follow its start date."

        if (end_date - start_date).days + 1 > self.MAX_PLAN_DAYS:
            return (
                None,
                f"A study plan cannot exceed {self.MAX_PLAN_DAYS} days.",
            )

        return {
            "title": title,
            "start_date": start_date,
            "end_date": end_date,
        }, None

    # --------------------------------------------------------
    # Automatic study-plan generation
    # --------------------------------------------------------

    def _find_generation_slot(
        self,
        *,
        day,
        duration_minutes,
        meetings,
        busy_sessions,
        daily_minutes,
        daily_limit,
        availability,
        preferred_start,
        preferred_end,
    ):
        if daily_minutes + duration_minutes > daily_limit:
            return None

        day_rows = [
            row for row in availability
            if row["day_of_week"] == day.weekday()
        ]

        if availability:
            windows = [
                (time.fromisoformat(row["start_time"]),
                 time.fromisoformat(row["end_time"]))
                for row in day_rows
                if row["availability_type"] == "AVAILABLE"
            ]
        else:
            windows = [(
                preferred_start or self.WORKDAY_START,
                preferred_end or self.WORKDAY_END,
            )]

        for window_start, window_end in windows:
            if preferred_start:
                window_start = max(window_start, preferred_start)
            if preferred_end:
                window_end = min(window_end, preferred_end)

            if window_start >= window_end:
                continue

            start_at = datetime.combine(day, window_start)

            if day == self._now().date():
                start_at = max(
                    start_at,
                    self._now() + timedelta(minutes=30),
                )

            minutes = start_at.hour * 60 + start_at.minute
            minutes = ((minutes + 14) // 15) * 15
            end_minutes = window_end.hour * 60 + window_end.minute

            while minutes + duration_minutes <= end_minutes:
                candidate_start = datetime.combine(
                    day, time(minutes // 60, minutes % 60)
                )
                candidate_end = candidate_start + timedelta(
                    minutes=duration_minutes
                )

                blocked = False
                for row in day_rows:
                    if row["availability_type"] == "UNAVAILABLE":
                        blocked_start = time.fromisoformat(row["start_time"])
                        blocked_end = time.fromisoformat(row["end_time"])

                        if (
                            candidate_start.time() < blocked_end
                            and blocked_start < candidate_end.time()
                        ):
                            blocked = True
                            break

                if not blocked and not self._slot_conflict(
                    candidate_start, candidate_end, meetings, busy_sessions
                ):
                    return candidate_start, candidate_end

                minutes += 15

        return None

    def generate_plan(
        self,
        db: sqlite3.Connection,
        student_id: int,
        form_data,
        preview_only: bool = False,
    ) -> tuple[dict | None, str | None]:

        plan_input, error = self.validate_plan_form(form_data)

        if error:
            return None, error

        preferences = self.repository.get_student_preferences(
            db, student_id
        )
        availability = self.repository.list_student_availability(
            db, student_id
        )

        session_minutes = int(preferences["preferred_session_minutes"])
        break_minutes = int(preferences["preferred_break_minutes"])
        daily_limit = int(preferences["max_daily_study_minutes"])

        preferred_start = (
            time.fromisoformat(preferences["preferred_study_start"])
            if preferences["preferred_study_start"] else None
        )
        preferred_end = (
            time.fromisoformat(preferences["preferred_study_end"])
            if preferences["preferred_study_end"] else None
        )

        tasks = self.repository.list_open_tasks(
            db,
            student_id,
        )

        if not tasks:
            return (
                None,
                "Create at least one open personal task before generating a study plan.",
            )

        meetings = self.repository.list_selected_timetable_meetings(
            db,
            student_id,
        )

        busy_sessions = self.repository.list_busy_sessions(
            db,
            student_id,
        )

        daily_minutes = {}

        # Existing planned sessions count toward the daily study limit.
        for existing_session in busy_sessions:
            existing_start = self._parse_datetime(
                existing_session["scheduled_start"]
            )

            if existing_start is not None:
                existing_day = existing_start.date()
                daily_minutes[existing_day] = (
                    self._daily_study_minutes(
                        busy_sessions,
                        existing_day,
                    )
                )

        generated_sessions = []
        unscheduled_tasks = []

        plan_start = plan_input["start_date"]
        plan_end = plan_input["end_date"]

        for task in tasks:
            remaining = (
                int(task["estimated_minutes"])
                if task["estimated_minutes"]
                else session_minutes
            )

            task_due_date = self._parse_date(task["due_at"])

            last_day = plan_end
            if task_due_date is not None:
                last_day = min(last_day, task_due_date)

            task_sessions = []

            while remaining > 0:
                block_minutes = min(session_minutes, remaining)

                selected_slot = None

                for day_offset in range(
                    (last_day - plan_start).days + 1
                ):
                    candidate_day = plan_start + timedelta(
                        days=day_offset
                    )

                    minutes_used = daily_minutes.get(
                        candidate_day,
                        0,
                    )

                    selected_slot = self._find_generation_slot(
                        day=candidate_day,
                        duration_minutes=block_minutes,
                        meetings=meetings,
                        busy_sessions=busy_sessions,
                        daily_minutes=minutes_used,
                        daily_limit=daily_limit,
                        availability=availability,
                        preferred_start=preferred_start,
                        preferred_end=preferred_end,
                    )

                    if selected_slot is not None:
                        break

                if selected_slot is None:
                    break

                session_start, session_end = selected_slot

                new_session = {
                    "course_id": task["course_id"],
                    "task_id": task["task_id"],
                    "title": f"Study: {task['title']}",
                    "scheduled_start": self._format_datetime(
                        session_start
                    ),
                    "scheduled_end": self._format_datetime(
                        session_end
                    ),
                    "notes": (
                        "Generated from an open personal task. "
                        "Review and adjust this session as needed."
                    ),
                }

                task_sessions.append(new_session)
                generated_sessions.append(new_session)

                daily_minutes[session_start.date()] = (
                    daily_minutes.get(session_start.date(), 0)
                    + block_minutes
                )

                # Reserve the session and its break while generating.
                busy_sessions.append({
                    "scheduled_start": new_session["scheduled_start"],
                    "scheduled_end": self._format_datetime(
                        session_end
                        + timedelta(minutes=break_minutes)
                    ),
                    "status": "PLANNED",
                })

                remaining -= block_minutes

            if remaining > 0:
                unscheduled_tasks.append(task["title"])

        if not generated_sessions:
            return (
                None,
                "No available study slots were found in the selected period.",
            )

        preview = {
            "student_id": student_id,
            "title": plan_input["title"],
            "start_date": plan_start.isoformat(),
            "end_date": plan_end.isoformat(),
            "sessions": generated_sessions,
            "sessions_created": len(generated_sessions),
            "unscheduled_tasks": unscheduled_tasks,
        }

        if preview_only:
            return preview, None

        created_at = self._format_datetime(self._now())

        try:
            plan_id = self.repository.create_plan_with_sessions(
                db,
                student_id=student_id,
                title=plan_input["title"],
                start_date=plan_start.isoformat(),
                end_date=plan_end.isoformat(),
                created_at=created_at,
                sessions=generated_sessions,
            )
        except sqlite3.Error:
            return None, "The study plan could not be saved."

        return {
            "plan_id": plan_id,
            "sessions_created": len(generated_sessions),
            "unscheduled_tasks": unscheduled_tasks,
        }, None

    def accept_plan_preview(self, db, student_id, preview):
        if preview.get("student_id") != student_id:
            return None, "Invalid study plan preview."

        sessions = preview.get("sessions")

        if not isinstance(sessions, list) or not sessions:
            return None, "The study plan preview is empty."

        try:
            plan_id = self.repository.create_plan_with_sessions(
                db,
                student_id=student_id,
                title=preview["title"],
                start_date=preview["start_date"],
                end_date=preview["end_date"],
                created_at=self._format_datetime(self._now()),
                sessions=sessions,
            )
        except (KeyError, sqlite3.Error):
            return None, "The study plan could not be saved."

        return {
            "plan_id": plan_id,
            "sessions_created": len(sessions),
            "unscheduled_tasks": preview.get("unscheduled_tasks", []),
        }, None

    def archive_plan(
        self,
        db: sqlite3.Connection,
        plan_id: int,
        student_id: int,
    ) -> bool:

        return self.repository.archive_plan(
            db,
            plan_id,
            student_id,
        )

    # --------------------------------------------------------
    # Session retrieval
    # --------------------------------------------------------

    def list_sessions(
        self,
        db: sqlite3.Connection,
        student_id: int,
        *,
        plan_id: int | None = None,
    ) -> list[dict]:

        return self.repository.list_sessions(
            db,
            student_id,
            plan_id=plan_id,
        )

    def get_owned_session(
        self,
        db: sqlite3.Connection,
        session_id: int,
        student_id: int,
    ) -> dict | None:

        return self.repository.get_owned_session(
            db,
            session_id,
            student_id,
        )

    # --------------------------------------------------------
    # Session validation
    # --------------------------------------------------------

    def _validate_session_input(
        self,
        db: sqlite3.Connection,
        *,
        student_id: int,
        plan: dict,
        form_data,
        exclude_session_id: int | None = None,
    ) -> tuple[dict | None, str | None]:

        title = self._text(form_data.get("title"))
        start = self._parse_datetime(
            form_data.get("scheduled_start")
        )
        end = self._parse_datetime(
            form_data.get("scheduled_end")
        )

        if not title:
            return None, "Enter a session title."

        if len(title) > 150:
            return None, "Session title must not exceed 150 characters."

        if start is None or end is None:
            return None, "Enter valid session start and end times."

        if end <= start:
            return None, "Session end time must follow its start time."

        if start.date() != end.date():
            return None, "A study session must start and end on the same day."

        duration = int((end - start).total_seconds() // 60)

        if duration < 15 or duration > 480:
            return None, "A study session must be between 15 minutes and 8 hours."

        if start <= self._now():
            return None, "A planned study session must be in the future."

        plan_start = self._parse_date(plan["start_date"])
        plan_end = self._parse_date(plan["end_date"])

        if (
            plan_start is None
            or plan_end is None
            or start.date() < plan_start
            or start.date() > plan_end
        ):
            return None, "The session must fall within its study plan dates."

        if (
            start.time() < self.WORKDAY_START
            or end.time() > self.WORKDAY_END
        ):
            return (
                None,
                "Study sessions must be scheduled between 8:00 AM and 9:00 PM.",
            )

        raw_course_id = self._text(
            form_data.get("course_id")
        )
        raw_task_id = self._text(
            form_data.get("task_id")
        )

        course_id = None
        task_id = None
        task = None

        if raw_course_id:
            try:
                course_id = int(raw_course_id)
            except ValueError:
                return None, "Select a valid course."

            if self.repository.get_active_course(
                db,
                course_id,
            ) is None:
                return None, "The selected course is unavailable."

        if raw_task_id:
            try:
                task_id = int(raw_task_id)
            except ValueError:
                return None, "Select a valid personal task."

            task = self.repository.get_owned_task(
                db,
                task_id,
                student_id,
            )

            if task is None:
                return None, "The selected task does not belong to your account."

            if task["course_id"] is not None:
                if course_id is None:
                    course_id = task["course_id"]
                elif course_id != task["course_id"]:
                    return (
                        None,
                        "The selected course does not match the task's course.",
                    )

        meetings = self.repository.list_selected_timetable_meetings(
            db,
            student_id,
        )

        busy_sessions = self.repository.list_busy_sessions(
            db,
            student_id,
            exclude_session_id=exclude_session_id,
        )

        if self._slot_conflict(
            start,
            end,
            meetings,
            busy_sessions,
        ):
            return (
                None,
                "This time conflicts with a class or another planned study session.",
            )

        daily_load = self._daily_study_minutes(
            busy_sessions,
            start.date(),
        )

        if daily_load + duration > self.MAX_DAILY_STUDY_MINUTES:
            return (
                None,
                "The session would exceed the daily study limit of 3 hours.",
            )

        return {
            "title": title,
            "course_id": course_id,
            "task_id": task_id,
            "scheduled_start": self._format_datetime(start),
            "scheduled_end": self._format_datetime(end),
            "notes": self._text(form_data.get("notes")) or None,
        }, None

    # --------------------------------------------------------
    # Create and edit sessions
    # --------------------------------------------------------

    def create_session(
        self,
        db: sqlite3.Connection,
        student_id: int,
        plan_id: int,
        form_data,
    ) -> tuple[int | None, str | None]:

        plan = self.repository.get_owned_plan(
            db,
            plan_id,
            student_id,
        )

        if plan is None:
            return None, "Study plan not found."

        if plan["status"] != "ACTIVE":
            return None, "An archived study plan cannot receive new sessions."

        session_input, error = self._validate_session_input(
            db,
            student_id=student_id,
            plan=plan,
            form_data=form_data,
        )

        if error:
            return None, error

        try:
            session_id = self.repository.create_session(
                db,
                plan_id=plan_id,
                course_id=session_input["course_id"],
                task_id=session_input["task_id"],
                title=session_input["title"],
                scheduled_start=session_input["scheduled_start"],
                scheduled_end=session_input["scheduled_end"],
                notes=session_input["notes"],
                created_at=self._format_datetime(self._now()),
            )
        except sqlite3.Error:
            return None, "The study session could not be saved."

        return session_id, None

    def update_session(
        self,
        db: sqlite3.Connection,
        student_id: int,
        session_id: int,
        form_data,
    ) -> tuple[bool, str | None]:

        current = self.repository.get_owned_session(
            db,
            session_id,
            student_id,
        )

        if current is None:
            return False, "Study session not found."

        if current["status"] != "PLANNED":
            return False, "Only planned sessions can be edited."

        plan = self.repository.get_owned_plan(
            db,
            current["plan_id"],
            student_id,
        )

        if plan is None or plan["status"] != "ACTIVE":
            return False, "The study plan is not active."

        session_input, error = self._validate_session_input(
            db,
            student_id=student_id,
            plan=plan,
            form_data=form_data,
            exclude_session_id=session_id,
        )

        if error:
            return False, error

        try:
            updated = self.repository.update_session(
                db,
                session_id=session_id,
                student_id=student_id,
                course_id=session_input["course_id"],
                task_id=session_input["task_id"],
                title=session_input["title"],
                scheduled_start=session_input["scheduled_start"],
                scheduled_end=session_input["scheduled_end"],
                notes=session_input["notes"],
            )
        except sqlite3.Error:
            return False, "The study session could not be updated."

        return updated, None if updated else "Study session not found."

    # --------------------------------------------------------
    # Session status and progress
    # --------------------------------------------------------

    def update_session_status(
        self,
        db: sqlite3.Connection,
        student_id: int,
        session_id: int,
        raw_status: str,
        form_data,
    ) -> tuple[bool, str | None]:

        session = self.repository.get_owned_session(
            db,
            session_id,
            student_id,
        )

        if session is None:
            return False, "Study session not found."

        new_status = self._text(raw_status).upper()

        if new_status not in self.SESSION_STATUSES:
            return False, "Select a valid session status."

        allowed_transitions = {
            "PLANNED": {
                "IN_PROGRESS",
                "COMPLETED",
                "MISSED",
                "SKIPPED",
            },
            "IN_PROGRESS": {
                "COMPLETED",
                "MISSED",
                "SKIPPED",
            },
        }

        if new_status not in allowed_transitions.get(
            session["status"],
            set(),
        ):
            return False, "This session status cannot be changed."

        actual_start = None
        actual_end = None

        if new_status == "MISSED":
            scheduled_end = self._parse_datetime(
                session["scheduled_end"]
            )

            if scheduled_end is None or scheduled_end > self._now():
                return (
                    False,
                    "A study session cannot be marked as missed before it ends.",
                )

        if new_status == "IN_PROGRESS":
            scheduled_start = self._parse_datetime(
                session["scheduled_start"]
            )

            if scheduled_start is None or scheduled_start > self._now():
                return (
                    False,
                    "A future study session cannot be started.",
                )

            actual_start = self._format_datetime(self._now())

        elif new_status == "COMPLETED":
            actual_start = self._parse_datetime(
                form_data.get("actual_start")
            )
            actual_end = self._parse_datetime(
                form_data.get("actual_end")
            )

            if actual_start is None or actual_end is None:
                return (
                    False,
                    "Enter the actual start and end times to complete this session.",
                )

            if actual_end <= actual_start:
                return False, "Actual end time must follow actual start time."

            if actual_end > self._now():
                return False, "Actual session end time cannot be in the future."

            if actual_start.date() != actual_end.date():
                return False, "Actual session times must be on the same day."

        notes = self._text(form_data.get("notes"))
        if not notes:
            notes = session["notes"]

        try:
            updated = self.repository.update_session_status(
                db,
                session_id=session_id,
                student_id=student_id,
                status=new_status,
                actual_start=(
                    self._format_datetime(actual_start)
                    if actual_start else None
                ),
                actual_end=(
                    self._format_datetime(actual_end)
                    if actual_end else None
                ),
                notes=notes,
            )
        except sqlite3.Error:
            return False, "The study session status could not be saved."

        return updated, None if updated else "Study session not found."

    # --------------------------------------------------------
    # Delete a planned session
    # --------------------------------------------------------

    def delete_session(
        self,
        db: sqlite3.Connection,
        session_id: int,
        student_id: int,
    ) -> tuple[bool, str | None]:

        session = self.repository.get_owned_session(
            db,
            session_id,
            student_id,
        )

        if session is None:
            return False, "Study session not found."

        if session["status"] != "PLANNED":
            return False, "Only planned sessions can be deleted."

        try:
            deleted = self.repository.delete_session(
                db,
                session_id,
                student_id,
            )
        except sqlite3.Error:
            return False, "The study session could not be deleted."

        return deleted, None if deleted else "Study session not found."

    # --------------------------------------------------------
    # Missed-session recovery suggestions
    # --------------------------------------------------------

    def suggest_recovery(
        self,
        db: sqlite3.Connection,
        session_id: int,
        student_id: int,
    ) -> tuple[list[dict] | None, str | None]:

        missed = self.repository.get_owned_session(
            db,
            session_id,
            student_id,
        )

        if missed is None:
            return None, "Study session not found."

        if missed["status"] != "MISSED":
            return None, "Only a missed session can be rescheduled."

        old_start = self._parse_datetime(
            missed["scheduled_start"]
        )
        old_end = self._parse_datetime(
            missed["scheduled_end"]
        )

        if old_start is None or old_end is None:
            return None, "The original session time is invalid."

        duration = int(
            (old_end - old_start).total_seconds() // 60
        )

        plan = self.repository.get_owned_plan(
            db,
            missed["plan_id"],
            student_id,
        )

        if plan is None or plan["status"] != "ACTIVE":
            return None, "The original study plan is not active."

        plan_start = self._parse_date(plan["start_date"])
        plan_end = self._parse_date(plan["end_date"])

        if plan_start is None or plan_end is None:
            return None, "The original study-plan dates are invalid."

        meetings = self.repository.list_selected_timetable_meetings(
            db,
            student_id,
        )

        busy_sessions = self.repository.list_busy_sessions(
            db,
            student_id,
            exclude_session_id=session_id,
        )

        suggestions = []
        now = self._now()
        first_day = max(now.date(), plan_start)
        last_day = min(
            now.date() + timedelta(
                days=self.RECOVERY_WINDOW_DAYS - 1
            ),
            plan_end,
        )

        if first_day > last_day:
            return (
                [],
                "The original study plan has no remaining dates for recovery.",
            )

        for day_offset in range((last_day - first_day).days + 1):
            candidate_day = first_day + timedelta(days=day_offset)

            daily_study_minutes = self._daily_study_minutes(
                busy_sessions,
                candidate_day,
            )

            minutes = self.WORKDAY_START.hour * 60

            if candidate_day == first_day:
                earliest = now + timedelta(minutes=15)
                minutes = max(
                    minutes,
                    earliest.hour * 60 + earliest.minute,
                )
                minutes = ((minutes + 14) // 15) * 15

            while minutes < (
                self.WORKDAY_END.hour * 60
                + self.WORKDAY_END.minute
            ):
                start = datetime.combine(
                    candidate_day,
                    time(minutes // 60, minutes % 60),
                )
                end = start + timedelta(minutes=duration)

                if end.time() > self.WORKDAY_END:
                    break

                if (
                    daily_study_minutes + duration
                    > self.MAX_DAILY_STUDY_MINUTES
                ):
                    break

                if not self._slot_conflict(
                    start,
                    end,
                    meetings,
                    busy_sessions,
                ):
                    suggestions.append({
                        "scheduled_start": self._format_datetime(start),
                        "scheduled_end": self._format_datetime(end),
                    })

                    # Count study time, excluding the conflict-prevention break.
                    daily_study_minutes += duration

                    busy_sessions.append({
                        "scheduled_start": self._format_datetime(start),
                        "scheduled_end": self._format_datetime(
                            end + timedelta(minutes=self.BREAK_MINUTES)
                        ),
                        "status": "PLANNED",
                    })

                    if len(suggestions) >= 5:
                        return suggestions, None

                minutes += 15

        if not suggestions:
            return (
                [],
                "No available recovery slots were found in the next seven days.",
            )

        return suggestions, None

    def approve_recovery(
        self,
        db: sqlite3.Connection,
        session_id: int,
        student_id: int,
        selected_start: str,
    ) -> tuple[int | None, str | None]:

        missed = self.repository.get_owned_session(
            db,
            session_id,
            student_id,
        )

        if missed is None:
            return None, "Study session not found."

        if missed["status"] != "MISSED":
            return None, "Only a missed session can be rescheduled."

        old_start = self._parse_datetime(
            missed["scheduled_start"]
        )
        old_end = self._parse_datetime(
            missed["scheduled_end"]
        )
        new_start = self._parse_datetime(selected_start)

        if old_start is None or old_end is None or new_start is None:
            return None, "The selected recovery time is invalid."

        duration = old_end - old_start
        new_end = new_start + duration

        plan = self.repository.get_owned_plan(
            db,
            missed["plan_id"],
            student_id,
        )

        if plan is None or plan["status"] != "ACTIVE":
            return None, "The original study plan is not active."

        form_data = {
            "title": f"{missed['title']} (Recovery)",
            "course_id": (
                str(missed["course_id"])
                if missed["course_id"] is not None else ""
            ),
            "task_id": (
                str(missed["task_id"])
                if missed["task_id"] is not None else ""
            ),
            "scheduled_start": self._format_datetime(new_start),
            "scheduled_end": self._format_datetime(new_end),
            "notes": f"Approved recovery for missed session #{session_id}.",
        }

        # Re-run all ownership and time-conflict checks at approval time.
        return self.create_session(
            db,
            student_id,
            missed["plan_id"],
            form_data,
        )
