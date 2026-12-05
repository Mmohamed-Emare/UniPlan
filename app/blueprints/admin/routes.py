from datetime import date, datetime, time, timezone
import sqlite3
import math

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for
)

from werkzeug.security import generate_password_hash

from app.database.connection import get_db


admin_bp = Blueprint(
    "admin",
    __name__,
    url_prefix="/admin"
)


MANAGED_STAFF_ROLES = {"TA", "INSTRUCTOR"}
FILTER_ROLES = {"STUDENT", "TA", "INSTRUCTOR", "ADMIN"}
ACADEMIC_RESULT_STATUSES = {"PASSED", "FAILED"}


@admin_bp.before_request
def require_administrator():

    user_id = session.get("user_id")

    if user_id is None:
        return redirect(url_for("auth.login"))

    db = get_db()

    user = db.execute(
        """
        SELECT
            user_id,
            full_name,
            role,
            is_active
        FROM USER
        WHERE user_id = ?
        """,
        (user_id,)
    ).fetchone()

    if user is None or not user["is_active"]:
        session.clear()
        return redirect(url_for("auth.login"))

    role = str(user["role"]).strip().upper()

    if role != "ADMIN":
        abort(403)

    session["user_id"] = user["user_id"]
    session["full_name"] = user["full_name"]
    session["role"] = role


def get_count(db, query, parameters=()):
    row = db.execute(query, parameters).fetchone()
    return row["total"]


def get_optional_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def get_assignment_redirect(section, staff_role):
    return redirect(
        url_for(
            "admin.assignments",
            semester_id=section["semester_id"],
            course_id=section["course_id"],
            role=staff_role
        )
    )


# ============================================================
# ADMINISTRATOR DASHBOARD
# ============================================================

@admin_bp.route("/dashboard")
def dashboard():

    db = get_db()

    stats = {
        "total_users": get_count(
            db,
            "SELECT COUNT(*) AS total FROM USER"
        ),

        "active_users": get_count(
            db,
            """
            SELECT COUNT(*) AS total
            FROM USER
            WHERE is_active = 1
            """
        ),

        "students": get_count(
            db,
            """
            SELECT COUNT(*) AS total
            FROM USER
            WHERE role = 'STUDENT'
            """
        ),

        "tas": get_count(
            db,
            """
            SELECT COUNT(*) AS total
            FROM USER
            WHERE role = 'TA'
            """
        ),

        "instructors": get_count(
            db,
            """
            SELECT COUNT(*) AS total
            FROM USER
            WHERE role = 'INSTRUCTOR'
            """
        ),

        "admins": get_count(
            db,
            """
            SELECT COUNT(*) AS total
            FROM USER
            WHERE role = 'ADMIN'
            """
        ),

        "faculties": get_count(
            db,
            "SELECT COUNT(*) AS total FROM FACULTY"
        ),

        "departments": get_count(
            db,
            "SELECT COUNT(*) AS total FROM DEPARTMENT"
        ),

        "majors": get_count(
            db,
            "SELECT COUNT(*) AS total FROM MAJOR"
        ),

        "courses": get_count(
            db,
            """
            SELECT COUNT(*) AS total
            FROM COURSE
            WHERE is_active = 1
            """
        ),

        "sections": get_count(
            db,
            """
            SELECT COUNT(*) AS total
            FROM SECTION
            WHERE is_active = 1
            """
        ),

        "rooms": get_count(
            db,
            """
            SELECT COUNT(*) AS total
            FROM ROOM
            WHERE is_active = 1
            """
        ),

        "staff_assignments": get_count(
            db,
            "SELECT COUNT(*) AS total FROM SECTION_STAFF_ASSIGNMENT"
        ),

        "completed_course_records": get_count(
            db,
            "SELECT COUNT(*) AS total FROM STUDENT_COMPLETED_COURSE"
        )
    }

    current_semester = db.execute(
        """
        SELECT
            semester_id,
            code,
            name,
            start_date,
            end_date
        FROM SEMESTER
        WHERE is_current = 1
        LIMIT 1
        """
    ).fetchone()

    recent_users = db.execute(
        """
        SELECT
            user_id,
            full_name,
            email,
            role,
            is_active,
            created_at
        FROM USER
        ORDER BY user_id DESC
        LIMIT 8
        """
    ).fetchall()

    return render_template(
        "admin/dashboard.html",
        stats=stats,
        current_semester=current_semester,
        recent_users=recent_users
    )


# ============================================================
# USER MANAGEMENT
# ============================================================

@admin_bp.route("/users", methods=["GET"])
def users():

    db = get_db()

    search_query = request.args.get("q", "").strip()[:100]
    role_filter = request.args.get("role", "ALL").strip().upper()
    status_filter = request.args.get("status", "ALL").strip().upper()

    if role_filter not in FILTER_ROLES | {"ALL"}:
        role_filter = "ALL"

    if status_filter not in {"ALL", "ACTIVE", "INACTIVE"}:
        status_filter = "ALL"

    conditions = []
    parameters = []

    if search_query:
        conditions.append(
            """
            (
                full_name LIKE ?
                OR email LIKE ?
                OR CAST(user_id AS TEXT) = ?
            )
            """
        )

        search_pattern = f"%{search_query}%"

        parameters.extend([
            search_pattern,
            search_pattern,
            search_query
        ])

    if role_filter != "ALL":
        conditions.append("role = ?")
        parameters.append(role_filter)

    if status_filter == "ACTIVE":
        conditions.append("is_active = 1")
    elif status_filter == "INACTIVE":
        conditions.append("is_active = 0")

    where_clause = (
        "WHERE " + " AND ".join(conditions)
        if conditions
        else ""
    )

    user_rows = db.execute(
        f"""
        SELECT
            user_id,
            full_name,
            email,
            role,
            is_active,
            created_at
        FROM USER
        {where_clause}
        ORDER BY user_id DESC
        LIMIT 200
        """,
        parameters
    ).fetchall()

    total_users = get_count(
        db,
        "SELECT COUNT(*) AS total FROM USER"
    )

    return render_template(
        "admin/users.html",
        users=user_rows,
        total_users=total_users,
        search_query=search_query,
        role_filter=role_filter,
        status_filter=status_filter,
        current_admin_id=session["user_id"]
    )


