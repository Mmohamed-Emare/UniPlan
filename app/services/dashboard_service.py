import sqlite3
from datetime import datetime, timezone

from app.models.student_dashboard import StudentDashboard
from app.repositories.dashboard_repository import DashboardRepository


class DashboardService:
    """Coordinates dashboard data retrieval and business calculations."""

    def __init__(self, dashboard_repository: DashboardRepository):
        self.dashboard_repository = dashboard_repository

    @staticmethod
    def calculate_gpa(gpa_rows: list[dict]) -> float | None:
        """Calculate GPA using the latest entry per course and semester."""

        latest_gpa_entries = {}

        for row in gpa_rows:
            key = (row["course_id"], row["semester_id"])

            if key not in latest_gpa_entries:
                latest_gpa_entries[key] = row

        total_weighted_points = 0
        total_credits = 0

        for row in latest_gpa_entries.values():
            credits = row["credits"] or 0
            grade_points = row["grade_points"]

            if grade_points is not None and credits > 0:
                total_weighted_points += (
                    float(grade_points) * float(credits)
                )
                total_credits += float(credits)

        if total_credits <= 0:
            return None

        return total_weighted_points / total_credits

    def build_dashboard(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> StudentDashboard | None:

        repository = self.dashboard_repository

        profile = repository.get_student_profile(db, student_id)

        if profile is None or profile["student_number"] is None:
            return None

        current_semester = repository.get_current_semester(db)

        semester_id = (
            current_semester["semester_id"]
            if current_semester is not None
            else None
        )

        courses = []
        weekly_schedule = []
        upcoming_assignments = []
        active_timetable = None
        plan_id = None

        if semester_id is not None:
            latest_plan = repository.get_latest_plan(
                db,
                student_id,
                semester_id,
            )

            if latest_plan is not None:
                plan_id = latest_plan["plan_id"]

                active_timetable = repository.get_selected_timetable(
                    db,
                    plan_id,
                )

            if active_timetable is not None:
                courses = repository.get_timetable_courses(
                    db,
                    active_timetable["timetable_id"],
                )

                weekly_schedule = repository.get_timetable_schedule(
                    db,
                    active_timetable["timetable_id"],
                )

            elif plan_id is not None:
                # Preserve the previous fallback to the manually selected My Plan.
                courses = repository.get_plan_courses(db, plan_id)

                weekly_schedule = repository.get_plan_schedule(
                    db,
                    plan_id,
                )

            upcoming_assignments = repository.get_upcoming_assignments(
                db,
                semester_id,
                plan_id,
                datetime.now(timezone.utc).isoformat(),
            )

        task_counts = repository.get_task_counts(db, student_id)
        recent_tasks = repository.get_recent_tasks(db, student_id)

        gpa_rows = repository.get_gpa_entries(db, student_id)
        calculated_gpa = self.calculate_gpa(gpa_rows)

        dashboard_stats = {
            "course_count": len(courses),
            "weekly_sessions": len(weekly_schedule),
            "gpa": calculated_gpa,
            "pending_tasks": task_counts["pending"] or 0,
            "upcoming_assignments": len(upcoming_assignments),
        }

        return StudentDashboard(
            profile=profile,
            current_semester=current_semester,
            active_timetable=active_timetable,
            dashboard_stats=dashboard_stats,
            task_counts=task_counts,
            recent_tasks=recent_tasks,
            courses=courses,
            weekly_schedule=weekly_schedule,
            upcoming_assignments=upcoming_assignments,
        )
