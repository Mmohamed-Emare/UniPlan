from datetime import datetime

from flask import (
    abort,
    flash,
    g,
    redirect,
    render_template,
    session,
    url_for,
)

from app.blueprints.notifications import notifications_bp
from app.database.connection import get_db
from app.repositories.notification_repository import NotificationRepository
from app.repositories.study_planner_repository import StudyPlannerRepository
from app.services.notification_service import NotificationService


notification_repository = NotificationRepository()
study_planner_repository = StudyPlannerRepository()

notification_service = NotificationService(
    notification_repository,
    study_planner_repository,
)


@notifications_bp.before_request
def require_student_account():
    authenticated_user = getattr(g, "current_user", None)

    if authenticated_user is None:
        return redirect(url_for("auth.login"))

    if authenticated_user.role != "STUDENT":
        abort(403)

    if not study_planner_repository.has_student_profile(
        get_db(),
        authenticated_user.user_id,
    ):
        abort(403)

    session["role"] = "STUDENT"


@notifications_bp.route("/", methods=["GET"])
def index():
    db = get_db()
    student_id = g.current_user.user_id

    processing = notification_service.process_student_reminders(
        db,
        student_id,
    )

    notifications = []
    unread_count = 0

    if processing["available"]:
        notifications = notification_repository.list_notifications(
            db,
            student_id,
        )
        unread_count = notification_repository.count_unread(
            db,
            student_id,
        )

    return render_template(
        "notifications/index.html",
        notifications=notifications,
        unread_count=unread_count,
        processing=processing,
    )


@notifications_bp.route("/<int:notification_id>/read", methods=["POST"])
def mark_as_read(notification_id):
    db = get_db()

    updated = notification_repository.mark_as_read(
        db,
        notification_id=notification_id,
        student_id=g.current_user.user_id,
        read_at=datetime.now().replace(
            second=0,
            microsecond=0,
        ).isoformat(timespec="minutes"),
    )

    if updated:
        flash("Notification marked as read.", "success")
    else:
        flash("Notification was not found or is already read.", "info")

    return redirect(url_for("notifications.index"))


@notifications_bp.route("/read-all", methods=["POST"])
def mark_all_as_read():
    updated = notification_repository.mark_all_as_read(
        get_db(),
        student_id=g.current_user.user_id,
        read_at=datetime.now().replace(
            second=0,
            microsecond=0,
        ).isoformat(timespec="minutes"),
    )

    flash(
        f"{updated} notification(s) marked as read.",
        "success",
    )

    return redirect(url_for("notifications.index"))