@admin_bp.route("/users/create", methods=["POST"])
def create_staff_user():

    full_name = request.form.get("full_name", "").strip()
    email = request.form.get("email", "").strip().lower()
    role = request.form.get("role", "").strip().upper()
    password = request.form.get("password", "")
    confirm_password = request.form.get("confirm_password", "")

    if role not in MANAGED_STAFF_ROLES:
        flash(
            "Only TA and Instructor accounts can be created here.",
            "error"
        )
        return redirect(url_for("admin.users"))

    if not full_name or len(full_name) > 150:
        flash(
            "Please enter a valid full name (maximum 150 characters).",
            "error"
        )
        return redirect(url_for("admin.users"))

    if (
        not email
        or len(email) > 254
        or "@" not in email
        or email.startswith("@")
        or email.endswith("@")
    ):
        flash("Please enter a valid email address.", "error")
        return redirect(url_for("admin.users"))

    if len(password) < 12:
        flash(
            "The password must contain at least 12 characters.",
            "error"
        )
        return redirect(url_for("admin.users"))

    if password != confirm_password:
        flash("The passwords do not match.", "error")
        return redirect(url_for("admin.users"))

    db = get_db()

    try:
        db.execute("BEGIN IMMEDIATE")

        existing_user = db.execute(
            """
            SELECT user_id
            FROM USER
            WHERE LOWER(email) = ?
            """,
            (email,)
        ).fetchone()

        if existing_user:
            db.rollback()
            flash(
                "An account with this email address already exists.",
                "error"
            )
            return redirect(url_for("admin.users"))

        created_at = datetime.now(timezone.utc).isoformat()
        password_hash = generate_password_hash(password)

        cursor = db.execute(
            """
            INSERT INTO USER (
                email,
                password_hash,
                full_name,
                role,
                is_active,
                created_at
            )
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (
                email,
                password_hash,
                full_name,
                role,
                created_at
            )
        )

        new_user_id = cursor.lastrowid
        db.commit()

        flash(
            f"{role} account created successfully. User ID: {new_user_id}",
            "success"
        )

    except sqlite3.IntegrityError:
        db.rollback()
        flash(
            "The account could not be created because the email "
            "may already be registered.",
            "error"
        )

    except Exception:
        db.rollback()
        raise

    return redirect(url_for("admin.users"))


@admin_bp.route("/users/<int:user_id>/toggle-status", methods=["POST"])
def toggle_user_status(user_id):

    current_admin_id = session["user_id"]
    db = get_db()

    try:
        db.execute("BEGIN IMMEDIATE")

        target_user = db.execute(
            """
            SELECT
                user_id,
                full_name,
                role,
                is_active
            FROM USER
            WHERE user_id = ?
            """,
            (user_id,)
        ).fetchone()

        if target_user is None:
            db.rollback()
            abort(404)

        if target_user["user_id"] == current_admin_id:
            db.rollback()
            flash(
                "You cannot change the status of your own account.",
                "error"
            )
            return redirect(url_for("admin.users"))

        new_status = 0 if target_user["is_active"] else 1

        if (
            target_user["role"] == "ADMIN"
            and target_user["is_active"]
            and new_status == 0
        ):
            active_admins = get_count(
                db,
                """
                SELECT COUNT(*) AS total
                FROM USER
                WHERE role = 'ADMIN'
                  AND is_active = 1
                """
            )

            if active_admins <= 1:
                db.rollback()
                flash(
                    "The last active Administrator cannot be deactivated.",
                    "error"
                )
                return redirect(url_for("admin.users"))

        db.execute(
            """
            UPDATE USER
            SET is_active = ?
            WHERE user_id = ?
            """,
            (new_status, user_id)
        )

        db.commit()

        status_label = "activated" if new_status else "deactivated"

        flash(
            f"Account for {target_user['full_name']} was {status_label}.",
            "success"
        )

    except Exception:
        db.rollback()
        raise

    return redirect(url_for("admin.users"))


# ============================================================
# STAFF ASSIGNMENTS
# ============================================================

@admin_bp.route("/assignments", methods=["GET"])
def assignments():

    db = get_db()

    semesters = db.execute(
        """
        SELECT
            semester_id,
            code,
            name,
            is_current
        FROM SEMESTER
        ORDER BY start_date DESC
        """
    ).fetchall()

    current_semester = db.execute(
        """
        SELECT semester_id
        FROM SEMESTER
        WHERE is_current = 1
        LIMIT 1
        """
    ).fetchone()

    requested_semester_id = get_optional_int(
        request.args.get("semester_id")
    )

    available_semester_ids = {
        row["semester_id"] for row in semesters
    }

    if requested_semester_id in available_semester_ids:
        selected_semester_id = requested_semester_id
    elif current_semester is not None:
        selected_semester_id = current_semester["semester_id"]
    elif semesters:
        selected_semester_id = semesters[0]["semester_id"]
    else:
        selected_semester_id = None

    courses = []

    if selected_semester_id is not None:
        courses = db.execute(
            """
            SELECT DISTINCT
                c.course_id,
                c.course_code,
                c.title
            FROM COURSE c
            JOIN SECTION s
                ON s.course_id = c.course_id
            WHERE s.semester_id = ?
              AND s.is_active = 1
              AND c.is_active = 1
            ORDER BY c.course_code
            """,
            (selected_semester_id,)
        ).fetchall()

    requested_course_id = get_optional_int(
        request.args.get("course_id")
    )

    available_course_ids = {
        row["course_id"] for row in courses
    }

    selected_course_id = (
        requested_course_id
        if requested_course_id in available_course_ids
        else None
    )

    role_filter = request.args.get(
        "role", "ALL"
    ).strip().upper()

    if role_filter not in MANAGED_STAFF_ROLES | {"ALL"}:
        role_filter = "ALL"

    sections = []

    if (
        selected_semester_id is not None
        and selected_course_id is not None
    ):
        sections = db.execute(
            """
            SELECT
                s.section_id,
                s.section_code,
                s.capacity,
                s.enrolled_count,
                c.course_code,
                c.title AS course_title,
                sem.name AS semester_name
            FROM SECTION s
            JOIN COURSE c
                ON c.course_id = s.course_id
            JOIN SEMESTER sem
                ON sem.semester_id = s.semester_id
            WHERE s.semester_id = ?
              AND s.course_id = ?
              AND s.is_active = 1
            ORDER BY s.section_code
            """,
            (
                selected_semester_id,
                selected_course_id
            )
        ).fetchall()

    staff_users = db.execute(
        """
        SELECT
            user_id,
            full_name,
            email,
            role
        FROM USER
        WHERE role IN ('TA', 'INSTRUCTOR')
          AND is_active = 1
        ORDER BY role, full_name
        """
    ).fetchall()

    conditions = []
    parameters = []

    if selected_semester_id is not None:
        conditions.append("sem.semester_id = ?")
        parameters.append(selected_semester_id)

    if selected_course_id is not None:
        conditions.append("c.course_id = ?")
        parameters.append(selected_course_id)

    if role_filter != "ALL":
        conditions.append("a.staff_role = ?")
        parameters.append(role_filter)

    where_clause = (
        "WHERE " + " AND ".join(conditions)
        if conditions
        else ""
    )

    assignment_rows = db.execute(
        f"""
        SELECT
            a.assignment_id,
            a.section_id,
            a.user_id,
            a.staff_role,
            a.is_primary,

            u.full_name AS staff_name,
            u.email AS staff_email,
            u.is_active AS staff_is_active,

            s.section_code,
            s.is_active AS section_is_active,

            c.course_code,
            c.title AS course_title,

            sem.name AS semester_name,
            sem.semester_id,
            c.course_id

        FROM SECTION_STAFF_ASSIGNMENT a

        JOIN USER u
            ON u.user_id = a.user_id

        JOIN SECTION s
            ON s.section_id = a.section_id

        JOIN COURSE c
            ON c.course_id = s.course_id

        JOIN SEMESTER sem
            ON sem.semester_id = s.semester_id

        {where_clause}

        ORDER BY
            sem.start_date DESC,
            c.course_code,
            s.section_code,
            CASE a.staff_role
                WHEN 'INSTRUCTOR' THEN 1
                WHEN 'TA' THEN 2
                ELSE 3
            END,
            u.full_name

        LIMIT 300
        """,
        parameters
    ).fetchall()

    total_assignments = get_count(
        db,
        "SELECT COUNT(*) AS total FROM SECTION_STAFF_ASSIGNMENT"
    )

    return render_template(
        "admin/assignments.html",
        semesters=semesters,
        courses=courses,
        sections=sections,
        staff_users=staff_users,
        assignments=assignment_rows,
        total_assignments=total_assignments,
        selected_semester_id=selected_semester_id,
        selected_course_id=selected_course_id,
        role_filter=role_filter
    )


@admin_bp.route("/assignments/create", methods=["POST"])
def create_staff_assignment():

    db = get_db()

    section_id = get_optional_int(
        request.form.get("section_id")
    )

    user_id = get_optional_int(
        request.form.get("user_id")
    )

    staff_role = request.form.get(
        "staff_role", ""
    ).strip().upper()

    is_primary = (
        request.form.get("is_primary") == "1"
    )

    if section_id is None or user_id is None:
        flash(
            "Please select a valid section and staff member.",
            "error"
        )
        return redirect(url_for("admin.assignments"))

    if staff_role not in MANAGED_STAFF_ROLES:
        flash("Please select a valid staff role.", "error")
        return redirect(url_for("admin.assignments"))

    if is_primary and staff_role != "INSTRUCTOR":
        flash(
            "Only an Instructor can be designated as Primary Instructor.",
            "error"
        )
        return redirect(url_for("admin.assignments"))

    try:
        db.execute("BEGIN IMMEDIATE")

        section = db.execute(
            """
            SELECT
                section_id,
                course_id,
                semester_id,
                is_active
            FROM SECTION
            WHERE section_id = ?
            """,
            (section_id,)
        ).fetchone()

        if section is None or not section["is_active"]:
            db.rollback()
            flash(
                "The selected section does not exist or is inactive.",
                "error"
            )
            return redirect(url_for("admin.assignments"))

        staff_user = db.execute(
            """
            SELECT
                user_id,
                full_name,
                role,
                is_active
            FROM USER
            WHERE user_id = ?
            """,
            (user_id,)
        ).fetchone()

        if staff_user is None or not staff_user["is_active"]:
            db.rollback()
            flash(
                "The selected staff account does not exist or is inactive.",
                "error"
            )
            return get_assignment_redirect(section, staff_role)

        if staff_user["role"] != staff_role:
            db.rollback()
            flash(
                "The selected staff member does not match the selected role.",
                "error"
            )
            return get_assignment_redirect(section, staff_role)

        duplicate = db.execute(
            """
            SELECT assignment_id
            FROM SECTION_STAFF_ASSIGNMENT
            WHERE section_id = ?
              AND user_id = ?
              AND staff_role = ?
            """,
            (
                section_id,
                user_id,
                staff_role
            )
        ).fetchone()

        if duplicate:
            db.rollback()
            flash(
                "This staff member is already assigned to this section.",
                "error"
            )
            return get_assignment_redirect(section, staff_role)

        if is_primary:
            existing_primary = db.execute(
                """
                SELECT assignment_id
                FROM SECTION_STAFF_ASSIGNMENT
                WHERE section_id = ?
                  AND staff_role = 'INSTRUCTOR'
                  AND is_primary = 1
                """,
                (section_id,)
            ).fetchone()

            if existing_primary:
                db.rollback()
                flash(
                    "This section already has a Primary Instructor. "
                    "Remove the existing primary assignment before "
                    "adding another one.",
                    "error"
                )
                return get_assignment_redirect(section, staff_role)

        db.execute(
            """
            INSERT INTO SECTION_STAFF_ASSIGNMENT (
                section_id,
                user_id,
                staff_role,
                is_primary
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                section_id,
                user_id,
                staff_role,
                1 if is_primary else 0
            )
        )

        db.commit()

        flash(
            f"{staff_user['full_name']} was assigned to the section successfully.",
            "success"
        )

        return get_assignment_redirect(section, staff_role)

    except sqlite3.IntegrityError:
        db.rollback()
        flash(
            "The assignment could not be created. It may already exist, "
            "or the section may already have a Primary Instructor.",
            "error"
        )

    except Exception:
        db.rollback()
        raise

    return redirect(url_for("admin.assignments"))


@admin_bp.route(
    "/assignments/<int:assignment_id>/remove",
    methods=["POST"]
)
def remove_staff_assignment(assignment_id):

    db = get_db()

    assignment = db.execute(
        """
        SELECT
            a.assignment_id,
            a.staff_role,
            u.full_name AS staff_name,
            s.section_id,
            s.section_code,
            s.course_id,
            s.semester_id,
            c.course_code
        FROM SECTION_STAFF_ASSIGNMENT a
        JOIN USER u
            ON u.user_id = a.user_id
        JOIN SECTION s
            ON s.section_id = a.section_id
        JOIN COURSE c
            ON c.course_id = s.course_id
        WHERE a.assignment_id = ?
        """,
        (assignment_id,)
    ).fetchone()

    if assignment is None:
        abort(404)

    try:
        db.execute("BEGIN IMMEDIATE")

        db.execute(
            """
            DELETE FROM SECTION_STAFF_ASSIGNMENT
            WHERE assignment_id = ?
            """,
            (assignment_id,)
        )

        db.commit()

        flash(
            f"The assignment for {assignment['staff_name']} "
            f"was removed from {assignment['course_code']} "
            f"Section {assignment['section_code']}.",
            "success"
        )

        section_context = {
            "semester_id": assignment["semester_id"],
            "course_id": assignment["course_id"]
        }

        return get_assignment_redirect(
            section_context,
            assignment["staff_role"]
        )

    except Exception:
        db.rollback()
        raise


# ============================================================
# ACADEMIC RECORDS - COMPLETED COURSES
# ============================================================

