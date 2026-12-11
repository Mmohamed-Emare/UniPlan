from flask import (
    Blueprint,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from app.database.connection import get_db
from app.services.timetable_dependencies import timetable_service


timetable_bp = Blueprint("timetable", __name__)


# ============================================================
# STUDENT AUTHORIZATION
# ============================================================

@timetable_bp.before_request
def require_student_account():
    """
    Protect the Schedule Lab.

    The application-level authentication hook validates the
    active account and exposes it through g.current_user.
    """

    authenticated_user = getattr(g, "current_user", None)

    if authenticated_user is None:
        return redirect(url_for("auth.login"))

    role = str(authenticated_user.role).strip().upper()

    if role != "STUDENT":
        return (
            "This page is available to student accounts only.",
            403,
        )

    session["role"] = "STUDENT"

    return None


# ============================================================
# PAGE RENDERING
# ============================================================

def _render_empty_schedule(
    semester,
    error: str,
):
    """Render the Schedule Lab when planning data is unavailable."""

    return render_template(
        "timetable/schedule_lab.html",
        semester=semester,
        courses=[],
        alternatives=[],
        alternative_details={},
        total_required_components=0,
        can_generate=False,
        error=error,
    )


def _redirect_with_result(result):
    """Display a service result and return to the Schedule Lab."""

    flash(result.message, result.category)

    return redirect(url_for("timetable.schedule_lab"))


# ============================================================
# SCHEDULE LAB
# ============================================================

@timetable_bp.route("/timetable", methods=["GET", "POST"])
def schedule_lab():

    db = get_db()
    student_id = g.current_user.user_id

    # --------------------------------------------------------
    # Current semester
    # --------------------------------------------------------

    semester = timetable_service.get_current_semester(db)

    if semester is None:
        return _render_empty_schedule(
            semester=None,
            error="No current semester is configured.",
        )

    # --------------------------------------------------------
    # Student course plan
    # --------------------------------------------------------

    plan_id = timetable_service.get_student_plan(
        db,
        student_id,
        semester.semester_id,
    )

    if plan_id is None:
        return _render_empty_schedule(
            semester=semester,
            error="Add courses to My Plan before creating a timetable.",
        )

    # --------------------------------------------------------
    # Automatic cleanup of expired alternatives
    # --------------------------------------------------------

    if request.method == "GET":
        expired_count = (
            timetable_service.cleanup_expired_options(
                db,
                plan_id,
            )
        )

        if expired_count:
            flash(
                (
                    f"{expired_count} unselected timetable option(s) "
                    "expired and were removed after "
                    f"{timetable_service.unselected_option_ttl_hours} hours."
                ),
                "warning",
            )

    # --------------------------------------------------------
    # POST actions
    # --------------------------------------------------------

    if request.method == "POST":

        action = (
            request.form.get("action", "")
            .strip()
            .lower()
        )

        if action == "generate":
            result = timetable_service.generate_auto_options(
                db,
                student_id=student_id,
                semester_id=semester.semester_id,
                plan_id=plan_id,
            )

            return _redirect_with_result(result)

        if action == "create":
            result = timetable_service.create_manual_option(
                db,
                student_id=student_id,
                semester_id=semester.semester_id,
                plan_id=plan_id,
                name=request.form.get("name", ""),
                component_selections=request.form,
            )

            return _redirect_with_result(result)

        if action == "select":
            result = timetable_service.select_timetable(
                db,
                student_id=student_id,
                semester_id=semester.semester_id,
                plan_id=plan_id,
                raw_timetable_id=request.form.get("timetable_id", ""),
            )

            return _redirect_with_result(result)

        flash("Unknown Schedule Lab action.", "error")

        return redirect(url_for("timetable.schedule_lab"))

    # --------------------------------------------------------
    # Schedule Lab page data
    # --------------------------------------------------------

    page_data = timetable_service.get_page_data(
        db,
        student_id,
        semester.semester_id,
        plan_id,
    )

    return render_template(
        "timetable/schedule_lab.html",
        semester=semester,
        courses=page_data.courses,
        alternatives=page_data.alternatives,
        alternative_details=page_data.alternative_details,
        total_required_components=page_data.total_required_components,
        can_generate=page_data.can_generate,
        error=None,
    )
