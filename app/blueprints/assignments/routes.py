from datetime import datetime, timezone
from pathlib import Path
import os
import secrets
import sqlite3
import uuid

from flask import (
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for
)

from werkzeug.utils import secure_filename

from app.database.connection import get_db
from app.blueprints.assignments import assignments_bp


MAX_ALLOWED_FILE_SIZE_MB = 50
MAX_TITLE_LENGTH = 160
MAX_DESCRIPTION_LENGTH = 5000


def _current_user():
    user_id = session.get("user_id")

    if user_id is None:
        return None

    db = get_db()

    user = db.execute(
        """
        SELECT user_id, full_name, role, is_active
        FROM USER
        WHERE user_id = ?
        """,
        (user_id,)
    ).fetchone()

    if user is None or not user["is_active"]:
        session.clear()
        return None

    return user


def _require_role(roles):
    user = _current_user()

    if user is None:
        return None

    if user["role"] not in roles:
        abort(403)

    return user


def _staff_can_access_assignment(db, user_id, assignment_id):
    return db.execute(
        """
        SELECT
            a.assignment_id,
            a.course_id,
            a.semester_id,
            a.title,
            a.description,
            a.due_at,
            a.allowed_extensions,
            a.max_file_size_mb,
            c.course_code,
            c.title AS course_title,
            sem.name AS semester_name
        FROM ASSIGNMENT a
        JOIN COURSE c
            ON c.course_id = a.course_id
        JOIN SEMESTER sem
            ON sem.semester_id = a.semester_id
        WHERE a.assignment_id = ?
          AND EXISTS (
              SELECT 1
              FROM SECTION_STAFF_ASSIGNMENT ssa
              JOIN SECTION s
                  ON s.section_id = ssa.section_id
              WHERE ssa.user_id = ?
                AND s.course_id = a.course_id
                AND s.semester_id = a.semester_id
          )
        LIMIT 1
        """,
        (assignment_id, user_id)
    ).fetchone()


def _student_can_access_assignment(db, student_id, assignment_id):
    return db.execute(
        """
        SELECT
            a.assignment_id,
            a.course_id,
            a.semester_id,
            a.title,
            a.description,
            a.due_at,
            a.allowed_extensions,
            a.max_file_size_mb,
            c.course_code,
            c.title AS course_title,
            sem.name AS semester_name
        FROM ASSIGNMENT a
        JOIN COURSE c
            ON c.course_id = a.course_id
        JOIN SEMESTER sem
            ON sem.semester_id = a.semester_id
        WHERE a.assignment_id = ?
          AND EXISTS (
              SELECT 1
              FROM STUDENT_COURSE_PLAN p
              JOIN STUDENT_PLAN_SECTION ps
                  ON ps.plan_id = p.plan_id
              JOIN SECTION s
                  ON s.section_id = ps.section_id
              WHERE p.student_id = ?
                AND p.semester_id = a.semester_id
                AND s.course_id = a.course_id
                AND s.semester_id = a.semester_id
          )
        LIMIT 1
        """,
        (assignment_id, student_id)
    ).fetchone()


def _allowed_extensions(value):
    extensions = set()

    for item in str(value or "").split(","):
        extension = item.strip().lower().lstrip(".")

        if extension and extension.isalnum() and len(extension) <= 10:
            extensions.add(extension)

    return extensions


def _submission_directory():
    directory = Path(current_app.instance_path) / "assignment_submissions"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


# ============================================================
# STUDENT: ASSIGNMENT LIST
# ============================================================

@assignments_bp.route("/assignments")
def student_assignments():

    user = _require_role({"STUDENT"})

    if user is None:
        return redirect(url_for("auth.login"))

    db = get_db()

    assignments = db.execute(
        """
        SELECT DISTINCT
            a.assignment_id,
            a.title,
            a.description,
            a.due_at,
            a.allowed_extensions,
            a.max_file_size_mb,
            c.course_code,
            c.title AS course_title,
            sem.name AS semester_name,

            (
                SELECT COUNT(*)
                FROM ASSIGNMENT_SUBMISSION sub
                WHERE sub.assignment_id = a.assignment_id
                  AND sub.student_id = ?
            ) AS submission_count,

            (
                SELECT MAX(sub.version_number)
                FROM ASSIGNMENT_SUBMISSION sub
                WHERE sub.assignment_id = a.assignment_id
                  AND sub.student_id = ?
            ) AS latest_version

        FROM ASSIGNMENT a

        JOIN COURSE c
            ON c.course_id = a.course_id

        JOIN SEMESTER sem
            ON sem.semester_id = a.semester_id

        JOIN STUDENT_COURSE_PLAN p
            ON p.semester_id = a.semester_id
           AND p.student_id = ?

        JOIN STUDENT_PLAN_SECTION ps
            ON ps.plan_id = p.plan_id

        JOIN SECTION s
            ON s.section_id = ps.section_id
           AND s.course_id = a.course_id
           AND s.semester_id = a.semester_id

        ORDER BY a.due_at ASC, c.course_code, a.title
        """,
        (
            user["user_id"],
            user["user_id"],
            user["user_id"]
        )
    ).fetchall()

    return render_template(
        "assignments/student_list.html",
        assignments=assignments,
        full_name=user["full_name"]
    )