@admin_bp.route("/academic-records", methods=["GET"])
def academic_records():
    """View students' simulated course-completion attempts."""
    db = get_db()

    students = db.execute(
        """
        SELECT
            u.user_id,
            u.full_name,
            u.email,
            sp.student_number
        FROM USER u
        JOIN STUDENT_PROFILE sp
            ON sp.user_id = u.user_id
        WHERE u.role = 'STUDENT'
        ORDER BY u.full_name, u.user_id
        """
    ).fetchall()

    courses = db.execute(
        """
        SELECT
            course_id,
            course_code,
            title,
            is_active
        FROM COURSE
        ORDER BY course_code
        """
    ).fetchall()

    semesters = db.execute(
        """
        SELECT
            semester_id,
            code,
            name,
            start_date,
            end_date
        FROM SEMESTER
        ORDER BY start_date DESC, semester_id DESC
        """
    ).fetchall()

    student_ids = {row["user_id"] for row in students}
    course_ids = {row["course_id"] for row in courses}
    semester_ids = {row["semester_id"] for row in semesters}

    selected_student_id = get_optional_int(
        request.args.get("student_id")
    )
    selected_course_id = get_optional_int(
        request.args.get("course_id")
    )
    selected_semester_id = get_optional_int(
        request.args.get("semester_id")
    )
    status_filter = request.args.get("status", "ALL").strip().upper()
    search_query = request.args.get("q", "").strip()[:100]

    if selected_student_id not in student_ids:
        selected_student_id = None

    if selected_course_id not in course_ids:
        selected_course_id = None

    if selected_semester_id not in semester_ids:
        selected_semester_id = None

    if status_filter not in ACADEMIC_RESULT_STATUSES | {"ALL"}:
        status_filter = "ALL"

    conditions = []
    parameters = []

    if selected_student_id is not None:
        conditions.append("scr.student_id = ?")
        parameters.append(selected_student_id)

    if selected_course_id is not None:
        conditions.append("scr.course_id = ?")
        parameters.append(selected_course_id)

    if selected_semester_id is not None:
        conditions.append("scr.semester_id = ?")
        parameters.append(selected_semester_id)

    if status_filter != "ALL":
        conditions.append("scr.completion_status = ?")
        parameters.append(status_filter)

    if search_query:
        search_pattern = f"%{search_query}%"
        conditions.append(
            """
            (
                u.full_name LIKE ?
                OR u.email LIKE ?
                OR sp.student_number LIKE ?
                OR c.course_code LIKE ?
                OR c.title LIKE ?
            )
            """
        )
        parameters.extend([search_pattern] * 5)

    where_clause = (
        "WHERE " + " AND ".join(conditions)
        if conditions
        else ""
    )

    records = db.execute(
        f"""
        SELECT
            scr.completion_id,
            scr.student_id,
            scr.course_id,
            scr.semester_id,
            scr.completion_status,
            scr.completed_at,
            u.full_name AS student_name,
            u.email AS student_email,
            sp.student_number,
            c.course_code,
            c.title AS course_title,
            sem.code AS semester_code,
            sem.name AS semester_name
        FROM STUDENT_COMPLETED_COURSE scr
        JOIN STUDENT_PROFILE sp
            ON sp.user_id = scr.student_id
        JOIN USER u
            ON u.user_id = sp.user_id
        JOIN COURSE c
            ON c.course_id = scr.course_id
        JOIN SEMESTER sem
            ON sem.semester_id = scr.semester_id
        {where_clause}
        ORDER BY scr.completed_at DESC, scr.completion_id DESC
        LIMIT 300
        """,
        parameters
    ).fetchall()

    record_stats = {
        "total": get_count(
            db,
            "SELECT COUNT(*) AS total FROM STUDENT_COMPLETED_COURSE"
        ),
        "passed": get_count(
            db,
            """
            SELECT COUNT(*) AS total
            FROM STUDENT_COMPLETED_COURSE
            WHERE completion_status = 'PASSED'
            """
        ),
        "failed": get_count(
            db,
            """
            SELECT COUNT(*) AS total
            FROM STUDENT_COMPLETED_COURSE
            WHERE completion_status = 'FAILED'
            """
        )
    }

    return render_template(
        "admin/academic_records.html",
        students=students,
        courses=courses,
        semesters=semesters,
        records=records,
        record_stats=record_stats,
        selected_student_id=selected_student_id,
        selected_course_id=selected_course_id,
        selected_semester_id=selected_semester_id,
        status_filter=status_filter,
        search_query=search_query,
        today_utc=datetime.now(timezone.utc).date().isoformat()
    )


@admin_bp.route("/academic-records/create", methods=["POST"])
def create_academic_record():
    """Append a simulated PASSED or FAILED course attempt for a student."""
    student_id = get_optional_int(
        request.form.get("student_id")
    )
    course_id = get_optional_int(
        request.form.get("course_id")
    )
    semester_id = get_optional_int(
        request.form.get("semester_id")
    )
    completion_status = request.form.get(
        "completion_status", ""
    ).strip().upper()
    completed_date_value = request.form.get(
        "completed_at", ""
    ).strip()

    if None in (student_id, course_id, semester_id):
        flash(
            "Select a valid student, course, and semester.",
            "error"
        )
        return redirect(url_for("admin.academic_records"))

    if completion_status not in ACADEMIC_RESULT_STATUSES:
        flash("Select either PASSED or FAILED.", "error")
        return redirect(url_for("admin.academic_records"))

    try:
        completed_date = date.fromisoformat(completed_date_value)
    except (TypeError, ValueError):
        flash("Enter a valid course completion date.", "error")
        return redirect(url_for("admin.academic_records"))

    today_utc = datetime.now(timezone.utc).date()
    if completed_date > today_utc:
        flash("The completion date cannot be in the future.", "error")
        return redirect(url_for("admin.academic_records"))

    # Store an ISO-8601 UTC timestamp while retaining the selected date.
    completed_at = datetime.combine(
        completed_date,
        time.min,
        tzinfo=timezone.utc
    ).isoformat(timespec="seconds")

    db = get_db()

    try:
        db.execute("BEGIN IMMEDIATE")

        student = db.execute(
            """
            SELECT
                u.user_id,
                u.full_name
            FROM USER u
            JOIN STUDENT_PROFILE sp
                ON sp.user_id = u.user_id
            WHERE u.user_id = ?
              AND u.role = 'STUDENT'
            """,
            (student_id,)
        ).fetchone()

        if student is None:
            db.rollback()
            flash(
                "The selected account is not a valid student with a student profile.",
                "error"
            )
            return redirect(url_for("admin.academic_records"))

        course = db.execute(
            """
            SELECT course_id, course_code, title
            FROM COURSE
            WHERE course_id = ?
            """,
            (course_id,)
        ).fetchone()

        if course is None:
            db.rollback()
            flash("The selected course does not exist.", "error")
            return redirect(url_for("admin.academic_records"))

        semester = db.execute(
            """
            SELECT semester_id, code, name
            FROM SEMESTER
            WHERE semester_id = ?
            """,
            (semester_id,)
        ).fetchone()

        if semester is None:
            db.rollback()
            flash("The selected semester does not exist.", "error")
            return redirect(url_for("admin.academic_records"))

        cursor = db.execute(
            """
            INSERT INTO STUDENT_COMPLETED_COURSE (
                student_id,
                course_id,
                semester_id,
                completion_status,
                completed_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                student_id,
                course_id,
                semester_id,
                completion_status,
                completed_at
            )
        )

        completion_id = cursor.lastrowid
        db.commit()

        if completion_status == "PASSED":
            flash(
                f"PASSED result recorded for {student['full_name']} "
                f"in {course['course_code']}. This attempt can satisfy "
                "the course prerequisite.",
                "success"
            )
        else:
            flash(
                f"FAILED result recorded for {student['full_name']} "
                f"in {course['course_code']}. Failed attempts remain "
                "in the academic history and do not satisfy prerequisites.",
                "success"
            )

        return redirect(
            url_for(
                "admin.academic_records",
                student_id=student_id,
                course_id=course_id,
                semester_id=semester_id
            )
        )

    except sqlite3.IntegrityError:
        db.rollback()
        flash(
            "The academic record could not be saved. Check the selected records and try again.",
            "error"
        )

    except Exception:
        db.rollback()
        raise

    return redirect(url_for("admin.academic_records"))



# ============================================================
# ADMIN COURSE CATALOG MANAGEMENT
# ============================================================

COURSE_CATALOG_SPECIAL_DEPARTMENTS = {
    "Faculty Requirements",
    "University Requirements",
}


def _resolve_course_catalog_department(db, choice, existing=None):
    """
    Resolve a department selection without silently changing
    existing legacy department mappings.
    """

    choice = (choice or "").strip()

    if choice.startswith("D:"):
        department_id = get_optional_int(choice[2:])

        if department_id is None:
            return None, None, "Select a valid department."

        department = db.execute(
            """
            SELECT department_id, department_name, is_active
            FROM DEPARTMENT
            WHERE department_id = ?
            """,
            (department_id,)
        ).fetchone()

        if department is None:
            return None, None, "The selected department does not exist."

        if not department["is_active"]:
            same_existing_department = (
                existing is not None
                and existing["department_id"] == department_id
            )

            if not same_existing_department:
                return None, None, "The selected department is inactive."

        return (
            department["department_name"],
            department_id,
            None
        )

    if choice.startswith("S:"):
        label = choice[2:]

        if label not in COURSE_CATALOG_SPECIAL_DEPARTMENTS:
            return None, None, "Invalid academic requirement category."

        return label, None, None

    if choice.startswith("L:") and existing is not None:
        legacy_label = choice[2:]

        if (
            existing["department_id"] is None
            and existing["department"] == legacy_label
        ):
            return legacy_label, None, None

    return None, None, "Select a valid department."


@admin_bp.route("/courses", methods=["GET"])
def course_catalog():
    """Display and filter the simulated course catalogue."""

    db = get_db()

    search_query = request.args.get("q", "").strip()
    status_filter = request.args.get("status", "ALL").strip().upper()

    if status_filter not in {"ALL", "ACTIVE", "INACTIVE"}:
        status_filter = "ALL"

    conditions = []
    parameters = []

    if status_filter == "ACTIVE":
        conditions.append("c.is_active = 1")
    elif status_filter == "INACTIVE":
        conditions.append("c.is_active = 0")

    if search_query:
        conditions.append(
            """
            (
                LOWER(c.course_code) LIKE LOWER(?)
                OR LOWER(c.title) LIKE LOWER(?)
                OR LOWER(c.department) LIKE LOWER(?)
            )
            """
        )

        search_value = f"%{search_query}%"
        parameters.extend([
            search_value,
            search_value,
            search_value
        ])

    where_clause = (
        "WHERE " + " AND ".join(conditions)
        if conditions
        else ""
    )

    total_courses = get_count(
        db,
        "SELECT COUNT(*) AS total FROM COURSE"
    )

    active_courses = get_count(
        db,
        """
        SELECT COUNT(*) AS total
        FROM COURSE
        WHERE is_active = 1
        """
    )

    inactive_courses = total_courses - active_courses

    filtered_count = get_count(
        db,
        f"""
        SELECT COUNT(*) AS total
        FROM COURSE c
        {where_clause}
        """,
        tuple(parameters)
    )

    page_size = 20
    page = max(
        1,
        get_optional_int(request.args.get("page")) or 1
    )

    total_pages = max(
        1,
        (filtered_count + page_size - 1) // page_size
    )

    page = min(page, total_pages)
    offset = (page - 1) * page_size

    courses = db.execute(
        f"""
        SELECT
            c.course_id,
            c.course_code,
            c.title,
            c.credits,
            c.department,
            c.department_id,
            c.is_active,

            COALESCE(
                d.department_name,
                c.department
            ) AS department_display

        FROM COURSE c

        LEFT JOIN DEPARTMENT d
            ON d.department_id = c.department_id

        {where_clause}

        ORDER BY c.course_code
        LIMIT ? OFFSET ?
        """,
        tuple(parameters) + (page_size, offset)
    ).fetchall()

    departments = db.execute(
        """
        SELECT
            department_id,
            department_name,
            is_active
        FROM DEPARTMENT
        ORDER BY department_name
        """
    ).fetchall()

    editing_course = None

    edit_id = get_optional_int(
        request.args.get("edit_id")
    )

    if edit_id is not None:
        row = db.execute(
            """
            SELECT
                c.*,
                d.department_name AS linked_department_name
            FROM COURSE c
            LEFT JOIN DEPARTMENT d
                ON d.department_id = c.department_id
            WHERE c.course_id = ?
            LIMIT 1
            """,
            (edit_id,)
        ).fetchone()

        if row is not None:
            editing_course = dict(row)

            if editing_course["department_id"] is not None:
                editing_course["department_choice"] = (
                    f"D:{editing_course['department_id']}"
                )

            elif editing_course["department"] in (
                COURSE_CATALOG_SPECIAL_DEPARTMENTS
            ):
                editing_course["department_choice"] = (
                    f"S:{editing_course['department']}"
                )

            else:
                # Keep an existing unlinked department label unchanged.
                editing_course["department_choice"] = (
                    f"L:{editing_course['department']}"
                )

    return render_template(
        "admin/courses.html",
        courses=courses,
        departments=departments,
        editing_course=editing_course,
        search_query=search_query,
        status_filter=status_filter,
        total_courses=total_courses,
        active_courses=active_courses,
        inactive_courses=inactive_courses,
        filtered_count=filtered_count,
        page=page,
        total_pages=total_pages
    )


@admin_bp.route("/courses/create", methods=["POST"])
def create_course():
    """Create a new course in the simulated catalogue."""

    course_code = " ".join(
        request.form.get("course_code", "").strip().upper().split()
    )

    title = request.form.get("title", "").strip()
    credits = get_optional_int(request.form.get("credits"))
    department_choice = request.form.get(
        "department_choice", ""
    ).strip()

    if not course_code or len(course_code) > 40:
        flash("Enter a valid course code (maximum 40 characters).", "error")
        return redirect(url_for("admin.course_catalog"))

    if any(
        not (character.isalnum() or character in " -")
        for character in course_code
    ):
        flash("The course code contains unsupported characters.", "error")
        return redirect(url_for("admin.course_catalog"))

    if not title or len(title) > 200:
        flash("Enter a valid course title (maximum 200 characters).", "error")
        return redirect(url_for("admin.course_catalog"))

    if credits is None or credits <= 0:
        flash("Course credits must be a positive whole number.", "error")
        return redirect(url_for("admin.course_catalog"))

    db = get_db()

    try:
        db.execute("BEGIN IMMEDIATE")

        department, department_id, error = (
            _resolve_course_catalog_department(
                db,
                department_choice
            )
        )

        if error:
            db.rollback()
            flash(error, "error")
            return redirect(url_for("admin.course_catalog"))

        duplicate = db.execute(
            """
            SELECT course_id
            FROM COURSE
            WHERE UPPER(course_code) = ?
            LIMIT 1
            """,
            (course_code,)
        ).fetchone()

        if duplicate is not None:
            db.rollback()
            flash("A course with this code already exists.", "error")
            return redirect(url_for("admin.course_catalog"))

        db.execute(
            """
            INSERT INTO COURSE (
                course_code,
                title,
                credits,
                department,
                is_active,
                department_id
            )
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (
                course_code,
                title,
                credits,
                department,
                department_id
            )
        )

        db.commit()

        flash(
            f"{course_code} was added to the course catalogue.",
            "success"
        )

    except sqlite3.IntegrityError:
        db.rollback()
        flash(
            "The course could not be created. Check for duplicate values.",
            "error"
        )

    except Exception:
        db.rollback()
        raise

    return redirect(url_for("admin.course_catalog"))


