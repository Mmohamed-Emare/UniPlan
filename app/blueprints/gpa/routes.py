import sqlite3

from flask import (
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from app.database.connection import get_db
from app.blueprints.gpa import gpa_bp
from app.services.gpa_dependencies import gpa_service


# ============================================================
# STUDENT AUTHORIZATION
# ============================================================

@gpa_bp.before_request
def require_gpa_student():
    """
    Protect the GPA Calculator.

    The application-level authentication hook validates the
    active account and exposes it through g.current_user.

    GPAService checks student-profile eligibility.
    """

    authenticated_user = getattr(g, "current_user", None)

    if authenticated_user is None:
        return redirect(url_for("auth.login"))

    role = str(authenticated_user.role).strip().upper()

    if role != "STUDENT":
        abort(403)

    student_id = authenticated_user.user_id

    if not gpa_service.has_student_profile(
        get_db(),
        student_id,
    ):
        abort(403)

    session["role"] = "STUDENT"


# ============================================================
# GPA CALCULATOR PAGE
# ============================================================

@gpa_bp.route("/", methods=["GET"])
def calculator():

    db = get_db()
    student_id = g.current_user.user_id

    calculator_data = gpa_service.build_calculator(
        db,
        student_id,
        request.args.get("semester_id"),
    )

    return render_template(
        "gpa/calculator.html",

        semesters=calculator_data.semesters,
        courses=calculator_data.courses,
        grade_scales=calculator_data.grade_scales,

        selected_semester=calculator_data.selected_semester,
        selected_semester_id=calculator_data.selected_semester_id,

        entries=calculator_data.entries,

        semester_gpa=calculator_data.semester_summary.gpa,
        semester_credits=calculator_data.semester_summary.credits,

        cumulative_gpa=calculator_data.cumulative_summary.gpa,
        cumulative_credits=calculator_data.cumulative_summary.credits,

        grade_scale_available=calculator_data.grade_scale_available,
    )


# ============================================================
# SAVE OR UPDATE GPA ENTRY
# ============================================================

@gpa_bp.route("/save", methods=["POST"])
def save_entry():

    db = get_db()
    student_id = g.current_user.user_id

    entry_input, error = gpa_service.validate_entry_form(
        db,
        request.form,
    )

    semester_id = gpa_service.parse_int(
        request.form.get("semester_id")
    )

    if error:

        flash(error, "error")

        # Preserve the original redirect behavior for invalid IDs
        # and nonexistent semesters.
        if error in {
            "Select a valid course and semester.",
            "The selected semester does not exist.",
        }:
            return redirect(url_for("gpa.calculator"))

        if semester_id is None:
            return redirect(url_for("gpa.calculator"))

        return redirect(
            url_for(
                "gpa.calculator",
                semester_id=semester_id,
            )
        )

    try:
        operation, course_code = gpa_service.save_entry(
            db,
            student_id,
            entry_input,
        )

    except sqlite3.IntegrityError:
        flash(
            "The GPA entry could not be saved because of a database constraint.",
            "error",
        )

        return redirect(
            url_for(
                "gpa.calculator",
                semester_id=semester_id,
            )
        )

    if operation == "course_missing":
        flash(
            "The selected course does not exist or is inactive.",
            "error",
        )

    elif operation == "semester_missing":
        flash(
            "The selected semester does not exist.",
            "error",
        )

        return redirect(url_for("gpa.calculator"))

    elif operation == "scale_missing":

        input_type = str(
            request.form.get("input_type", "")
        ).strip().upper()

        if input_type == "NUMERIC":
            flash(
                "No configured GPA scale range matches this score. "
                "Contact the administrator.",
                "error",
            )
        else:
            flash(
                "The selected grade is not configured.",
                "error",
            )

    elif operation in {"saved", "updated"}:
        flash(
            f"GPA entry {operation} successfully for {course_code}.",
            "success",
        )

    else:
        raise RuntimeError(
            f"Unexpected GPA save result: {operation}"
        )

    return redirect(
        url_for(
            "gpa.calculator",
            semester_id=semester_id,
        )
    )


# ============================================================
# REMOVE GPA ENTRY
# ============================================================

@gpa_bp.route("/remove", methods=["POST"])
def remove_entry():

    db = get_db()
    student_id = g.current_user.user_id

    remove_input, error = gpa_service.validate_remove_form(
        request.form,
    )

    if error:
        flash(error, "error")
        return redirect(url_for("gpa.calculator"))

    removed = gpa_service.remove_entry(
        db,
        student_id,
        remove_input,
    )

    if not removed:
        flash(
            "The GPA entry was not found.",
            "error",
        )
    else:
        flash(
            "GPA entry removed successfully.",
            "success",
        )

    return redirect(
        url_for(
            "gpa.calculator",
            semester_id=remove_input.semester_id,
        )
    )
