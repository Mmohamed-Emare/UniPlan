
from datetime import datetime, timezone
import sqlite3

from flask import (
    Blueprint,
    abort,
    current_app,
    render_template,
    request,
    session,
    redirect,
    url_for
)

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)

from app.database.connection import get_db
from app.blueprints.auth.forms import validate_registration_data


auth_bp = Blueprint("auth", __name__)

SUPPORTED_ROLES = {"STUDENT", "TA", "INSTRUCTOR", "ADMIN"}


def _redirect_to_role_dashboard(role):
    """
    Redirect the authenticated user to the dashboard configured
    for their role.

    STUDENT uses the existing auth.dashboard route.
    Other roles use endpoint names configured in Flask settings:

        ROLE_DASHBOARD_ENDPOINTS = {
            "TA": "some_blueprint.dashboard",
            "INSTRUCTOR": "some_blueprint.dashboard",
            "ADMIN": "some_blueprint.dashboard"
        }

    The configured endpoint must actually be registered.
    """

    role = str(role).strip().upper()

    if role == "STUDENT":
        return redirect(url_for("auth.dashboard"))

    endpoint_map = current_app.config.get(
        "ROLE_DASHBOARD_ENDPOINTS",
        {}
    )

    endpoint = endpoint_map.get(role)

    if endpoint and endpoint in current_app.view_functions:
        return redirect(url_for(endpoint))

    return None


def _workspace_not_configured(role):
    """
    Return a clear message when the account is valid but
    its role-specific dashboard has not been registered yet.
    """

    role_names = {
        "TA": "Teaching Assistant",
        "INSTRUCTOR": "Instructor",
        "ADMIN": "Administrator"
    }

    role_name = role_names.get(role, "User")

    return render_template(
        "login.html",
        error=(
            f"Your {role_name} account is valid, but its workspace "
            "is not configured yet. Please contact the administrator."
        )
    ), 503


def _get_active_session_user(db):
    """
    Reload the authenticated user from the database.

    This prevents relying only on an old session role and also
    checks whether the account is still active.
    """

    user_id = session.get("user_id")

    if user_id is None:
        return None

    user = db.execute(
        """
        SELECT
            user_id,
            full_name,
            email,
            role,
            is_active
        FROM USER
        WHERE user_id = ?
        """,
        (user_id,)
    ).fetchone()

    if user is None or not user["is_active"]:
        session.clear()
        return None

    role = str(user["role"]).strip().upper()

    if role not in SUPPORTED_ROLES:
        session.clear()
        return None

    # Refresh session information using the database values.
    session["user_id"] = user["user_id"]
    session["full_name"] = user["full_name"]
    session["role"] = role

    return user