@admin_bp.route(
    "/courses/<int:course_id>/update",
    methods=["POST"]
)
def update_course(course_id):
    """Update the basic information of an existing course."""

    course_code = " ".join(
        request.form.get("course_code", "").strip().upper().split()
    )

    title = request.form.get("title", "").strip()
    credits = get_optional_int(request.form.get("credits"))
    department_choice = request.form.get(
        "department_choice", ""
    ).strip()

    if not course_code or len(course_code) > 40:
        flash("Enter a valid course code.", "error")
        return redirect(
            url_for("admin.course_catalog", edit_id=course_id)
        )

    if any(
        not (character.isalnum() or character in " -")
        for character in course_code
    ):
        flash("The course code contains unsupported characters.", "error")
        return redirect(
            url_for("admin.course_catalog", edit_id=course_id)
        )

    if not title or len(title) > 200:
        flash("Enter a valid course title.", "error")
        return redirect(
            url_for("admin.course_catalog", edit_id=course_id)
        )

    if credits is None or credits <= 0:
        flash("Course credits must be a positive whole number.", "error")
        return redirect(
            url_for("admin.course_catalog", edit_id=course_id)
        )

    db = get_db()

    try:
        db.execute("BEGIN IMMEDIATE")

        existing = db.execute(
            """
            SELECT
                course_id,
                department,
                department_id
            FROM COURSE
            WHERE course_id = ?
            """,
            (course_id,)
        ).fetchone()

        if existing is None:
            db.rollback()
            flash("The selected course was not found.", "error")
            return redirect(url_for("admin.course_catalog"))

        department, department_id, error = (
            _resolve_course_catalog_department(
                db,
                department_choice,
                existing=existing
            )
        )

        if error:
            db.rollback()
            flash(error, "error")
            return redirect(
                url_for("admin.course_catalog", edit_id=course_id)
            )

        duplicate = db.execute(
            """
            SELECT course_id
            FROM COURSE
            WHERE UPPER(course_code) = ?
              AND course_id <> ?
            LIMIT 1
            """,
            (course_code, course_id)
        ).fetchone()

        if duplicate is not None:
            db.rollback()
            flash("Another course already uses this code.", "error")
            return redirect(
                url_for("admin.course_catalog", edit_id=course_id)
            )

        db.execute(
            """
            UPDATE COURSE
            SET
                course_code = ?,
                title = ?,
                credits = ?,
                department = ?,
                department_id = ?
            WHERE course_id = ?
            """,
            (
                course_code,
                title,
                credits,
                department,
                department_id,
                course_id
            )
        )

        db.commit()

        flash(
            f"{course_code} was updated successfully.",
            "success"
        )

    except sqlite3.IntegrityError:
        db.rollback()
        flash("The course update was rejected by a database constraint.", "error")

    except Exception:
        db.rollback()
        raise

    return redirect(url_for("admin.course_catalog"))


@admin_bp.route(
    "/courses/<int:course_id>/toggle-status",
    methods=["POST"]
)
def toggle_course_status(course_id):
    """
    Activate or deactivate a course without deleting it.

    Existing sections, meetings, plans, prerequisites and academic
    history are preserved.
    """

    db = get_db()

    try:
        db.execute("BEGIN IMMEDIATE")

        course = db.execute(
            """
            SELECT course_code, is_active
            FROM COURSE
            WHERE course_id = ?
            """,
            (course_id,)
        ).fetchone()

        if course is None:
            db.rollback()
            flash("The selected course was not found.", "error")
            return redirect(url_for("admin.course_catalog"))

        new_status = 0 if course["is_active"] else 1

        db.execute(
            """
            UPDATE COURSE
            SET is_active = ?
            WHERE course_id = ?
            """,
            (new_status, course_id)
        )

        db.commit()

        action = "activated" if new_status else "deactivated"

        flash(
            f"{course['course_code']} was {action}.",
            "success"
        )

    except Exception:
        db.rollback()
        raise

    return redirect(url_for("admin.course_catalog"))


# ============================================================
# ADMIN COURSE COMPONENTS MANAGEMENT
# ============================================================

COURSE_COMPONENT_TYPES = {
    "LECTURE",
    "LAB",
    "TUTORIAL"
}


def _read_course_component_form():

    component_code = " ".join(
        request.form.get("component_code", "").strip().upper().split()
    )

    component_name = request.form.get(
        "component_name", ""
    ).strip()

    component_type = request.form.get(
        "component_type", ""
    ).strip().upper()

    display_order = get_optional_int(
        request.form.get("display_order")
    )

    is_required = (
        1
        if request.form.get("is_required") == "1"
        else 0
    )

    if not component_code or len(component_code) > 30:
        return None, "Enter a valid component code (maximum 30 characters)."

    if any(
        not (
            character.isalnum()
            or character in " -_"
        )
        for character in component_code
    ):
        return None, "The component code contains unsupported characters."

    if not component_name or len(component_name) > 150:
        return None, "Enter a valid component name (maximum 150 characters)."

    if component_type not in COURSE_COMPONENT_TYPES:
        return None, "Select a valid component type."

    if display_order is None or display_order <= 0:
        return None, "Display order must be a positive whole number."

    return {
        "component_code": component_code,
        "component_name": component_name,
        "component_type": component_type,
        "display_order": display_order,
        "is_required": is_required
    }, None


@admin_bp.route(
    "/courses/<int:course_id>/components",
    methods=["GET"]
)
def course_components(course_id):
    """Display and manage the components belonging to one course."""

    db = get_db()

    course = db.execute(
        """
        SELECT
            course_id,
            course_code,
            title,
            credits,
            department,
            is_active
        FROM COURSE
        WHERE course_id = ?
        """,
        (course_id,)
    ).fetchone()

    if course is None:
        abort(404)

    components = db.execute(
        """
        SELECT
            cc.component_id,
            cc.course_id,
            cc.component_code,
            cc.component_type,
            cc.component_name,
            cc.is_required,
            cc.display_order,

            COUNT(s.section_id) AS linked_section_count

        FROM COURSE_COMPONENT cc

        LEFT JOIN SECTION s
            ON s.component_id = cc.component_id

        WHERE cc.course_id = ?

        GROUP BY
            cc.component_id,
            cc.course_id,
            cc.component_code,
            cc.component_type,
            cc.component_name,
            cc.is_required,
            cc.display_order

        ORDER BY
            cc.display_order,
            cc.component_id
        """,
        (course_id,)
    ).fetchall()

    total_components = len(components)

    required_components = sum(
        1 for component in components
        if component["is_required"]
    )

    total_linked_sections = sum(
        component["linked_section_count"]
        for component in components
    )

    return render_template(
        "admin/course_components.html",
        course=course,
        components=components,
        total_components=total_components,
        required_components=required_components,
        total_linked_sections=total_linked_sections
    )