# ============================================================
# STUDENT: ASSIGNMENT DETAILS AND SUBMISSION HISTORY
# ============================================================

@assignments_bp.route("/assignments/<int:assignment_id>")
def student_assignment_detail(assignment_id):

    user = _require_role({"STUDENT"})

    if user is None:
        return redirect(url_for("auth.login"))

    db = get_db()

    assignment = _student_can_access_assignment(
        db,
        user["user_id"],
        assignment_id
    )

    if assignment is None:
        abort(404)

    submissions = db.execute(
        """
        SELECT
            submission_id,
            version_number,
            original_file_name,
            file_extension,
            file_size_bytes,
            receipt_code,
            submitted_at
        FROM ASSIGNMENT_SUBMISSION
        WHERE assignment_id = ?
          AND student_id = ?
        ORDER BY version_number DESC
        """,
        (
            assignment_id,
            user["user_id"]
        )
    ).fetchall()

    return render_template(
        "assignments/student_detail.html",
        assignment=assignment,
        submissions=submissions,
        full_name=user["full_name"]
    )


# ============================================================
# STUDENT: SUBMIT OR RESUBMIT
# ============================================================

@assignments_bp.route(
    "/assignments/<int:assignment_id>/submit",
    methods=["POST"]
)
def submit_assignment(assignment_id):

    user = _require_role({"STUDENT"})

    if user is None:
        return redirect(url_for("auth.login"))

    db = get_db()

    assignment = _student_can_access_assignment(
        db,
        user["user_id"],
        assignment_id
    )

    if assignment is None:
        abort(404)

    try:
        due_at = datetime.fromisoformat(
            assignment["due_at"].replace("Z", "+00:00")
        )

        if due_at.tzinfo is not None:
            now = datetime.now(timezone.utc)
        else:
            now = datetime.now()

        if now > due_at:
            flash(
                "The submission deadline has passed.",
                "error"
            )
            return redirect(
                url_for(
                    "assignments.student_assignment_detail",
                    assignment_id=assignment_id
                )
            )

    except (TypeError, ValueError):
        flash(
            "This assignment has an invalid deadline. Contact the administrator.",
            "error"
        )
        return redirect(
            url_for(
                "assignments.student_assignment_detail",
                assignment_id=assignment_id
            )
        )

    uploaded_file = request.files.get("submission_file")

    if uploaded_file is None or not uploaded_file.filename:
        flash("Please choose a file to submit.", "error")
        return redirect(
            url_for(
                "assignments.student_assignment_detail",
                assignment_id=assignment_id
            )
        )

    original_name = secure_filename(uploaded_file.filename)

    if not original_name:
        flash("The selected filename is invalid.", "error")
        return redirect(
            url_for(
                "assignments.student_assignment_detail",
                assignment_id=assignment_id
            )
        )

    extension = Path(original_name).suffix.lower().lstrip(".")

    allowed = _allowed_extensions(
        assignment["allowed_extensions"]
    )

    if not extension or extension not in allowed:
        flash(
            "This file type is not allowed for this assignment.",
            "error"
        )
        return redirect(
            url_for(
                "assignments.student_assignment_detail",
                assignment_id=assignment_id
            )
        )

    max_bytes = int(assignment["max_file_size_mb"]) * 1024 * 1024

    file_data = uploaded_file.stream.read(max_bytes + 1)

    if not file_data:
        flash("The selected file is empty.", "error")
        return redirect(
            url_for(
                "assignments.student_assignment_detail",
                assignment_id=assignment_id
            )
        )

    if len(file_data) > max_bytes:
        flash(
            f"The file exceeds the {assignment['max_file_size_mb']} MB limit.",
            "error"
        )
        return redirect(
            url_for(
                "assignments.student_assignment_detail",
                assignment_id=assignment_id
            )
        )

    directory = _submission_directory()

    stored_name = f"{uuid.uuid4().hex}.{extension}"
    stored_path = directory / stored_name

    try:
        db.execute("BEGIN IMMEDIATE")

        latest = db.execute(
            """
            SELECT COALESCE(MAX(version_number), 0) AS latest_version
            FROM ASSIGNMENT_SUBMISSION
            WHERE assignment_id = ?
              AND student_id = ?
            """,
            (
                assignment_id,
                user["user_id"]
            )
        ).fetchone()

        version_number = int(latest["latest_version"]) + 1

        receipt_code = (
            "UP-"
            + datetime.now(timezone.utc).strftime("%Y%m%d")
            + "-"
            + secrets.token_hex(5).upper()
        )

        with open(stored_path, "xb") as file_handle:
            file_handle.write(file_data)

        db.execute(
            """
            INSERT INTO ASSIGNMENT_SUBMISSION (
                assignment_id,
                student_id,
                version_number,
                original_file_name,
                stored_file_path,
                file_extension,
                file_size_bytes,
                receipt_code,
                submitted_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                assignment_id,
                user["user_id"],
                version_number,
                original_name,
                stored_name,
                extension,
                len(file_data),
                receipt_code,
                datetime.now(timezone.utc).isoformat()
            )
        )

        db.commit()

        flash(
            f"Submission received successfully. Version {version_number} "
            f"has been recorded. Receipt: {receipt_code}",
            "success"
        )

    except sqlite3.IntegrityError:
        db.rollback()

        if stored_path.exists():
            stored_path.unlink()

        flash(
            "The submission could not be recorded. Please try again.",
            "error"
        )

    except Exception:
        db.rollback()

        if stored_path.exists():
            stored_path.unlink()

        current_app.logger.exception(
            "Assignment submission failed."
        )

        flash(
            "An unexpected error occurred while submitting the file.",
            "error"
        )

    return redirect(
        url_for(
            "assignments.student_assignment_detail",
            assignment_id=assignment_id
        )
    )


# ============================================================
# STAFF: DASHBOARD
# ============================================================

@assignments_bp.route("/staff/dashboard")
def staff_dashboard():

    user = _require_role({"TA", "INSTRUCTOR"})

    if user is None:
        return redirect(url_for("auth.login"))

    db = get_db()

    assigned_sections = db.execute(
        """
        SELECT
            s.section_id,
            s.section_code,
            s.semester_id,
            s.course_id,
            a.staff_role,
            a.is_primary,
            c.course_code,
            c.title AS course_title,
            sem.name AS semester_name
        FROM SECTION_STAFF_ASSIGNMENT a
        JOIN SECTION s
            ON s.section_id = a.section_id
        JOIN COURSE c
            ON c.course_id = s.course_id
        JOIN SEMESTER sem
            ON sem.semester_id = s.semester_id
        WHERE a.user_id = ?
        ORDER BY sem.start_date DESC, c.course_code, s.section_code
        """,
        (user["user_id"],)
    ).fetchall()

    assignments = db.execute(
        """
        SELECT DISTINCT
            a.assignment_id,
            a.title,
            a.description,
            a.due_at,
            a.allowed_extensions,
            a.max_file_size_mb,
            c.course_code,
            c.title AS course_title,
            sem.name AS semester_name,

            (
                SELECT COUNT(*)
                FROM ASSIGNMENT_SUBMISSION sub
                WHERE sub.assignment_id = a.assignment_id
            ) AS submission_count

        FROM ASSIGNMENT a
        JOIN COURSE c
            ON c.course_id = a.course_id
        JOIN SEMESTER sem
            ON sem.semester_id = a.semester_id

        WHERE EXISTS (
            SELECT 1
            FROM SECTION_STAFF_ASSIGNMENT ssa
            JOIN SECTION s
                ON s.section_id = ssa.section_id
            WHERE ssa.user_id = ?
              AND s.course_id = a.course_id
              AND s.semester_id = a.semester_id
        )

        ORDER BY a.due_at DESC, c.course_code
        """,
        (user["user_id"],)
    ).fetchall()

    return render_template(
        "staff/dashboard.html",
        full_name=user["full_name"],
        assigned_sections=assigned_sections,
        assignments=assignments
    )


# ============================================================
# STAFF: CREATE ASSIGNMENT
# ============================================================

@assignments_bp.route(
    "/staff/assignments/create",
    methods=["POST"]
)
def create_assignment():

    user = _require_role({"TA", "INSTRUCTOR"})

    if user is None:
        return redirect(url_for("auth.login"))

    db = get_db()

    try:
        course_id = int(request.form.get("course_id", ""))
        semester_id = int(request.form.get("semester_id", ""))
        max_file_size_mb = int(
            request.form.get("max_file_size_mb", "")
        )
    except (TypeError, ValueError):
        flash("Please select valid course and semester values.", "error")
        return redirect(url_for("assignments.staff_dashboard"))

    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    due_at_raw = request.form.get("due_at", "").strip()
    extensions_raw = request.form.get("allowed_extensions", "").strip()

    if not title or len(title) > MAX_TITLE_LENGTH:
        flash(
            f"Assignment title is required and must not exceed {MAX_TITLE_LENGTH} characters.",
            "error"
        )
        return redirect(url_for("assignments.staff_dashboard"))

    if len(description) > MAX_DESCRIPTION_LENGTH:
        flash("The description is too long.", "error")
        return redirect(url_for("assignments.staff_dashboard"))

    if not 1 <= max_file_size_mb <= MAX_ALLOWED_FILE_SIZE_MB:
        flash(
            f"Maximum file size must be between 1 and {MAX_ALLOWED_FILE_SIZE_MB} MB.",
            "error"
        )
        return redirect(url_for("assignments.staff_dashboard"))

    extensions = _allowed_extensions(extensions_raw)

    if not extensions:
        flash("Enter at least one valid file extension.", "error")
        return redirect(url_for("assignments.staff_dashboard"))

    try:
        due_at = datetime.fromisoformat(due_at_raw)

        if due_at <= datetime.now():
            raise ValueError

    except (TypeError, ValueError):
        flash("Choose a valid future deadline.", "error")
        return redirect(url_for("assignments.staff_dashboard"))

    authorized_course = db.execute(
        """
        SELECT 1
        FROM SECTION_STAFF_ASSIGNMENT a
        JOIN SECTION s
            ON s.section_id = a.section_id
        WHERE a.user_id = ?
          AND s.course_id = ?
          AND s.semester_id = ?
        LIMIT 1
        """,
        (
            user["user_id"],
            course_id,
            semester_id
        )
    ).fetchone()

    if authorized_course is None:
        abort(403)

    try:
        db.execute(
            """
            INSERT INTO ASSIGNMENT (
                course_id,
                semester_id,
                created_by_user_id,
                title,
                description,
                due_at,
                allowed_extensions,
                max_file_size_mb,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                course_id,
                semester_id,
                user["user_id"],
                title,
                description or None,
                due_at.isoformat(timespec="minutes"),
                ",".join(sorted(extensions)),
                max_file_size_mb,
                datetime.now(timezone.utc).isoformat()
            )
        )

        db.commit()

        flash("Assignment created successfully.", "success")

    except sqlite3.IntegrityError:
        db.rollback()
        flash("The assignment could not be created.", "error")

    return redirect(url_for("assignments.staff_dashboard"))