@auth_bp.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        db = get_db()

        user = db.execute(
            """
            SELECT
                user_id,
                email,
                password_hash,
                full_name,
                role,
                is_active
            FROM USER
            WHERE email = ?
            """,
            (email,)
        ).fetchone()

        if (
            user is None
            or not user["is_active"]
            or not check_password_hash(user["password_hash"], password)
        ):
            return render_template(
                "login.html",
                error="Invalid email or password."
            ), 401

        role = str(user["role"]).strip().upper()

        if role not in SUPPORTED_ROLES:
            return render_template(
                "login.html",
                error="This account has an unsupported role. Please contact the administrator."
            ), 403

        session.clear()

        session["user_id"] = user["user_id"]
        session["full_name"] = user["full_name"]
        session["role"] = role

        response = _redirect_to_role_dashboard(role)

        if response is not None:
            return response

        # The credentials and role are valid, but the role-specific
        # dashboard route has not been configured in the application.
        session.clear()

        return _workspace_not_configured(role)

    return render_template("login.html")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        error = validate_registration_data(request.form)

        if error:
            return render_template("register.html", error=error), 400

        full_name = request.form["full_name"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        student_number = request.form["student_number"].strip()
        program = request.form["program"].strip()
        academic_level = int(request.form["academic_level"])

        db = get_db()

        existing_user = db.execute(
            "SELECT user_id FROM USER WHERE email = ?",
            (email,)
        ).fetchone()

        if existing_user:
            return render_template(
                "register.html",
                error="This email is already registered."
            ), 409

        existing_student = db.execute(
            "SELECT user_id FROM STUDENT_PROFILE WHERE student_number = ?",
            (student_number,)
        ).fetchone()

        if existing_student:
            return render_template(
                "register.html",
                error="This student number is already registered."
            ), 409

        password_hash = generate_password_hash(password)
        created_at = datetime.now(timezone.utc).isoformat()

        try:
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
                VALUES (?, ?, ?, 'STUDENT', 1, ?)
                """,
                (email, password_hash, full_name, created_at)
            )

            user_id = cursor.lastrowid

            db.execute(
                """
                INSERT INTO STUDENT_PROFILE (
                    user_id,
                    student_number,
                    program,
                    academic_level
                )
                VALUES (?, ?, ?, ?)
                """,
                (user_id, student_number, program, academic_level)
            )

            db.commit()

        except sqlite3.IntegrityError:
            db.rollback()

            return render_template(
                "register.html",
                error="Could not create the account. Please check your information."
            ), 409

        return render_template(
            "register.html",
            success="Your account has been created successfully!"
        ), 201

    return render_template("register.html")


@auth_bp.route("/dashboard")
def dashboard():

    # 1. Check whether the user is logged in.
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    db = get_db()

    # 2. Reload the user and verify the account and role.
    authenticated_user = _get_active_session_user(db)

    if authenticated_user is None:
        return redirect(url_for("auth.login"))

    role = authenticated_user["role"]

    # 3. The Student Dashboard is restricted to STUDENT accounts.
    if role != "STUDENT":

        response = _redirect_to_role_dashboard(role)

        if response is not None:
            return response

        return _workspace_not_configured(role)

    student_id = authenticated_user["user_id"]

    # 4. Get user and student profile information.
    profile = db.execute(
        """
        SELECT
            u.user_id,
            u.full_name,
            u.email,
            u.role,
            sp.student_number,
            sp.program,
            sp.academic_level
        FROM USER u
        LEFT JOIN STUDENT_PROFILE sp
            ON sp.user_id = u.user_id
        WHERE u.user_id = ?
        """,
        (student_id,)
    ).fetchone()

    if profile is None or profile["student_number"] is None:
        session.clear()
        return redirect(url_for("auth.login"))

    # 5. Get the current semester.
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

    semester_id = (
        current_semester["semester_id"]
        if current_semester is not None
        else None
    )

    # 6. Initialize dashboard data.
    courses = []
    weekly_schedule = []
    upcoming_assignments = []
    active_timetable = None
    latest_plan = None
    plan_id = None

    # 7. Resolve the same latest My Plan used by Schedule Lab, then prefer
    # its explicitly selected timetable when one exists.
    if semester_id is not None:
        latest_plan = db.execute(
            """
            SELECT plan_id
            FROM STUDENT_COURSE_PLAN
            WHERE student_id = ?
              AND semester_id = ?
            ORDER BY created_at DESC, plan_id DESC
            LIMIT 1
            """,
            (student_id, semester_id)
        ).fetchone()

        if latest_plan is not None:
            plan_id = latest_plan["plan_id"]
            active_timetable = db.execute(
                """
                SELECT timetable_id, name, generation_mode, generated_at
                FROM TIMETABLE
                WHERE plan_id = ?
                  AND is_selected = 1
                ORDER BY generated_at DESC, timetable_id DESC
                LIMIT 1
                """,
                (plan_id,)
            ).fetchone()

        if active_timetable is not None:
            # One row per course; section_codes includes every selected
            # required component (for example Lecture and Lab).
            courses = db.execute(
                """
                SELECT
                    c.course_id,
                    c.course_code,
                    c.title,
                    c.credits,
                    GROUP_CONCAT(s.section_code, ', ') AS section_codes
                FROM TIMETABLE_SECTION ts
                JOIN SECTION s
                    ON s.section_id = ts.section_id
                JOIN COURSE c
                    ON c.course_id = s.course_id
                WHERE ts.timetable_id = ?
                GROUP BY c.course_id, c.course_code, c.title, c.credits
                ORDER BY c.course_code
                """,
                (active_timetable["timetable_id"],)
            ).fetchall()

            # Include every meeting belonging to every selected timetable
            # section; do not truncate the list, so Labs are not hidden.
            weekly_schedule = db.execute(
                """
                SELECT
                    sm.meeting_id,
                    sm.day_of_week,
                    sm.start_time,
                    sm.end_time,
                    sm.location,
                    c.course_code,
                    c.title AS course_title,
                    s.section_code,
                    cc.component_type,
                    cc.component_code
                FROM TIMETABLE_SECTION ts
                JOIN SECTION s
                    ON s.section_id = ts.section_id
                JOIN COURSE c
                    ON c.course_id = s.course_id
                LEFT JOIN COURSE_COMPONENT cc
                    ON cc.component_id = s.component_id
                JOIN SECTION_MEETING sm
                    ON sm.section_id = s.section_id
                WHERE ts.timetable_id = ?
                ORDER BY
                    CASE UPPER(sm.day_of_week)
                        WHEN 'SUNDAY' THEN 1
                        WHEN 'MONDAY' THEN 2
                        WHEN 'TUESDAY' THEN 3
                        WHEN 'WEDNESDAY' THEN 4
                        WHEN 'THURSDAY' THEN 5
                        WHEN 'FRIDAY' THEN 6
                        WHEN 'SATURDAY' THEN 7
                        ELSE 8
                    END,
                    sm.start_time,
                    c.course_code,
                    cc.display_order,
                    s.section_code
                """,
                (active_timetable["timetable_id"],)
            ).fetchall()
        elif plan_id is not None:
            # Backward-compatible fallback: before a timetable is selected,
            # continue showing the student's manually selected My Plan.
            courses = db.execute(
                """
                SELECT
                    c.course_id,
                    c.course_code,
                    c.title,
                    c.credits,
                    GROUP_CONCAT(s.section_code, ', ') AS section_codes
                FROM STUDENT_PLAN_SECTION ps
                JOIN SECTION s
                    ON s.section_id = ps.section_id
                JOIN COURSE c
                    ON c.course_id = s.course_id
                WHERE ps.plan_id = ?
                GROUP BY c.course_id, c.course_code, c.title, c.credits
                ORDER BY c.course_code
                """,
                (plan_id,)
            ).fetchall()

            weekly_schedule = db.execute(
                """
                SELECT
                    sm.meeting_id,
                    sm.day_of_week,
                    sm.start_time,
                    sm.end_time,
                    sm.location,
                    c.course_code,
                    c.title AS course_title,
                    s.section_code,
                    cc.component_type,
                    cc.component_code
                FROM STUDENT_PLAN_SECTION ps
                JOIN SECTION s
                    ON s.section_id = ps.section_id
                JOIN COURSE c
                    ON c.course_id = s.course_id
                LEFT JOIN COURSE_COMPONENT cc
                    ON cc.component_id = s.component_id
                JOIN SECTION_MEETING sm
                    ON sm.section_id = s.section_id
                WHERE ps.plan_id = ?
                ORDER BY
                    CASE UPPER(sm.day_of_week)
                        WHEN 'SUNDAY' THEN 1
                        WHEN 'MONDAY' THEN 2
                        WHEN 'TUESDAY' THEN 3
                        WHEN 'WEDNESDAY' THEN 4
                        WHEN 'THURSDAY' THEN 5
                        WHEN 'FRIDAY' THEN 6
                        WHEN 'SATURDAY' THEN 7
                        ELSE 8
                    END,
                    sm.start_time,
                    c.course_code,
                    cc.display_order,
                    s.section_code
                """,
                (plan_id,)
            ).fetchall()

        # 9. Get upcoming assignments for courses in the latest My Plan.
        assignment_rows = db.execute(
            """
            SELECT
                a.assignment_id,
                a.title,
                a.description,
                a.due_at,
                c.course_code,
                c.title AS course_title
            FROM ASSIGNMENT a
            JOIN COURSE c
                ON c.course_id = a.course_id
            WHERE a.semester_id = ?
              AND EXISTS (
                  SELECT 1
                  FROM STUDENT_COURSE_PLAN p
                  JOIN STUDENT_PLAN_SECTION ps
                      ON ps.plan_id = p.plan_id
                  JOIN SECTION s
                      ON s.section_id = ps.section_id
                  WHERE p.plan_id = ?
                    AND s.course_id = a.course_id
              )
              AND a.due_at >= ?
            ORDER BY a.due_at ASC
            LIMIT 5
            """,
            (
                semester_id,
                plan_id,
                datetime.now(timezone.utc).isoformat()
            )
        ).fetchall()

        upcoming_assignments = assignment_rows

    # 10. Get personal task statistics.
    task_counts = db.execute(
        """
        SELECT
            COUNT(*) AS total,
            SUM(
                CASE
                    WHEN LOWER(status) IN ('completed', 'done')
                    THEN 1
                    ELSE 0
                END
            ) AS completed,
            SUM(
                CASE
                    WHEN LOWER(status) NOT IN ('completed', 'done')
                    THEN 1
                    ELSE 0
                END
            ) AS pending
        FROM PERSONAL_TASK
        WHERE student_id = ?
        """,
        (student_id,)
    ).fetchone()

    # 11. Get the latest personal tasks.
    recent_tasks = db.execute(
        """
        SELECT
            task_id,
            title,
            description,
            due_at,
            priority,
            status,
            estimated_minutes,
            created_at
        FROM PERSONAL_TASK
        WHERE student_id = ?
        ORDER BY
            CASE WHEN due_at IS NULL THEN 1 ELSE 0 END,
            due_at ASC,
            created_at DESC
        LIMIT 5
        """,
        (student_id,)
    ).fetchall()

    # 12. Calculate GPA from available GPA entries.
    gpa_rows = db.execute(
        """
        SELECT
            ge.course_id,
            ge.semester_id,
            gs.grade_points,
            c.credits,
            ge.created_at
        FROM GPA_ENTRY ge
        JOIN GPA_SCALE gs
            ON gs.grade_scale_id = ge.grade_scale_id
        JOIN COURSE c
            ON c.course_id = ge.course_id
        WHERE ge.student_id = ?
        ORDER BY ge.created_at DESC
        """,
        (student_id,)
    ).fetchall()

    # Keep only the latest GPA entry for each course and semester.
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
            total_weighted_points += float(grade_points) * float(credits)
            total_credits += float(credits)

    calculated_gpa = (
        total_weighted_points / total_credits
        if total_credits > 0
        else None
    )

    # 13. Prepare dashboard statistics.
    dashboard_stats = {
        "course_count": len(courses),
        "weekly_sessions": len(weekly_schedule),
        "gpa": calculated_gpa,
        "pending_tasks": task_counts["pending"] or 0,
        "upcoming_assignments": len(upcoming_assignments)
    }

    # 14. Render the Student Dashboard.
    return render_template(
        "dashboard.html",
        full_name=profile["full_name"],
        role=profile["role"],
        student_profile=profile,
        current_semester=current_semester,
        active_timetable=active_timetable,
        dashboard_stats=dashboard_stats,
        task_counts=task_counts,
        recent_tasks=recent_tasks,
        courses=courses,
        weekly_schedule=weekly_schedule,
        upcoming_assignments=upcoming_assignments
    )


@auth_bp.route("/profile", methods=["GET", "POST"])
def profile():
    """View and update the authenticated student's personal profile."""

    if session.get("user_id") is None:
        return redirect(url_for("auth.login"))

    db = get_db()
    authenticated_user = _get_active_session_user(db)

    if authenticated_user is None:
        return redirect(url_for("auth.login"))

    if authenticated_user["role"] != "STUDENT":
        abort(403)

    student_id = authenticated_user["user_id"]

    profile_record = db.execute(
        """
        SELECT
            u.user_id,
            u.full_name,
            u.email,
            sp.student_number,
            sp.program,
            sp.academic_level
        FROM USER u
        JOIN STUDENT_PROFILE sp
            ON sp.user_id = u.user_id
        WHERE u.user_id = ?
        """,
        (student_id,)
    ).fetchone()

    if profile_record is None:
        session.clear()
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        program = request.form.get("program", "").strip()
        academic_level_text = request.form.get("academic_level", "").strip()

        error = None
        academic_level_value = None

        if not full_name:
            error = "Full name is required."
        elif len(full_name) > 120:
            error = "Full name must be 120 characters or fewer."
        elif (
            not email
            or len(email) > 254
            or any(character.isspace() for character in email)
            or email.count("@") != 1
            or "." not in email.rsplit("@", 1)[-1]
        ):
            error = "Please enter a valid email address."
        elif not program:
            error = "Academic program is required."
        elif len(program) > 120:
            error = "Academic program must be 120 characters or fewer."
        elif not academic_level_text.isdecimal():
            error = "Academic level must be a positive whole number."
        else:
            try:
                academic_level_value = int(academic_level_text)
            except ValueError:
                error = "Academic level must be a positive whole number."
            else:
                if academic_level_value < 1:
                    error = "Academic level must be a positive whole number."

        form_values = {
            "full_name": full_name,
            "email": email,
            "program": program,
            "academic_level": academic_level_text,
        }

        if error is None:
            duplicate_email = db.execute(
                """
                SELECT user_id
                FROM USER
                WHERE LOWER(email) = LOWER(?)
                  AND user_id != ?
                LIMIT 1
                """,
                (email, student_id)
            ).fetchone()

            if duplicate_email is not None:
                error = "That email address is already used by another account."

        if error is not None:
            return render_template(
                "profile.html",
                student_profile=profile_record,
                form_values=form_values,
                error=error,
                updated=False,
            ), 400

        try:
            db.execute(
                """
                UPDATE USER
                SET full_name = ?, email = ?
                WHERE user_id = ?
                """,
                (full_name, email, student_id)
            )

            db.execute(
                """
                UPDATE STUDENT_PROFILE
                SET program = ?, academic_level = ?
                WHERE user_id = ?
                """,
                (program, academic_level_value, student_id)
            )

            db.commit()

        except sqlite3.IntegrityError:
            db.rollback()
            return render_template(
                "profile.html",
                student_profile=profile_record,
                form_values=form_values,
                error="The profile could not be saved. Check that the email address is not already in use.",
                updated=False,
            ), 409
        except sqlite3.Error:
            db.rollback()
            current_app.logger.exception("Failed to update student profile for user_id=%s", student_id)
            return render_template(
                "profile.html",
                student_profile=profile_record,
                form_values=form_values,
                error="A database error prevented your profile from being saved. Your previous information was kept.",
                updated=False,
            ), 500

        # Keep the active session display synchronized with the updated database value.
        session["full_name"] = full_name

        return redirect(url_for("auth.profile", updated=1))

    form_values = {
        "full_name": profile_record["full_name"],
        "email": profile_record["email"],
        "program": profile_record["program"],
        "academic_level": str(profile_record["academic_level"]),
    }

    return render_template(
        "profile.html",
        student_profile=profile_record,
        form_values=form_values,
        error=None,
        updated=request.args.get("updated") == "1",
    )


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