@admin_bp.route(
    "/courses/<int:course_id>/components/create",
    methods=["POST"]
)
def create_course_component(course_id):
    """Create a new component without modifying existing sections."""

    form_data, error = _read_course_component_form()

    if error:
        flash(error, "error")
        return redirect(
            url_for("admin.course_components", course_id=course_id)
        )

    db = get_db()

    try:
        db.execute("BEGIN IMMEDIATE")

        course = db.execute(
            """
            SELECT course_id, course_code
            FROM COURSE
            WHERE course_id = ?
            """,
            (course_id,)
        ).fetchone()

        if course is None:
            db.rollback()
            abort(404)

        duplicate = db.execute(
            """
            SELECT component_id
            FROM COURSE_COMPONENT
            WHERE course_id = ?
              AND UPPER(component_code) = ?
            LIMIT 1
            """,
            (
                course_id,
                form_data["component_code"]
            )
        ).fetchone()

        if duplicate is not None:
            db.rollback()

            flash(
                "This component code already exists for this course.",
                "error"
            )

            return redirect(
                url_for("admin.course_components", course_id=course_id)
            )

        db.execute(
            """
            INSERT INTO COURSE_COMPONENT (
                course_id,
                component_code,
                component_type,
                component_name,
                is_required,
                display_order
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                course_id,
                form_data["component_code"],
                form_data["component_type"],
                form_data["component_name"],
                form_data["is_required"],
                form_data["display_order"]
            )
        )

        db.commit()

        flash(
            (
                f"{form_data['component_code']} was added "
                f"to {course['course_code']}."
            ),
            "success"
        )

    except sqlite3.IntegrityError:
        db.rollback()

        flash(
            "The component could not be created because of a database constraint.",
            "error"
        )

    except Exception:
        db.rollback()
        raise

    return redirect(
        url_for("admin.course_components", course_id=course_id)
    )


@admin_bp.route(
    "/courses/<int:course_id>/components/<int:component_id>/update",
    methods=["POST"]
)
def update_course_component(course_id, component_id):
    """Update component details while protecting linked sections."""

    form_data, error = _read_course_component_form()

    if error:
        flash(error, "error")
        return redirect(
            url_for("admin.course_components", course_id=course_id)
        )

    db = get_db()

    try:
        db.execute("BEGIN IMMEDIATE")

        existing = db.execute(
            """
            SELECT
                component_id,
                course_id,
                component_code,
                component_type,
                component_name,
                is_required,
                display_order
            FROM COURSE_COMPONENT
            WHERE component_id = ?
              AND course_id = ?
            """,
            (component_id, course_id)
        ).fetchone()

        if existing is None:
            db.rollback()

            flash(
                "The selected course component was not found.",
                "error"
            )

            return redirect(
                url_for("admin.course_components", course_id=course_id)
            )

        linked_sections = get_count(
            db,
            """
            SELECT COUNT(*) AS total
            FROM SECTION
            WHERE component_id = ?
            """,
            (component_id,)
        )

        # Changing the component type or requirement status can
        # affect existing academic sections and timetable generation.
        if linked_sections > 0 and (
            form_data["component_type"] != existing["component_type"]
            or form_data["is_required"] != existing["is_required"]
        ):
            db.rollback()

            flash(
                (
                    "Component type and required status cannot be changed "
                    "while sections are linked to this component."
                ),
                "error"
            )

            return redirect(
                url_for("admin.course_components", course_id=course_id)
            )

        duplicate = db.execute(
            """
            SELECT component_id
            FROM COURSE_COMPONENT
            WHERE course_id = ?
              AND UPPER(component_code) = ?
              AND component_id <> ?
            LIMIT 1
            """,
            (
                course_id,
                form_data["component_code"],
                component_id
            )
        ).fetchone()

        if duplicate is not None:
            db.rollback()

            flash(
                "Another component in this course already uses this code.",
                "error"
            )

            return redirect(
                url_for("admin.course_components", course_id=course_id)
            )

        db.execute(
            """
            UPDATE COURSE_COMPONENT
            SET
                component_code = ?,
                component_type = ?,
                component_name = ?,
                is_required = ?,
                display_order = ?
            WHERE component_id = ?
              AND course_id = ?
            """,
            (
                form_data["component_code"],
                form_data["component_type"],
                form_data["component_name"],
                form_data["is_required"],
                form_data["display_order"],
                component_id,
                course_id
            )
        )

        db.commit()

        flash(
            (
                f"{form_data['component_code']} "
                "was updated successfully."
            ),
            "success"
        )

    except sqlite3.IntegrityError:
        db.rollback()

        flash(
            "The component update was rejected by a database constraint.",
            "error"
        )

    except Exception:
        db.rollback()
        raise

    return redirect(
        url_for("admin.course_components", course_id=course_id)
    )


# ============================================================
# ADMIN COURSE PREREQUISITES MANAGEMENT
# ============================================================


def _would_create_prerequisite_cycle(
    db,
    course_id,
    prerequisite_course_id
):
    """
    Check whether adding:

        course_id -> prerequisite_course_id

    would create a cycle in the existing prerequisite graph.

    Each edge means that a course requires another course.
    """

    rows = db.execute(
        """
        SELECT
            course_id,
            prerequisite_course_id
        FROM COURSE_PREREQUISITE
        """
    ).fetchall()

    graph = {}

    for row in rows:
        graph.setdefault(
            row["course_id"], []
        ).append(row["prerequisite_course_id"])

    pending = [prerequisite_course_id]
    visited = set()

    while pending:

        current_course_id = pending.pop()

        if current_course_id == course_id:
            return True

        if current_course_id in visited:
            continue

        visited.add(current_course_id)

        pending.extend(
            graph.get(current_course_id, [])
        )

    return False


@admin_bp.route(
    "/courses/<int:course_id>/prerequisites",
    methods=["GET"]
)
def course_prerequisites(course_id):
    """Display prerequisite relationships for one course."""

    db = get_db()

    course = db.execute(
        """
        SELECT
            course_id,
            course_code,
            title,
            credits,
            department,
            is_active
        FROM COURSE
        WHERE course_id = ?
        """,
        (course_id,)
    ).fetchone()

    if course is None:
        abort(404)

    prerequisites = db.execute(
        """
        SELECT
            p.course_id AS prerequisite_course_id,
            p.course_code,
            p.title,
            p.credits,
            p.is_active

        FROM COURSE_PREREQUISITE cp

        JOIN COURSE p
            ON p.course_id = cp.prerequisite_course_id

        WHERE cp.course_id = ?

        ORDER BY p.course_code
        """,
        (course_id,)
    ).fetchall()

    available_courses = db.execute(
        """
        SELECT
            c.course_id,
            c.course_code,
            c.title,
            c.is_active

        FROM COURSE c

        WHERE c.course_id <> ?

          AND NOT EXISTS (
              SELECT 1
              FROM COURSE_PREREQUISITE cp
              WHERE cp.course_id = ?
                AND cp.prerequisite_course_id = c.course_id
          )

        ORDER BY c.course_code
        """,
        (course_id, course_id)
    ).fetchall()

    total_prerequisites = len(prerequisites)

    active_prerequisites = sum(
        1 for prerequisite in prerequisites
        if prerequisite["is_active"]
    )

    inactive_prerequisites = (
        total_prerequisites - active_prerequisites
    )

    return render_template(
        "admin/course_prerequisites.html",
        course=course,
        prerequisites=prerequisites,
        available_courses=available_courses,
        total_prerequisites=total_prerequisites,
        active_prerequisites=active_prerequisites,
        inactive_prerequisites=inactive_prerequisites
    )


@admin_bp.route(
    "/courses/<int:course_id>/prerequisites/create",
    methods=["POST"]
)
def create_course_prerequisite(course_id):
    """Add one prerequisite relationship safely."""

    prerequisite_course_id = get_optional_int(
        request.form.get("prerequisite_course_id")
    )

    if prerequisite_course_id is None or prerequisite_course_id <= 0:
        flash("Select a valid prerequisite course.", "error")

        return redirect(
            url_for("admin.course_prerequisites", course_id=course_id)
        )

    if prerequisite_course_id == course_id:
        flash(
            "A course cannot be a prerequisite of itself.",
            "error"
        )

        return redirect(
            url_for("admin.course_prerequisites", course_id=course_id)
        )

    db = get_db()

    try:
        db.execute("BEGIN IMMEDIATE")

        course = db.execute(
            """
            SELECT course_id, course_code
            FROM COURSE
            WHERE course_id = ?
            """,
            (course_id,)
        ).fetchone()

        prerequisite = db.execute(
            """
            SELECT course_id, course_code
            FROM COURSE
            WHERE course_id = ?
            """,
            (prerequisite_course_id,)
        ).fetchone()

        if course is None or prerequisite is None:
            db.rollback()

            flash(
                "The selected course or prerequisite was not found.",
                "error"
            )

            return redirect(url_for("admin.course_catalog"))

        existing = db.execute(
            """
            SELECT 1
            FROM COURSE_PREREQUISITE
            WHERE course_id = ?
              AND prerequisite_course_id = ?
            LIMIT 1
            """,
            (course_id, prerequisite_course_id)
        ).fetchone()

        if existing is not None:
            db.rollback()

            flash(
                "This prerequisite relationship already exists.",
                "error"
            )

            return redirect(
                url_for("admin.course_prerequisites", course_id=course_id)
            )

        if _would_create_prerequisite_cycle(
            db,
            course_id,
            prerequisite_course_id
        ):
            db.rollback()

            flash(
                (
                    "This relationship would create a prerequisite cycle. "
                    "The relationship was not added."
                ),
                "error"
            )

            return redirect(
                url_for("admin.course_prerequisites", course_id=course_id)
            )

        db.execute(
            """
            INSERT INTO COURSE_PREREQUISITE (
                course_id,
                prerequisite_course_id
            )
            VALUES (?, ?)
            """,
            (
                course_id,
                prerequisite_course_id
            )
        )

        db.commit()

        flash(
            (
                f"{prerequisite['course_code']} was added as a prerequisite "
                f"for {course['course_code']}."
            ),
            "success"
        )

    except sqlite3.IntegrityError:
        db.rollback()

        flash(
            "The prerequisite relationship was rejected by a database constraint.",
            "error"
        )

    except Exception:
        db.rollback()
        raise

    return redirect(
        url_for("admin.course_prerequisites", course_id=course_id)
    )


@admin_bp.route(
    (
        "/courses/<int:course_id>/prerequisites/"
        "<int:prerequisite_course_id>/remove"
    ),
    methods=["POST"]
)
def remove_course_prerequisite(
    course_id,
    prerequisite_course_id
):
    """Remove one specific prerequisite relationship."""

    db = get_db()

    try:
        db.execute("BEGIN IMMEDIATE")

        relationship = db.execute(
            """
            SELECT
                c.course_code,
                p.course_code AS prerequisite_code

            FROM COURSE_PREREQUISITE cp

            JOIN COURSE c
                ON c.course_id = cp.course_id

            JOIN COURSE p
                ON p.course_id = cp.prerequisite_course_id

            WHERE cp.course_id = ?
              AND cp.prerequisite_course_id = ?
            """,
            (
                course_id,
                prerequisite_course_id
            )
        ).fetchone()

        if relationship is None:
            db.rollback()

            flash(
                "The selected prerequisite relationship was not found.",
                "error"
            )

            return redirect(
                url_for("admin.course_prerequisites", course_id=course_id)
            )

        db.execute(
            """
            DELETE FROM COURSE_PREREQUISITE
            WHERE course_id = ?
              AND prerequisite_course_id = ?
            """,
            (
                course_id,
                prerequisite_course_id
            )
        )

        db.commit()

        flash(
            (
                f"{relationship['prerequisite_code']} was removed "
                f"from the prerequisites of {relationship['course_code']}."
            ),
            "success"
        )

    except Exception:
        db.rollback()
        raise

    return redirect(
        url_for("admin.course_prerequisites", course_id=course_id)
    )
# ============================================================
# FR-04: SEMESTERS, COURSE OFFERINGS, SECTIONS AND MEETINGS
# ============================================================

FR04_DAYS = {
    "SATURDAY",
    "SUNDAY",
    "MONDAY",
    "TUESDAY",
    "WEDNESDAY",
    "THURSDAY",
    "FRIDAY",
}


def _fr04_offerings_redirect(course_id, semester_id=None):
    values = {"course_id": course_id}

    if semester_id is not None:
        values["semester_id"] = semester_id

    return redirect(url_for("admin.course_offerings", **values))


def _fr04_read_semester_form():
    code = request.form.get("code", "").strip().upper()
    name = request.form.get("name", "").strip()
    start_text = request.form.get("start_date", "").strip()
    end_text = request.form.get("end_date", "").strip()

    if not code or not name or not start_text or not end_text:
        return None, "All semester fields are required."

    if len(code) > 30 or len(name) > 100:
        return None, "Semester code or name is too long."

    try:
        start_date = date.fromisoformat(start_text)
        end_date = date.fromisoformat(end_text)
    except ValueError:
        return None, "Enter valid semester dates."

    if end_date <= start_date:
        return None, "The semester end date must be after its start date."

    return {
        "code": code,
        "name": name,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
    }, None


def _fr04_read_section_form():
    section_code = request.form.get("section_code", "").strip().upper()
    capacity_text = request.form.get("capacity", "").strip()

    if not section_code or not capacity_text:
        return None, "Section code and capacity are required."

    if len(section_code) > 20:
        return None, "Section code cannot exceed 20 characters."

    if any(character.isspace() for character in section_code):
        return None, "Section code cannot contain spaces."

    try:
        capacity = int(capacity_text)
    except (TypeError, ValueError):
        return None, "Capacity must be a whole number."

    if capacity <= 0:
        return None, "Capacity must be greater than zero."

    return {
        "section_code": section_code,
        "capacity": capacity,
    }, None


def _fr04_read_meeting_form():
    day = request.form.get("day_of_week", "").strip().upper()
    start_text = request.form.get("start_time", "").strip()
    end_text = request.form.get("end_time", "").strip()
    location = request.form.get("location", "").strip() or None

    if day not in FR04_DAYS:
        return None, "Select a valid day of the week."

    if not start_text or not end_text:
        return None, "Meeting start and end times are required."

    try:
        start_value = datetime.strptime(start_text, "%H:%M").time()
        end_value = datetime.strptime(end_text, "%H:%M").time()
    except ValueError:
        return None, "Enter meeting times in HH:MM format."

    if start_value.strftime("%H:%M") != start_text:
        return None, "Enter the start time in HH:MM format."

    if end_value.strftime("%H:%M") != end_text:
        return None, "Enter the end time in HH:MM format."

    if end_value <= start_value:
        return None, "Meeting end time must be after its start time."

    if location and len(location) > 150:
        return None, "Meeting location cannot exceed 150 characters."

    return {
        "day_of_week": day,
        "start_time": start_text,
        "end_time": end_text,
        "location": location,
    }, None


def _fr04_section_is_referenced(db, section_id):
    row = db.execute(
        """
        SELECT
            EXISTS (
                SELECT 1
                FROM STUDENT_PLAN_SECTION
                WHERE section_id = ?
            )
            OR
            EXISTS (
                SELECT 1
                FROM TIMETABLE_SECTION
                WHERE section_id = ?
            ) AS is_referenced
        """,
        (section_id, section_id)
    ).fetchone()

    return bool(row["is_referenced"])


def _fr04_meeting_overlap(
    db,
    section_id,
    day,
    start_time,
    end_time,
    excluded_meeting_id=None
):
    query = """
        SELECT 1
        FROM SECTION_MEETING
        WHERE section_id = ?
          AND day_of_week = ?
          AND start_time < ?
          AND end_time > ?
    """

    parameters = [
        section_id,
        day,
        end_time,
        start_time,
    ]

    if excluded_meeting_id is not None:
        query += " AND meeting_id != ?"
        parameters.append(excluded_meeting_id)

    query += " LIMIT 1"

    return db.execute(query, parameters).fetchone() is not None


# ------------------------------------------------------------
# SEMESTER MANAGEMENT
# ------------------------------------------------------------

@admin_bp.route("/semesters")
def semesters():
    db = get_db()

    semester_rows = db.execute(
        """
        SELECT
            semester_id,
            code,
            name,
            start_date,
            end_date,
            is_current
        FROM SEMESTER
        ORDER BY start_date DESC, semester_id DESC
        """
    ).fetchall()

    return render_template(
        "admin/semesters.html",
        semesters=semester_rows
    )


@admin_bp.route("/semesters/create", methods=["POST"])
def create_semester():
    db = get_db()
    values, error = _fr04_read_semester_form()

    if error:
        flash(error, "error")
        return redirect(url_for("admin.semesters"))

    try:
        db.execute(
            """
            INSERT INTO SEMESTER (
                code,
                name,
                start_date,
                end_date,
                is_current
            )
            VALUES (?, ?, ?, ?, 0)
            """,
            (
                values["code"],
                values["name"],
                values["start_date"],
                values["end_date"],
            )
        )

        db.commit()

        flash("Semester created successfully.", "success")

    except sqlite3.IntegrityError:
        db.rollback()
        flash(
            "The semester could not be created. Its code may already exist.",
            "error"
        )

    return redirect(url_for("admin.semesters"))


@admin_bp.route(
    "/semesters/<int:semester_id>/update",
    methods=["POST"]
)
def update_semester(semester_id):
    db = get_db()
    values, error = _fr04_read_semester_form()

    if error:
        flash(error, "error")
        return redirect(url_for("admin.semesters"))

    semester = db.execute(
        """
        SELECT semester_id
        FROM SEMESTER
        WHERE semester_id = ?
        """,
        (semester_id,)
    ).fetchone()

    if semester is None:
        flash("The selected semester was not found.", "error")
        return redirect(url_for("admin.semesters"))

    try:
        db.execute(
            """
            UPDATE SEMESTER
            SET
                code = ?,
                name = ?,
                start_date = ?,
                end_date = ?
            WHERE semester_id = ?
            """,
            (
                values["code"],
                values["name"],
                values["start_date"],
                values["end_date"],
                semester_id,
            )
        )

        db.commit()
        flash("Semester updated successfully.", "success")

    except sqlite3.IntegrityError:
        db.rollback()
        flash(
            "The semester update was rejected. Check its code and dates.",
            "error"
        )

    return redirect(url_for("admin.semesters"))


@admin_bp.route(
    "/semesters/<int:semester_id>/set-current",
    methods=["POST"]
)
def set_current_semester(semester_id):
    db = get_db()

    try:
        db.execute("BEGIN IMMEDIATE")

        semester = db.execute(
            """
            SELECT semester_id
            FROM SEMESTER
            WHERE semester_id = ?
            """,
            (semester_id,)
        ).fetchone()

        if semester is None:
            db.rollback()
            flash("The selected semester was not found.", "error")
            return redirect(url_for("admin.semesters"))

        db.execute(
            "UPDATE SEMESTER SET is_current = 0"
        )

        db.execute(
            """
            UPDATE SEMESTER
            SET is_current = 1
            WHERE semester_id = ?
            """,
            (semester_id,)
        )

        db.commit()
        flash("Current semester updated successfully.", "success")

    except Exception:
        db.rollback()
        raise

    return redirect(url_for("admin.semesters"))


# ------------------------------------------------------------
# COURSE OFFERINGS
# ------------------------------------------------------------

@admin_bp.route("/courses/<int:course_id>/offerings")
def course_offerings(course_id):
    db = get_db()

    course = db.execute(
        """
        SELECT
            course_id,
            course_code,
            title,
            credits,
            is_active
        FROM COURSE
        WHERE course_id = ?
        """,
        (course_id,)
    ).fetchone()

    if course is None:
        abort(404)

    semester_rows = db.execute(
        """
        SELECT
            semester_id,
            code,
            name,
            start_date,
            end_date,
            is_current
        FROM SEMESTER
        ORDER BY start_date DESC, semester_id DESC
        """
    ).fetchall()

    selected_semester_id = get_optional_int(
        request.args.get("semester_id")
    )

    valid_semester_ids = {
        row["semester_id"] for row in semester_rows
    }

    if selected_semester_id not in valid_semester_ids:
        current_semester = next(
            (
                row for row in semester_rows
                if row["is_current"]
            ),
            None
        )

        if current_semester is None and semester_rows:
            current_semester = semester_rows[0]

        selected_semester_id = (
            current_semester["semester_id"]
            if current_semester else None
        )

    selected_semester = next(
        (
            row for row in semester_rows
            if row["semester_id"] == selected_semester_id
        ),
        None
    )

    components = db.execute(
        """
        SELECT
            component_id,
            component_code,
            component_type,
            component_name,
            is_required,
            display_order
        FROM COURSE_COMPONENT
        WHERE course_id = ?
        ORDER BY display_order, component_id
        """,
        (course_id,)
    ).fetchall()

    sections = []

    if selected_semester_id is not None:
        rows = db.execute(
            """
            SELECT
                s.section_id,
                s.section_code,
                s.capacity,
                s.enrolled_count,
                s.is_active,
                s.component_id,

                cc.component_code,
                cc.component_type,
                cc.component_name,

                sm.meeting_id,
                sm.day_of_week,
                sm.start_time,
                sm.end_time,
                sm.location

            FROM SECTION s

            LEFT JOIN COURSE_COMPONENT cc
                ON cc.component_id = s.component_id
               AND cc.course_id = s.course_id

            LEFT JOIN SECTION_MEETING sm
                ON sm.section_id = s.section_id

            WHERE s.course_id = ?
              AND s.semester_id = ?

            ORDER BY
                s.section_code,
                s.section_id,
                sm.day_of_week,
                sm.start_time
            """,
            (course_id, selected_semester_id)
        ).fetchall()

        sections_by_id = {}

        for row in rows:
            section_id = row["section_id"]

            if section_id not in sections_by_id:
                sections_by_id[section_id] = {
                    "section_id": section_id,
                    "section_code": row["section_code"],
                    "capacity": row["capacity"],
                    "enrolled_count": row["enrolled_count"],
                    "is_active": row["is_active"],
                    "component_id": row["component_id"],
                    "component_code": row["component_code"],
                    "component_type": row["component_type"],
                    "component_name": row["component_name"],
                    "meetings": [],
                }

            if row["meeting_id"] is not None:
                sections_by_id[section_id]["meetings"].append({
                    "meeting_id": row["meeting_id"],
                    "day_of_week": row["day_of_week"],
                    "start_time": row["start_time"],
                    "end_time": row["end_time"],
                    "location": row["location"],
                })

        sections = list(sections_by_id.values())

    return render_template(
        "admin/course_offerings.html",
        course=course,
        semesters=semester_rows,
        selected_semester=selected_semester,
        components=components,
        sections=sections,
        days=(
            "SATURDAY",
            "SUNDAY",
            "MONDAY",
            "TUESDAY",
            "WEDNESDAY",
            "THURSDAY",
            "FRIDAY",
        )
    )


# ------------------------------------------------------------
# SECTION MANAGEMENT
# ------------------------------------------------------------

@admin_bp.route(
    "/courses/<int:course_id>/offerings/sections/create",
    methods=["POST"]
)
def create_course_section(course_id):
    db = get_db()

    semester_id = get_optional_int(
        request.form.get("semester_id")
    )
    component_id = get_optional_int(
        request.form.get("component_id")
    )

    values, error = _fr04_read_section_form()

    if error:
        flash(error, "error")
        return _fr04_offerings_redirect(course_id, semester_id)

    if semester_id is None or component_id is None:
        flash("Select a semester and course component.", "error")
        return _fr04_offerings_redirect(course_id, semester_id)

    course = db.execute(
        """
        SELECT course_id, is_active
        FROM COURSE
        WHERE course_id = ?
        """,
        (course_id,)
    ).fetchone()

    if course is None:
        abort(404)

    if not course["is_active"]:
        flash("New offerings cannot be created for an inactive course.", "error")
        return _fr04_offerings_redirect(course_id, semester_id)

    semester = db.execute(
        """
        SELECT semester_id
        FROM SEMESTER
        WHERE semester_id = ?
        """,
        (semester_id,)
    ).fetchone()

    component = db.execute(
        """
        SELECT component_id
        FROM COURSE_COMPONENT
        WHERE component_id = ?
          AND course_id = ?
        """,
        (component_id, course_id)
    ).fetchone()

    if semester is None or component is None:
        flash("The selected semester or component is invalid.", "error")
        return _fr04_offerings_redirect(course_id, semester_id)

    duplicate = db.execute(
        """
        SELECT 1
        FROM SECTION
        WHERE course_id = ?
          AND semester_id = ?
          AND UPPER(section_code) = UPPER(?)
        LIMIT 1
        """,
        (
            course_id,
            semester_id,
            values["section_code"],
        )
    ).fetchone()

    if duplicate:
        flash(
            (
                "This section code is already used by this course "
                "in the selected semester. Use a different code, "
                "even when choosing another component."
            ),
            "error"
        )
        return _fr04_offerings_redirect(course_id, semester_id)

    try:
        db.execute(
            """
            INSERT INTO SECTION (
                course_id,
                semester_id,
                section_code,
                capacity,
                enrolled_count,
                is_active,
                component_id
            )
            VALUES (?, ?, ?, ?, 0, 1, ?)
            """,
            (
                course_id,
                semester_id,
                values["section_code"],
                values["capacity"],
                component_id,
            )
        )

        db.commit()
        flash("Course section created successfully.", "success")

    except sqlite3.IntegrityError:
        db.rollback()
        flash(
            "The section could not be created because a database constraint was violated.",
            "error"
        )

    return _fr04_offerings_redirect(course_id, semester_id)


@admin_bp.route(
    (
        "/courses/<int:course_id>/offerings/"
        "sections/<int:section_id>/update"
    ),
    methods=["POST"]
)
def update_course_section(course_id, section_id):
    db = get_db()

    values, error = _fr04_read_section_form()
    semester_id = get_optional_int(
        request.form.get("semester_id")
    )

    if error:
        flash(error, "error")
        return _fr04_offerings_redirect(course_id, semester_id)

    section = db.execute(
        """
        SELECT
            section_id,
            semester_id,
            capacity,
            enrolled_count
        FROM SECTION
        WHERE section_id = ?
          AND course_id = ?
        """,
        (section_id, course_id)
    ).fetchone()

    if section is None:
        flash("The selected section was not found.", "error")
        return _fr04_offerings_redirect(course_id, semester_id)

    if values["capacity"] < section["enrolled_count"]:
        flash(
            "Capacity cannot be lower than the current enrolled count.",
            "error"
        )
        return _fr04_offerings_redirect(
            course_id,
            section["semester_id"]
        )

    duplicate = db.execute(
        """
        SELECT 1
        FROM SECTION
        WHERE course_id = ?
          AND semester_id = ?
          AND UPPER(section_code) = UPPER(?)
          AND section_id != ?
        LIMIT 1
        """,
        (
            course_id,
            section["semester_id"],
            values["section_code"],
            section_id,
        )
    ).fetchone()

    if duplicate:
        flash(
            "This section code is already used by another section of this course.",
            "error"
        )
        return _fr04_offerings_redirect(
            course_id,
            section["semester_id"]
        )

    try:
        db.execute(
            """
            UPDATE SECTION
            SET section_code = ?,
                capacity = ?
            WHERE section_id = ?
              AND course_id = ?
            """,
            (
                values["section_code"],
                values["capacity"],
                section_id,
                course_id,
            )
        )

        db.commit()
        flash("Section updated successfully.", "success")

    except sqlite3.IntegrityError:
        db.rollback()
        flash(
            "The section update was rejected by a database constraint.",
            "error"
        )

    return _fr04_offerings_redirect(
        course_id,
        section["semester_id"]
    )


@admin_bp.route(
    (
        "/courses/<int:course_id>/offerings/"
        "sections/<int:section_id>/toggle-status"
    ),
    methods=["POST"]
)
def toggle_course_section_status(course_id, section_id):
    db = get_db()

    section = db.execute(
        """
        SELECT
            section_id,
            semester_id,
            is_active
        FROM SECTION
        WHERE section_id = ?
          AND course_id = ?
        """,
        (section_id, course_id)
    ).fetchone()

    if section is None:
        flash("The selected section was not found.", "error")
        return _fr04_offerings_redirect(course_id)

    new_status = 0 if section["is_active"] else 1

    if new_status == 0 and _fr04_section_is_referenced(
        db,
        section_id
    ):
        flash(
            (
                "This section is used in a saved student plan or timetable. "
                "Remove those references before deactivating it."
            ),
            "error"
        )
        return _fr04_offerings_redirect(
            course_id,
            section["semester_id"]
        )

    db.execute(
        """
        UPDATE SECTION
        SET is_active = ?
        WHERE section_id = ?
          AND course_id = ?
        """,
        (
            new_status,
            section_id,
            course_id,
        )
    )

    db.commit()

    flash(
        "Section activated successfully."
        if new_status
        else "Section deactivated successfully.",
        "success"
    )

    return _fr04_offerings_redirect(
        course_id,
        section["semester_id"]
    )


# ------------------------------------------------------------
# SECTION MEETING MANAGEMENT
# ------------------------------------------------------------

@admin_bp.route(
    (
        "/courses/<int:course_id>/offerings/"
        "sections/<int:section_id>/meetings/create"
    ),
    methods=["POST"]
)
def create_course_section_meeting(course_id, section_id):
    db = get_db()

    section = db.execute(
        """
        SELECT section_id, semester_id
        FROM SECTION
        WHERE section_id = ?
          AND course_id = ?
        """,
        (section_id, course_id)
    ).fetchone()

    if section is None:
        flash("The selected section was not found.", "error")
        return _fr04_offerings_redirect(course_id)

    if _fr04_section_is_referenced(db, section_id):
        flash(
            (
                "This section is referenced by a saved student plan or timetable. "
                "A new meeting cannot be added until those references are removed."
            ),
            "error"
        )
        return _fr04_offerings_redirect(
            course_id,
            section["semester_id"]
        )

    values, error = _fr04_read_meeting_form()

    if error:
        flash(error, "error")
        return _fr04_offerings_redirect(
            course_id,
            section["semester_id"]
        )

    if _fr04_meeting_overlap(
        db,
        section_id,
        values["day_of_week"],
        values["start_time"],
        values["end_time"],
    ):
        flash(
            "This meeting overlaps another meeting of the same section.",
            "error"
        )
        return _fr04_offerings_redirect(
            course_id,
            section["semester_id"]
        )

    try:
        db.execute(
            """
            INSERT INTO SECTION_MEETING (
                section_id,
                day_of_week,
                start_time,
                end_time,
                location
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                section_id,
                values["day_of_week"],
                values["start_time"],
                values["end_time"],
                values["location"],
            )
        )

        db.commit()
        flash("Section meeting created successfully.", "success")

    except sqlite3.IntegrityError:
        db.rollback()
        flash(
            "The meeting could not be created because a database constraint was violated.",
            "error"
        )

    return _fr04_offerings_redirect(
        course_id,
        section["semester_id"]
    )