# ============================================================
# STAFF: VIEW ASSIGNMENT SUBMISSIONS
# ============================================================

@assignments_bp.route(
    "/staff/assignments/<int:assignment_id>"
)
def staff_assignment_detail(assignment_id):

    user = _require_role({"TA", "INSTRUCTOR"})

    if user is None:
        return redirect(url_for("auth.login"))

    db = get_db()

    assignment = _staff_can_access_assignment(
        db,
        user["user_id"],
        assignment_id
    )

    if assignment is None:
        abort(404)

    submissions = db.execute(
        """
        SELECT
            sub.submission_id,
            sub.version_number,
            sub.original_file_name,
            sub.file_extension,
            sub.file_size_bytes,
            sub.receipt_code,
            sub.submitted_at,
            u.full_name,
            sp.student_number
        FROM ASSIGNMENT_SUBMISSION sub
        JOIN USER u
            ON u.user_id = sub.student_id
        JOIN STUDENT_PROFILE sp
            ON sp.user_id = sub.student_id
        WHERE sub.assignment_id = ?
        ORDER BY u.full_name, sub.student_id, sub.version_number DESC
        """,
        (assignment_id,)
    ).fetchall()

    return render_template(
        "staff/assignment_detail.html",
        assignment=assignment,
        submissions=submissions,
        full_name=user["full_name"]
    )


