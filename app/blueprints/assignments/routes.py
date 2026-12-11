from pathlib import Path

from flask import (
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)

from app.database.connection import get_db
from app.blueprints.assignments import assignments_bp
from app.services.assignment_dependencies import assignment_service


STUDENT_ENDPOINTS = {
    "assignments.student_assignments",
    "assignments.student_assignment_detail",
    "assignments.submit_assignment",
}

STAFF_ENDPOINTS = {
    "assignments.staff_dashboard",
    "assignments.create_assignment",
    "assignments.staff_assignment_detail",
    "assignments.download_submission",
}


@assignments_bp.before_request
def require_assignment_role():
    """
    Protect Student and Teaching Staff assignment workflows.

    The application-level authentication hook validates the active
    account and exposes it through g.current_user.
    """

    user = getattr(g, "current_user", None)

    if user is None:
        return redirect(url_for("auth.login"))

    role = str(user.role).strip().upper()

    if (
        request.endpoint in STUDENT_ENDPOINTS
        and role != "STUDENT"
    ):
        abort(403)

    if (
        request.endpoint in STAFF_ENDPOINTS
        and role not in {"TA", "INSTRUCTOR"}
    ):
        abort(403)

    return None


def _submission_directory() -> Path:
    """Return the existing assignment submission storage directory."""

    directory = (
        Path(current_app.instance_path)
        / "assignment_submissions"
    )
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _student_assignment_redirect(assignment_id: int):
    return redirect(
        url_for(
            "assignments.student_assignment_detail",
            assignment_id=assignment_id,
        )
    )


# ============================================================
# STUDENT: ASSIGNMENT LIST
# ============================================================

@assignments_bp.route("/assignments")
def student_assignments():

    user = g.current_user

    assignments = assignment_service.get_student_assignments(
        get_db(),
        user.user_id,
    )

    return render_template(
        "assignments/student_list.html",
        assignments=assignments,
        full_name=user.full_name,
    )


# ============================================================
# STUDENT: ASSIGNMENT DETAILS AND SUBMISSION HISTORY
# ============================================================

@assignments_bp.route("/assignments/<int:assignment_id>")
def student_assignment_detail(assignment_id):

    user = g.current_user

    details = assignment_service.get_student_assignment_details(
        get_db(),
        user.user_id,
        assignment_id,
    )

    if details is None:
        abort(404)

    return render_template(
        "assignments/student_detail.html",
        assignment=details.assignment,
        submissions=details.submissions,
        full_name=user.full_name,
    )


# ============================================================
# STUDENT: SUBMIT ASSIGNMENT
# ============================================================

@assignments_bp.route(
    "/assignments/<int:assignment_id>/submit",
    methods=["POST"],
)
def submit_assignment(assignment_id):

    user = g.current_user
    uploaded_file = request.files.get("submission_file")

    result = assignment_service.submit_assignment(
        get_db(),
        student_id=user.user_id,
        assignment_id=assignment_id,
        uploaded_stream=(
            uploaded_file.stream
            if uploaded_file is not None
            else None
        ),
        original_filename=(
            uploaded_file.filename
            if uploaded_file is not None
            else None
        ),
        storage_directory=_submission_directory(),
    )

    if result.status == "not_found":
        abort(404)

    if result.status == "deadline_passed":
        flash(
            "The submission deadline has passed.",
            "error",
        )

    elif result.status == "invalid_deadline":
        flash(
            "This assignment has an invalid deadline. Contact the administrator.",
            "error",
        )

    elif result.status == "missing_file":
        flash(
            "Please choose a file to submit.",
            "error",
        )

    elif result.status == "invalid_filename":
        flash(
            "The selected filename is invalid.",
            "error",
        )

    elif result.status == "invalid_extension":
        flash(
            "This file type is not allowed for this assignment.",
            "error",
        )

    elif result.status == "empty_file":
        flash(
            "The selected file is empty.",
            "error",
        )

    elif result.status == "file_too_large":
        flash(
            "The file exceeds the assignment's maximum file size limit.",
            "error",
        )

    elif result.status == "submitted":
        flash(
            f"Submission received successfully. Version "
            f"{result.version_number} has been recorded. "
            f"Receipt: {result.receipt_code}",
            "success",
        )

    elif result.status == "record_failed":
        flash(
            "The submission could not be recorded. Please try again.",
            "error",
        )

    elif result.status == "unexpected_error":
        flash(
            "An unexpected error occurred while submitting the file.",
            "error",
        )

    else:
        raise RuntimeError(
            f"Unexpected assignment submission result: {result.status}"
        )

    return _student_assignment_redirect(assignment_id)