@admin_bp.route(
    (
        "/courses/<int:course_id>/offerings/"
        "sections/<int:section_id>/meetings/"
        "<int:meeting_id>/update"
    ),
    methods=["POST"]
)
def update_course_section_meeting(
    course_id,
    section_id,
    meeting_id
):
    db = get_db()

    meeting = db.execute(
        """
        SELECT
            sm.meeting_id,
            s.semester_id
        FROM SECTION_MEETING sm
        JOIN SECTION s
            ON s.section_id = sm.section_id
        WHERE sm.meeting_id = ?
          AND sm.section_id = ?
          AND s.course_id = ?
        """,
        (
            meeting_id,
            section_id,
            course_id,
        )
    ).fetchone()

    if meeting is None:
        flash("The selected meeting was not found.", "error")
        return _fr04_offerings_redirect(course_id)

    if _fr04_section_is_referenced(db, section_id):
        flash(
            (
                "This section is referenced by a saved student plan or timetable. "
                "Its meeting cannot be changed until those references are removed."
            ),
            "error"
        )
        return _fr04_offerings_redirect(
            course_id,
            meeting["semester_id"]
        )

    values, error = _fr04_read_meeting_form()

    if error:
        flash(error, "error")
        return _fr04_offerings_redirect(
            course_id,
            meeting["semester_id"]
        )

    if _fr04_meeting_overlap(
        db,
        section_id,
        values["day_of_week"],
        values["start_time"],
        values["end_time"],
        excluded_meeting_id=meeting_id
    ):
        flash(
            "This meeting overlaps another meeting of the same section.",
            "error"
        )
        return _fr04_offerings_redirect(
            course_id,
            meeting["semester_id"]
        )

    try:
        db.execute(
            """
            UPDATE SECTION_MEETING
            SET
                day_of_week = ?,
                start_time = ?,
                end_time = ?,
                location = ?
            WHERE meeting_id = ?
              AND section_id = ?
            """,
            (
                values["day_of_week"],
                values["start_time"],
                values["end_time"],
                values["location"],
                meeting_id,
                section_id,
            )
        )

        db.commit()
        flash("Section meeting updated successfully.", "success")

    except sqlite3.IntegrityError:
        db.rollback()
        flash(
            "The meeting update was rejected by a database constraint.",
            "error"
        )

    return _fr04_offerings_redirect(
        course_id,
        meeting["semester_id"]
    )


