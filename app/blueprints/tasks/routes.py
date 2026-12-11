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
from app.blueprints.tasks import tasks_bp

from app.repositories.task_repository import TaskRepository
from app.services.task_service import TaskService


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------

task_repository = TaskRepository()
task_service = TaskService(task_repository)


# ---------------------------------------------------------------------------
# Student authorization
# ---------------------------------------------------------------------------

@tasks_bp.before_request
def require_student_account():
    """
    Protect the Tasks workspace.

    The application-level authentication hook validates the account.
    This blueprint checks student role and student-profile eligibility.
    """

    authenticated_user = getattr(g, "current_user", None)

    if authenticated_user is None:
        return redirect(url_for("auth.login"))

    if authenticated_user.role != "STUDENT":
        abort(403)

    if not task_service.has_student_profile(
        get_db(),
        authenticated_user.user_id,
    ):
        abort(403)

    session["role"] = "STUDENT"


# ---------------------------------------------------------------------------
# Controller helper
# ---------------------------------------------------------------------------

def _get_owned_task(db, task_id, student_id):
    """
    Retrieve a task owned by the current student.

    Translate a missing or unowned task into an HTTP 404 response.
    """

    task = task_service.get_owned_task(
        db,
        task_id,
        student_id,
    )

    if task is None:
        abort(404)

    return task


# ---------------------------------------------------------------------------
# Personal Tasks workspace
# ---------------------------------------------------------------------------

@tasks_bp.route("/", methods=["GET"])
def index():

    db = get_db()
    student_id = g.current_user.user_id

    workspace = task_service.get_workspace(
        db,
        student_id,
        request.args,
    )

    return render_template(
        "tasks/index.html",
        tasks=workspace.tasks,
        courses=workspace.courses,
        counts=workspace.counts,
        search_query=workspace.search_query,
        status_filter=workspace.status_filter,
        priority_filter=workspace.priority_filter,
        selected_course_id=workspace.selected_course_id,
        sort_by=workspace.sort_by,
    )


# ---------------------------------------------------------------------------
# Create a personal task
# ---------------------------------------------------------------------------

@tasks_bp.route("/create", methods=["POST"])
def create():

    db = get_db()
    student_id = g.current_user.user_id

    form_data, error = task_service.validate_task_form(
        db,
        request.form,
    )

    if error:
        flash(error, "error")
        return redirect(url_for("tasks.index"))

    task_service.create_task(
        db,
        student_id,
        form_data,
    )

    flash(
        "Personal task created successfully.",
        "success",
    )

    return redirect(url_for("tasks.index"))


# ---------------------------------------------------------------------------
# Edit a personal task
# ---------------------------------------------------------------------------

@tasks_bp.route("/<int:task_id>/edit", methods=["GET", "POST"])
def edit(task_id):

    db = get_db()
    student_id = g.current_user.user_id

    task = _get_owned_task(
        db,
        task_id,
        student_id,
    )

    if request.method == "POST":

        form_data, error = task_service.validate_task_form(
            db,
            request.form,
            allow_status=True,
        )

        if error:
            flash(error, "error")

            return redirect(
                url_for(
                    "tasks.edit",
                    task_id=task_id,
                )
            )

        task_service.update_task(
            db,
            task,
            form_data,
        )

        flash(
            "Personal task updated successfully.",
            "success",
        )

        return redirect(url_for("tasks.index"))

    courses = task_service.get_edit_courses(
        db,
        task.course_id,
    )

    return render_template(
        "tasks/edit.html",
        task=task,
        courses=courses,
    )


# ---------------------------------------------------------------------------
# Change task status
# ---------------------------------------------------------------------------

@tasks_bp.route("/<int:task_id>/status", methods=["POST"])
def update_status(task_id):

    db = get_db()
    student_id = g.current_user.user_id

    # Preserve the existing ownership check and 404 behavior.
    _get_owned_task(
        db,
        task_id,
        student_id,
    )

    updated_task, error = task_service.update_task_status(
        db,
        task_id=task_id,
        student_id=student_id,
        raw_status=request.form.get("status"),
    )

    if error:
        flash(error, "error")
        return redirect(url_for("tasks.index"))

    if updated_task is None:
        abort(404)

    flash(
        "Task status updated successfully.",
        "success",
    )

    return redirect(url_for("tasks.index"))


# ---------------------------------------------------------------------------
# Delete a personal task
# ---------------------------------------------------------------------------

@tasks_bp.route("/<int:task_id>/delete", methods=["POST"])
def delete(task_id):

    db = get_db()
    student_id = g.current_user.user_id

    _get_owned_task(
        db,
        task_id,
        student_id,
    )

    deleted = task_service.delete_task(
        db,
        task_id,
        student_id,
    )

    if not deleted:
        abort(404)

    flash(
        "Personal task deleted successfully.",
        "success",
    )

    return redirect(url_for("tasks.index"))