# ============================================================
# STAFF: DOWNLOAD A STUDENT SUBMISSION
# ============================================================

@assignments_bp.route(
    "/staff/submissions/<int:submission_id>/download"
)
def download_submission(submission_id):

    user = _require_role({"TA", "INSTRUCTOR"})

    if user is None:
        return redirect(url_for("auth.login"))

    db = get_db()

    submission = db.execute(
        """
        SELECT
            sub.stored_file_path,
            sub.original_file_name,
            a.assignment_id
        FROM ASSIGNMENT_SUBMISSION sub
        JOIN ASSIGNMENT a
            ON a.assignment_id = sub.assignment_id
        WHERE sub.submission_id = ?
          AND EXISTS (
              SELECT 1
              FROM SECTION_STAFF_ASSIGNMENT ssa
              JOIN SECTION s
                  ON s.section_id = ssa.section_id
              WHERE ssa.user_id = ?
                AND s.course_id = a.course_id
                AND s.semester_id = a.semester_id
          )
        LIMIT 1
        """,
        (
            submission_id,
            user["user_id"]
        )
    ).fetchone()

    if submission is None:
        abort(404)

    directory = _submission_directory()

    stored_name = Path(submission["stored_file_path"]).name

    if not stored_name:
        abort(404)

    return send_from_directory(
        directory,
        stored_name,
        as_attachment=True,
        download_name=submission["original_file_name"]
    )