@admin_bp.route(
    (
        "/courses/<int:course_id>/offerings/"
        "sections/<int:section_id>/meetings/"
        "<int:meeting_id>/remove"
    ),
    methods=["POST"]
)
def remove_course_section_meeting(
    course_id,
    section_id,
    meeting_id
):
    db = get_db()

    section = db.execute(
        """
        SELECT
            section_id,
            semester_id,
            is_active
        FROM SECTION
        WHERE section_id = ?
          AND course_id = ?
        """,
        (section_id, course_id)
    ).fetchone()

    if section is None:
        flash("The selected section was not found.", "error")
        return _fr04_offerings_redirect(course_id)

    meeting = db.execute(
        """
        SELECT meeting_id
        FROM SECTION_MEETING
        WHERE meeting_id = ?
          AND section_id = ?
        """,
        (meeting_id, section_id)
    ).fetchone()

    if meeting is None:
        flash("The selected meeting was not found.", "error")
        return _fr04_offerings_redirect(
            course_id,
            section["semester_id"]
        )

    if _fr04_section_is_referenced(db, section_id):
        flash(
            (
                "This section is referenced by a saved student plan or timetable. "
                "Its meeting cannot be removed."
            ),
            "error"
        )
        return _fr04_offerings_redirect(
            course_id,
            section["semester_id"]
        )

    meeting_count = db.execute(
        """
        SELECT COUNT(*) AS total
        FROM SECTION_MEETING
        WHERE section_id = ?
        """,
        (section_id,)
    ).fetchone()["total"]

    if section["is_active"] and meeting_count <= 1:
        flash(
            (
                "The last meeting of an active section cannot be removed. "
                "Deactivate the section first if it should no longer be offered."
            ),
            "error"
        )
        return _fr04_offerings_redirect(
            course_id,
            section["semester_id"]
        )

    db.execute(
        """
        DELETE FROM SECTION_MEETING
        WHERE meeting_id = ?
          AND section_id = ?
        """,
        (meeting_id, section_id)
    )

    db.commit()

    flash("Section meeting removed successfully.", "success")

    return _fr04_offerings_redirect(
        course_id,
        section["semester_id"]
    )