# ============================================================
# STAFF: TEACHING STAFF DASHBOARD
# ============================================================

@assignments_bp.route("/staff/dashboard")
def staff_dashboard():

    user = g.current_user

    dashboard_data = assignment_service.get_staff_dashboard(
        get_db(),
        user.user_id,
    )

    return render_template(
        "staff/dashboard.html",
        full_name=user.full_name,
        assigned_sections=dashboard_data.assigned_sections,
        assignments=dashboard_data.assignments,
    )


# ============================================================
# STAFF: CREATE ASSIGNMENT
# ============================================================

@assignments_bp.route(
    "/staff/assignments/create",
    methods=["POST"],
)
def create_assignment():

    user = g.current_user

    result = assignment_service.create_assignment(
        get_db(),
        user_id=user.user_id,
        form=request.form,
    )

    if result.status == "forbidden":
        abort(403)

    if result.status == "invalid_selection":
        flash(
            "Please select valid course and semester values.",
            "error",
        )

    elif result.status == "invalid_title":
        flash(
            f"Assignment title is required and must not exceed "
            f"{assignment_service.MAX_TITLE_LENGTH} characters.",
            "error",
        )

    elif result.status == "description_too_long":
        flash(
            "The description is too long.",
            "error",
        )

    elif result.status == "invalid_file_size":
        flash(
            f"Maximum file size must be between 1 and "
            f"{assignment_service.MAX_ALLOWED_FILE_SIZE_MB} MB.",
            "error",
        )

    elif result.status == "invalid_extensions":
        flash(
            "Enter at least one valid file extension.",
            "error",
        )

    elif result.status == "invalid_due_date":
        flash(
            "Choose a valid future deadline.",
            "error",
        )

    elif result.status == "created":
        flash(
            "Assignment created successfully.",
            "success",
        )

    elif result.status == "create_failed":
        flash(
            "The assignment could not be created.",
            "error",
        )

    else:
        raise RuntimeError(
            f"Unexpected assignment creation result: {result.status}"
        )

    return redirect(url_for("assignments.staff_dashboard"))


# ============================================================
# STAFF: VIEW ASSIGNMENT SUBMISSIONS
# ============================================================

@assignments_bp.route(
    "/staff/assignments/<int:assignment_id>"
)
def staff_assignment_detail(assignment_id):

    user = g.current_user

    details = assignment_service.get_staff_assignment_details(
        get_db(),
        user.user_id,
        assignment_id,
    )

    if details is None:
        abort(404)

    return render_template(
        "staff/assignment_detail.html",
        assignment=details.assignment,
        submissions=details.submissions,
        full_name=user.full_name,
    )


# ============================================================
# STAFF: DOWNLOAD A STUDENT SUBMISSION
# ============================================================

@assignments_bp.route(
    "/staff/submissions/<int:submission_id>/download"
)
def download_submission(submission_id):

    user = g.current_user

    submission = assignment_service.get_submission_download(
        get_db(),
        user.user_id,
        submission_id,
    )

    if submission is None:
        abort(404)

    stored_name = Path(submission.stored_file_path).name

    if not stored_name:
        abort(404)

    return send_from_directory(
        _submission_directory(),
        stored_name,
        as_attachment=True,
        download_name=submission.original_file_name,
    )
