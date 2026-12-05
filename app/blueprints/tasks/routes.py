
from datetime import date, datetime, timezone

from flask import (
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from app.database.connection import get_db
from app.blueprints.tasks import tasks_bp


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

TASK_STATUSES = {
    "TODO",
    "IN_PROGRESS",
    "COMPLETED",
}

TASK_PRIORITIES = {
    "LOW",
    "MEDIUM",
    "HIGH",
}

TASK_SORT_OPTIONS = {
    "due_asc": """
        CASE WHEN pt.due_at IS NULL THEN 1 ELSE 0 END,
        pt.due_at ASC,
        pt.created_at DESC
    """,
    "due_desc": """
        CASE WHEN pt.due_at IS NULL THEN 1 ELSE 0 END,
        pt.due_at DESC,
        pt.created_at DESC
    """,
    "created_desc": """
        pt.created_at DESC
    """,
    "priority_desc": """
        CASE pt.priority
            WHEN 'HIGH' THEN 1
            WHEN 'MEDIUM' THEN 2
            WHEN 'LOW' THEN 3
            ELSE 4
        END,
        CASE WHEN pt.due_at IS NULL THEN 1 ELSE 0 END,
        pt.due_at ASC
    """,
    "title_asc": """
        LOWER(pt.title) ASC
    """,
}


# ---------------------------------------------------------------------------
# Student authorization
# ---------------------------------------------------------------------------

@tasks_bp.before_request
def require_student_account():

    user_id = session.get("user_id")

    if user_id is None:
        return redirect(url_for("auth.login"))

    db = get_db()

    user = db.execute(
        """
        SELECT user_id, role, is_active
        FROM USER
        WHERE user_id = ?
        LIMIT 1
        """,
        (user_id,)
    ).fetchone()

    if user is None or not user["is_active"]:
        session.clear()
        return redirect(url_for("auth.login"))

    if str(user["role"]).strip().upper() != "STUDENT":
        abort(403)

    profile = db.execute(
        """
        SELECT user_id
        FROM STUDENT_PROFILE
        WHERE user_id = ?
        """,
        (user_id,)
    ).fetchone()

    if profile is None:
        abort(403)

    session["role"] = "STUDENT"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse_optional_int(value):

    value = (value or "").strip()

    if not value:
        return None

    try:
        number = int(value)
    except (TypeError, ValueError):
        return None

    return number if number > 0 else None


def _normalize_status(value):

    status = (value or "").strip().upper()

    # The database uses TODO while the UI displays Pending.
    if status == "PENDING":
        status = "TODO"

    return status


def _get_owned_task(db, task_id, student_id):

    task = db.execute(
        """
        SELECT *
        FROM PERSONAL_TASK
        WHERE task_id = ?
          AND student_id = ?
        LIMIT 1
        """,
        (task_id, student_id)
    ).fetchone()

    if task is None:
        abort(404)

    return task


def _get_courses(db, current_course_id=None):

    return db.execute(
        """
        SELECT
            course_id,
            course_code,
            title,
            credits
        FROM COURSE
        WHERE is_active = 1
           OR course_id = ?
        ORDER BY course_code
        """,
        (current_course_id,)
    ).fetchall()


def _read_task_form(db, allow_status=False, default_status="TODO"):
    """
    Validate the submitted task form.

    Returns:
        (data, None) when valid.
        (None, error_message) when invalid.
    """

    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()

    raw_course_id = request.form.get("course_id", "").strip()
    raw_due_at = request.form.get("due_at", "").strip()
    raw_estimated = request.form.get(
        "estimated_minutes",
        ""
    ).strip()

    priority = request.form.get(
        "priority",
        "MEDIUM"
    ).strip().upper()

    status = (
        _normalize_status(request.form.get("status"))
        if allow_status
        else default_status
    )

    # Title
    if not title:
        return None, "Enter a task title."

    if len(title) > 150:
        return None, "Task title must not exceed 150 characters."

    # Description / notes
    if len(description) > 3000:
        return None, "Task notes must not exceed 3000 characters."

    # Priority
    if priority not in TASK_PRIORITIES:
        return None, "Select a valid task priority."

    # Status
    if status not in TASK_STATUSES:
        return None, "Select a valid task status."

    # Optional course
    course_id = None

    if raw_course_id:

        course_id = _parse_optional_int(raw_course_id)

        if course_id is None:
            return None, "Select a valid course."

        course = db.execute(
            """
            SELECT course_id
            FROM COURSE
            WHERE course_id = ?
            LIMIT 1
            """,
            (course_id,)
        ).fetchone()

        if course is None:
            return None, "The selected course does not exist."

    # Optional due date
    due_at = None

    if raw_due_at:

        try:
            due_at = date.fromisoformat(raw_due_at).isoformat()
        except (TypeError, ValueError):
            return None, "Enter a valid due date."

    # Optional estimated effort
    estimated_minutes = None

    if raw_estimated:

        try:
            estimated_minutes = int(raw_estimated)
        except (TypeError, ValueError):
            return None, "Estimated time must be a whole number of minutes."

        if estimated_minutes <= 0 or estimated_minutes > 1440:
            return None, "Estimated time must be between 1 and 1440 minutes."

    return {
        "title": title,
        "description": description or None,
        "course_id": course_id,
        "due_at": due_at,
        "priority": priority,
        "status": status,
        "estimated_minutes": estimated_minutes,
    }, None


def _task_counts(db, student_id):

    row = db.execute(
        """
        SELECT
            COUNT(*) AS total,

            COALESCE(
                SUM(CASE WHEN status = 'TODO' THEN 1 ELSE 0 END),
                0
            ) AS pending,

            COALESCE(
                SUM(CASE WHEN status = 'IN_PROGRESS' THEN 1 ELSE 0 END),
                0
            ) AS in_progress,

            COALESCE(
                SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END),
                0
            ) AS completed

        FROM PERSONAL_TASK
        WHERE student_id = ?
        """,
        (student_id,)
    ).fetchone()

    return dict(row)


# ---------------------------------------------------------------------------
# Personal Tasks workspace
# ---------------------------------------------------------------------------

@tasks_bp.route("/", methods=["GET"])
def index():

    db = get_db()
    student_id = session["user_id"]

    # Filters
    search_query = request.args.get("q", "").strip()[:100]

    raw_status = request.args.get("status", "").strip().upper()
    status_filter = ""

    if raw_status == "PENDING":
        raw_status = "TODO"

    if raw_status in TASK_STATUSES:
        status_filter = raw_status

    raw_priority = request.args.get("priority", "").strip().upper()
    priority_filter = (
        raw_priority
        if raw_priority in TASK_PRIORITIES
        else ""
    )

    course_id = _parse_optional_int(
        request.args.get("course_id")
    )

    sort_by = request.args.get(
        "sort",
        "due_asc"
    ).strip()

    if sort_by not in TASK_SORT_OPTIONS:
        sort_by = "due_asc"

    # Base query: only tasks owned by the authenticated student.
    query = """
        SELECT
            pt.task_id,
            pt.student_id,
            pt.course_id,
            pt.title,
            pt.description,
            pt.due_at,
            pt.priority,
            pt.status,
            pt.estimated_minutes,
            pt.created_at,
            pt.completed_at,

            c.course_code,
            c.title AS course_title

        FROM PERSONAL_TASK pt

        LEFT JOIN COURSE c
            ON c.course_id = pt.course_id

        WHERE pt.student_id = ?
    """

    parameters = [student_id]

    if status_filter:
        query += " AND pt.status = ?"
        parameters.append(status_filter)

    if priority_filter:
        query += " AND pt.priority = ?"
        parameters.append(priority_filter)

    if course_id is not None:
        query += " AND pt.course_id = ?"
        parameters.append(course_id)

    if search_query:
        query += """
            AND (
                pt.title LIKE ?
                OR COALESCE(pt.description, '') LIKE ?
                OR COALESCE(c.course_code, '') LIKE ?
            )
        """

        pattern = f"%{search_query}%"
        parameters.extend([pattern, pattern, pattern])

    # sort_by is selected only from the fixed whitelist above.
    query += " ORDER BY " + TASK_SORT_OPTIONS[sort_by]

    tasks = db.execute(
        query,
        parameters
    ).fetchall()

    counts = _task_counts(db, student_id)

    courses = db.execute(
        """
        SELECT
            course_id,
            course_code,
            title
        FROM COURSE
        WHERE is_active = 1
        ORDER BY course_code
        """
    ).fetchall()

    return render_template(
        "tasks/index.html",
        tasks=tasks,
        courses=courses,
        counts=counts,
        search_query=search_query,
        status_filter=status_filter,
        priority_filter=priority_filter,
        selected_course_id=course_id,
        sort_by=sort_by,
    )


# ---------------------------------------------------------------------------
# Create a personal task
# ---------------------------------------------------------------------------

@tasks_bp.route("/create", methods=["POST"])
def create():

    db = get_db()
    student_id = session["user_id"]

    data, error = _read_task_form(db)

    if error:
        flash(error, "error")
        return redirect(url_for("tasks.index"))

    try:

        db.execute(
            """
            INSERT INTO PERSONAL_TASK (
                student_id,
                course_id,
                title,
                description,
                due_at,
                priority,
                status,
                estimated_minutes,
                created_at,
                completed_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
            """,
            (
                student_id,
                data["course_id"],
                data["title"],
                data["description"],
                data["due_at"],
                data["priority"],
                "TODO",
                data["estimated_minutes"],
                _utc_now(),
            )
        )

        db.commit()

        flash(
            "Personal task created successfully.",
            "success"
        )

    except Exception:
        db.rollback()
        raise

    return redirect(url_for("tasks.index"))


# ---------------------------------------------------------------------------
# Edit a personal task
# ---------------------------------------------------------------------------

@tasks_bp.route("/<int:task_id>/edit", methods=["GET", "POST"])
def edit(task_id):

    db = get_db()
    student_id = session["user_id"]

    task = _get_owned_task(
        db,
        task_id,
        student_id
    )

    if request.method == "POST":

        data, error = _read_task_form(
            db,
            allow_status=True
        )

        if error:
            flash(error, "error")

            return redirect(
                url_for(
                    "tasks.edit",
                    task_id=task_id
                )
            )

        if data["status"] == "COMPLETED":

            completed_at = (
                task["completed_at"]
                or _utc_now()
            )

        else:
            completed_at = None

        try:

            db.execute(
                """
                UPDATE PERSONAL_TASK

                SET
                    course_id = ?,
                    title = ?,
                    description = ?,
                    due_at = ?,
                    priority = ?,
                    status = ?,
                    estimated_minutes = ?,
                    completed_at = ?

                WHERE task_id = ?
                  AND student_id = ?
                """,
                (
                    data["course_id"],
                    data["title"],
                    data["description"],
                    data["due_at"],
                    data["priority"],
                    data["status"],
                    data["estimated_minutes"],
                    completed_at,
                    task_id,
                    student_id,
                )
            )

            db.commit()

            flash(
                "Personal task updated successfully.",
                "success"
            )

            return redirect(url_for("tasks.index"))

        except Exception:
            db.rollback()
            raise

    courses = _get_courses(
        db,
        task["course_id"]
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
    student_id = session["user_id"]

    _get_owned_task(
        db,
        task_id,
        student_id
    )

    status = _normalize_status(
        request.form.get("status")
    )

    if status not in TASK_STATUSES:
        flash("Select a valid task status.", "error")
        return redirect(url_for("tasks.index"))

    completed_at = (
        _utc_now()
        if status == "COMPLETED"
        else None
    )

    try:

        db.execute(
            """
            UPDATE PERSONAL_TASK

            SET
                status = ?,
                completed_at = CASE
                    WHEN ? = 'COMPLETED'
                    THEN COALESCE(completed_at, ?)
                    ELSE NULL
                END

            WHERE task_id = ?
              AND student_id = ?
            """,
            (
                status,
                status,
                completed_at,
                task_id,
                student_id,
            )
        )

        db.commit()

        flash(
            "Task status updated successfully.",
            "success"
        )

    except Exception:
        db.rollback()
        raise

    return redirect(url_for("tasks.index"))


# ---------------------------------------------------------------------------
# Delete a personal task
# ---------------------------------------------------------------------------

@tasks_bp.route("/<int:task_id>/delete", methods=["POST"])
def delete(task_id):

    db = get_db()
    student_id = session["user_id"]

    _get_owned_task(
        db,
        task_id,
        student_id
    )

    try:

        db.execute(
            """
            DELETE FROM PERSONAL_TASK

            WHERE task_id = ?
              AND student_id = ?
            """,
            (
                task_id,
                student_id,
            )
        )

        db.commit()

        flash(
            "Personal task deleted successfully.",
            "success"
        )

    except Exception:
        db.rollback()
        raise

    return redirect(url_for("tasks.index"))