# ============================================================
# GPA SCALE MANAGEMENT
# ============================================================

def _read_gpa_scale_form():

    letter_grade = request.form.get(
        "letter_grade",
        ""
    ).strip().upper()

    min_text = request.form.get(
        "min_score",
        ""
    ).strip()

    max_text = request.form.get(
        "max_score",
        ""
    ).strip()

    points_text = request.form.get(
        "grade_points",
        ""
    ).strip()

    if not all([
        letter_grade,
        min_text,
        max_text,
        points_text
    ]):
        return None, "All GPA scale fields are required."

    if len(letter_grade) > 10:
        return None, "Letter grade cannot exceed 10 characters."

    try:
        min_score = float(min_text)
        max_score = float(max_text)
        grade_points = float(points_text)

    except (TypeError, ValueError):
        return None, "Enter valid numeric values."

    if not all(map(
        math.isfinite,
        (min_score, max_score, grade_points)
    )):
        return None, "All numeric values must be finite."

    if min_score < 0 or max_score > 100:
        return None, "Score ranges must be between 0 and 100."

    if max_score < min_score:
        return None, "Maximum score must be greater than or equal to minimum score."

    if grade_points < 0:
        return None, "Grade points cannot be negative."

    return {
        "letter_grade": letter_grade,
        "min_score": min_score,
        "max_score": max_score,
        "grade_points": grade_points
    }, None


def _gpa_scale_has_overlap(
    db,
    min_score,
    max_score,
    excluded_id=None
):

    query = """
        SELECT grade_scale_id, letter_grade
        FROM GPA_SCALE
        WHERE NOT (
            max_score < ?
            OR min_score > ?
        )
    """

    parameters = [
        min_score,
        max_score
    ]

    if excluded_id is not None:
        query += " AND grade_scale_id != ?"
        parameters.append(excluded_id)

    query += " LIMIT 1"

    return db.execute(
        query,
        parameters
    ).fetchone()


@admin_bp.route("/gpa-scale", methods=["GET"])
def gpa_scale():

    db = get_db()

    grade_scales = db.execute(
        """
        SELECT
            gs.grade_scale_id,
            gs.letter_grade,
            gs.min_score,
            gs.max_score,
            gs.grade_points,
            COUNT(ge.gpa_entry_id) AS usage_count

        FROM GPA_SCALE gs

        LEFT JOIN GPA_ENTRY ge
            ON ge.grade_scale_id = gs.grade_scale_id

        GROUP BY
            gs.grade_scale_id,
            gs.letter_grade,
            gs.min_score,
            gs.max_score,
            gs.grade_points

        ORDER BY
            gs.min_score DESC,
            gs.letter_grade
        """
    ).fetchall()

    return render_template(
        "admin/gpa_scale.html",
        grade_scales=grade_scales
    )


@admin_bp.route(
    "/gpa-scale/create",
    methods=["POST"]
)
def create_gpa_scale():

    db = get_db()

    values, error = _read_gpa_scale_form()

    if error:
        flash(error, "error")
        return redirect(url_for("admin.gpa_scale"))

    try:

        db.execute("BEGIN IMMEDIATE")

        overlap = _gpa_scale_has_overlap(
            db,
            values["min_score"],
            values["max_score"]
        )

        if overlap:

            db.rollback()

            flash(
                (
                    f"This numeric range overlaps the existing "
                    f"{overlap['letter_grade']} grade range."
                ),
                "error"
            )

            return redirect(url_for("admin.gpa_scale"))

        db.execute(
            """
            INSERT INTO GPA_SCALE (
                letter_grade,
                min_score,
                max_score,
                grade_points
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                values["letter_grade"],
                values["min_score"],
                values["max_score"],
                values["grade_points"]
            )
        )

        db.commit()

        flash(
            f"Grade {values['letter_grade']} created successfully.",
            "success"
        )

    except sqlite3.IntegrityError:

        db.rollback()

        flash(
            "The grade could not be created. Its letter grade may already exist.",
            "error"
        )

    except Exception:

        db.rollback()
        raise

    return redirect(url_for("admin.gpa_scale"))


@admin_bp.route(
    "/gpa-scale/<int:grade_scale_id>/update",
    methods=["POST"]
)
def update_gpa_scale(grade_scale_id):

    db = get_db()

    values, error = _read_gpa_scale_form()

    if error:
        flash(error, "error")
        return redirect(url_for("admin.gpa_scale"))

    existing = db.execute(
        """
        SELECT grade_scale_id
        FROM GPA_SCALE
        WHERE grade_scale_id = ?
        """,
        (grade_scale_id,)
    ).fetchone()

    if existing is None:

        flash(
            "The selected GPA scale entry was not found.",
            "error"
        )

        return redirect(url_for("admin.gpa_scale"))

    try:

        db.execute("BEGIN IMMEDIATE")

        overlap = _gpa_scale_has_overlap(
            db,
            values["min_score"],
            values["max_score"],
            excluded_id=grade_scale_id
        )

        if overlap:

            db.rollback()

            flash(
                (
                    f"This range overlaps the existing "
                    f"{overlap['letter_grade']} grade range."
                ),
                "error"
            )

            return redirect(url_for("admin.gpa_scale"))

        db.execute(
            """
            UPDATE GPA_SCALE

            SET
                letter_grade = ?,
                min_score = ?,
                max_score = ?,
                grade_points = ?

            WHERE grade_scale_id = ?
            """,
            (
                values["letter_grade"],
                values["min_score"],
                values["max_score"],
                values["grade_points"],
                grade_scale_id
            )
        )

        db.commit()

        flash(
            f"Grade {values['letter_grade']} updated successfully.",
            "success"
        )

    except sqlite3.IntegrityError:

        db.rollback()

        flash(
            "The update was rejected. The letter grade may already exist.",
            "error"
        )

    except Exception:

        db.rollback()
        raise

    return redirect(url_for("admin.gpa_scale"))


@admin_bp.route(
    "/gpa-scale/<int:grade_scale_id>/delete",
    methods=["POST"]
)
def delete_gpa_scale(grade_scale_id):

    db = get_db()

    try:

        db.execute("BEGIN IMMEDIATE")

        grade = db.execute(
            """
            SELECT
                grade_scale_id,
                letter_grade
            FROM GPA_SCALE
            WHERE grade_scale_id = ?
            """,
            (grade_scale_id,)
        ).fetchone()

        if grade is None:

            db.rollback()

            flash(
                "The selected grade scale entry was not found.",
                "error"
            )

            return redirect(url_for("admin.gpa_scale"))

        usage_count = db.execute(
            """
            SELECT COUNT(*) AS total
            FROM GPA_ENTRY
            WHERE grade_scale_id = ?
            """,
            (grade_scale_id,)
        ).fetchone()["total"]

        if usage_count > 0:

            db.rollback()

            flash(
                (
                    f"Grade {grade['letter_grade']} is used by "
                    f"{usage_count} GPA record(s) and cannot be deleted."
                ),
                "error"
            )

            return redirect(url_for("admin.gpa_scale"))

        db.execute(
            """
            DELETE FROM GPA_SCALE
            WHERE grade_scale_id = ?
            """,
            (grade_scale_id,)
        )

        db.commit()

        flash(
            f"Grade {grade['letter_grade']} deleted successfully.",
            "success"
        )

    except Exception:

        db.rollback()
        raise

    return redirect(url_for("admin.gpa_scale"))


@admin_bp.route(
    "/gpa-scale/load-demo",
    methods=["POST"]
)
def load_demo_gpa_scale():

    db = get_db()

    demo_scale = [
        ("A", 90.00, 100.00, 4.00),
        ("A-", 85.00, 89.99, 3.70),
        ("B+", 80.00, 84.99, 3.30),
        ("B", 75.00, 79.99, 3.00),
        ("B-", 70.00, 74.99, 2.70),
        ("C+", 65.00, 69.99, 2.30),
        ("C", 60.00, 64.99, 2.00),
        ("D", 50.00, 59.99, 1.00),
        ("F", 0.00, 49.99, 0.00),
    ]

    try:

        db.execute("BEGIN IMMEDIATE")

        existing_count = db.execute(
            "SELECT COUNT(*) FROM GPA_SCALE"
        ).fetchone()[0]

        if existing_count > 0:

            db.rollback()

            flash(
                (
                    "The demo scale can only be loaded when the GPA scale "
                    "table is empty. Existing scale records were preserved."
                ),
                "error"
            )

            return redirect(url_for("admin.gpa_scale"))

        db.executemany(
            """
            INSERT INTO GPA_SCALE (
                letter_grade,
                min_score,
                max_score,
                grade_points
            )
            VALUES (?, ?, ?, ?)
            """,
            demo_scale
        )

        db.commit()

        flash(
            (
                "Demo 4.0 GPA scale loaded successfully. "
                "Review and adjust it to match the approved university grading policy."
            ),
            "success"
        )

    except sqlite3.IntegrityError:

        db.rollback()

        flash(
            "The demo GPA scale could not be loaded.",
            "error"
        )

    except Exception:

        db.rollback()
        raise

    return redirect(url_for("admin.gpa_scale"))