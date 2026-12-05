from datetime import datetime, timezone
import math
import sqlite3

from flask import (
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for
)

from app.database.connection import get_db

from app.blueprints.gpa import gpa_bp


# ============================================================
# STUDENT AUTHORIZATION
# ============================================================

@gpa_bp.before_request
def require_gpa_student():

    user_id = session.get("user_id")

    if user_id is None:
        return redirect(url_for("auth.login"))

    db = get_db()

    user = db.execute(
        """
        SELECT user_id, role, is_active
        FROM USER
        WHERE user_id = ?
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


# ============================================================
# HELPERS
# ============================================================

def _gpa_int(value):

    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _calculate_gpa(entries):

    weighted_points = 0.0
    total_credits = 0.0

    for entry in entries:

        credits = float(entry["credits"] or 0)
        grade_points = float(entry["grade_points"])

        if credits > 0:
            weighted_points += credits * grade_points
            total_credits += credits

    gpa = (
        weighted_points / total_credits
        if total_credits > 0
        else None
    )

    return {
        "gpa": gpa,
        "credits": total_credits,
        "weighted_points": weighted_points
    }


def _get_latest_student_entries(db, student_id):

    rows = db.execute(
        """
        SELECT
            ge.gpa_entry_id,
            ge.student_id,
            ge.course_id,
            ge.semester_id,
            ge.input_type,
            ge.numeric_score,
            ge.grade_scale_id,
            ge.created_at,

            gs.letter_grade,
            gs.grade_points,

            c.course_code,
            c.title AS course_title,
            c.credits,

            sem.code AS semester_code,
            sem.name AS semester_name

        FROM GPA_ENTRY ge

        JOIN GPA_SCALE gs
            ON gs.grade_scale_id = ge.grade_scale_id

        JOIN COURSE c
            ON c.course_id = ge.course_id

        JOIN SEMESTER sem
            ON sem.semester_id = ge.semester_id

        WHERE ge.student_id = ?

        ORDER BY
            ge.created_at DESC,
            ge.gpa_entry_id DESC
        """,
        (student_id,)
    ).fetchall()

    latest = {}

    # Use the newest entry for each course and semester.
    for row in rows:

        key = (
            row["course_id"],
            row["semester_id"]
        )

        if key not in latest:
            latest[key] = dict(row)

    return list(latest.values())


# ============================================================
# GPA CALCULATOR PAGE
# ============================================================

@gpa_bp.route("/", methods=["GET"])
def calculator():

    db = get_db()
    student_id = session["user_id"]

    semesters = db.execute(
        """
        SELECT
            semester_id,
            code,
            name,
            start_date,
            end_date,
            is_current

        FROM SEMESTER

        ORDER BY
            start_date DESC,
            semester_id DESC
        """
    ).fetchall()

    courses = db.execute(
        """
        SELECT
            course_id,
            course_code,
            title,
            credits

        FROM COURSE

        WHERE is_active = 1

        ORDER BY course_code
        """
    ).fetchall()

    grade_scales = db.execute(
        """
        SELECT
            grade_scale_id,
            letter_grade,
            min_score,
            max_score,
            grade_points

        FROM GPA_SCALE

        ORDER BY
            min_score DESC,
            grade_scale_id
        """
    ).fetchall()

    requested_semester_id = _gpa_int(
        request.args.get("semester_id")
    )

    available_semester_ids = {
        row["semester_id"]
        for row in semesters
    }

    if requested_semester_id in available_semester_ids:

        selected_semester_id = requested_semester_id

    else:

        current_semester = next(
            (
                row for row in semesters
                if row["is_current"]
            ),
            None
        )

        if current_semester is None and semesters:
            current_semester = semesters[0]

        selected_semester_id = (
            current_semester["semester_id"]
            if current_semester
            else None
        )

    selected_semester = next(
        (
            row for row in semesters
            if row["semester_id"] == selected_semester_id
        ),
        None
    )

    all_entries = _get_latest_student_entries(
        db,
        student_id
    )

    semester_entries = [
        entry
        for entry in all_entries
        if entry["semester_id"] == selected_semester_id
    ]

    semester_entries.sort(
        key=lambda item: item["course_code"]
    )

    semester_summary = _calculate_gpa(
        semester_entries
    )

    cumulative_summary = _calculate_gpa(
        all_entries
    )

    return render_template(
        "gpa/calculator.html",

        semesters=semesters,
        courses=courses,
        grade_scales=grade_scales,

        selected_semester=selected_semester,
        selected_semester_id=selected_semester_id,

        entries=semester_entries,

        semester_gpa=semester_summary["gpa"],
        semester_credits=semester_summary["credits"],

        cumulative_gpa=cumulative_summary["gpa"],
        cumulative_credits=cumulative_summary["credits"],

        grade_scale_available=bool(grade_scales)
    )


# ============================================================
# SAVE OR UPDATE GPA ENTRY
# ============================================================

@gpa_bp.route("/save", methods=["POST"])
def save_entry():

    db = get_db()
    student_id = session["user_id"]

    course_id = _gpa_int(
        request.form.get("course_id")
    )

    semester_id = _gpa_int(
        request.form.get("semester_id")
    )

    input_type = request.form.get(
        "input_type",
        ""
    ).strip().upper()

    if course_id is None or semester_id is None:

        flash(
            "Select a valid course and semester.",
            "error"
        )

        return redirect(url_for("gpa.calculator"))

    if input_type not in {"NUMERIC", "LETTER"}:

        flash(
            "Select a valid grade input type.",
            "error"
        )

        return redirect(
            url_for(
                "gpa.calculator",
                semester_id=semester_id
            )
        )

    numeric_score = None
    grade_scale_id = None

    try:

        db.execute("BEGIN IMMEDIATE")

        # Verify the course.
        course = db.execute(
            """
            SELECT
                course_id,
                course_code,
                title,
                credits

            FROM COURSE

            WHERE course_id = ?
              AND is_active = 1
            """,
            (course_id,)
        ).fetchone()

        if course is None:

            db.rollback()

            flash(
                "The selected course does not exist or is inactive.",
                "error"
            )

            return redirect(
                url_for(
                    "gpa.calculator",
                    semester_id=semester_id
                )
            )

        # Verify the semester.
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

            flash(
                "The selected semester does not exist.",
                "error"
            )

            return redirect(url_for("gpa.calculator"))

        # ----------------------------------------------------
        # Numeric grade
        # ----------------------------------------------------

        if input_type == "NUMERIC":

            raw_score = request.form.get(
                "numeric_score",
                ""
            ).strip()

            try:
                numeric_score = float(raw_score)
            except (TypeError, ValueError):
                db.rollback()

                flash(
                    "Enter a valid numeric score.",
                    "error"
                )

                return redirect(
                    url_for(
                        "gpa.calculator",
                        semester_id=semester_id
                    )
                )

            if (
                not math.isfinite(numeric_score)
                or numeric_score < 0
                or numeric_score > 100
                or abs(numeric_score - round(numeric_score, 2)) > 1e-8
            ):

                db.rollback()

                flash(
                    "Numeric score must be between 0 and 100, "
                    "with no more than two decimal places.",
                    "error"
                )

                return redirect(
                    url_for(
                        "gpa.calculator",
                        semester_id=semester_id
                    )
                )

            numeric_score = round(numeric_score, 2)

            matching_scale = db.execute(
                """
                SELECT grade_scale_id

                FROM GPA_SCALE

                WHERE min_score <= ?
                  AND max_score >= ?

                ORDER BY min_score DESC

                LIMIT 1
                """,
                (
                    numeric_score,
                    numeric_score
                )
            ).fetchone()

            if matching_scale is None:

                db.rollback()

                flash(
                    "No configured GPA scale range matches this score. "
                    "Contact the administrator.",
                    "error"
                )

                return redirect(
                    url_for(
                        "gpa.calculator",
                        semester_id=semester_id
                    )
                )

            grade_scale_id = matching_scale["grade_scale_id"]

        # ----------------------------------------------------
        # Letter grade
        # ----------------------------------------------------

        else:

            grade_scale_id = _gpa_int(
                request.form.get("grade_scale_id")
            )

            if grade_scale_id is None:

                db.rollback()

                flash(
                    "Select a valid letter grade.",
                    "error"
                )

                return redirect(
                    url_for(
                        "gpa.calculator",
                        semester_id=semester_id
                    )
                )

            grade = db.execute(
                """
                SELECT grade_scale_id

                FROM GPA_SCALE

                WHERE grade_scale_id = ?
                """,
                (grade_scale_id,)
            ).fetchone()

            if grade is None:

                db.rollback()

                flash(
                    "The selected grade is not configured.",
                    "error"
                )

                return redirect(
                    url_for(
                        "gpa.calculator",
                        semester_id=semester_id
                    )
                )

        # ----------------------------------------------------
        # Update the latest existing entry or create a new one.
        # ----------------------------------------------------

        existing = db.execute(
            """
            SELECT gpa_entry_id

            FROM GPA_ENTRY

            WHERE student_id = ?
              AND course_id = ?
              AND semester_id = ?

            ORDER BY
                created_at DESC,
                gpa_entry_id DESC

            LIMIT 1
            """,
            (
                student_id,
                course_id,
                semester_id
            )
        ).fetchone()

        created_at = datetime.now(
            timezone.utc
        ).isoformat(timespec="seconds")

        if existing is not None:

            db.execute(
                """
                UPDATE GPA_ENTRY

                SET
                    input_type = ?,
                    numeric_score = ?,
                    grade_scale_id = ?,
                    created_at = ?

                WHERE gpa_entry_id = ?
                  AND student_id = ?
                """,
                (
                    input_type,
                    numeric_score,
                    grade_scale_id,
                    created_at,
                    existing["gpa_entry_id"],
                    student_id
                )
            )

            operation = "updated"

        else:

            db.execute(
                """
                INSERT INTO GPA_ENTRY (
                    student_id,
                    course_id,
                    semester_id,
                    input_type,
                    numeric_score,
                    grade_scale_id,
                    created_at
                )

                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    student_id,
                    course_id,
                    semester_id,
                    input_type,
                    numeric_score,
                    grade_scale_id,
                    created_at
                )
            )

            operation = "saved"

        db.commit()

        flash(
            f"GPA entry {operation} successfully for {course['course_code']}.",
            "success"
        )

    except sqlite3.IntegrityError:

        db.rollback()

        flash(
            "The GPA entry could not be saved because of a database constraint.",
            "error"
        )

    except Exception:

        db.rollback()
        raise

    return redirect(
        url_for(
            "gpa.calculator",
            semester_id=semester_id
        )
    )


# ============================================================
# REMOVE GPA ENTRY
# ============================================================

@gpa_bp.route("/remove", methods=["POST"])
def remove_entry():

    db = get_db()
    student_id = session["user_id"]

    course_id = _gpa_int(
        request.form.get("course_id")
    )

    semester_id = _gpa_int(
        request.form.get("semester_id")
    )

    if course_id is None or semester_id is None:

        flash(
            "Invalid GPA entry selection.",
            "error"
        )

        return redirect(url_for("gpa.calculator"))

    try:

        db.execute("BEGIN IMMEDIATE")

        cursor = db.execute(
            """
            DELETE FROM GPA_ENTRY

            WHERE student_id = ?
              AND course_id = ?
              AND semester_id = ?
            """,
            (
                student_id,
                course_id,
                semester_id
            )
        )

        if cursor.rowcount == 0:

            db.rollback()

            flash(
                "The GPA entry was not found.",
                "error"
            )

            return redirect(
                url_for(
                    "gpa.calculator",
                    semester_id=semester_id
                )
            )

        db.commit()

        flash(
            "GPA entry removed successfully.",
            "success"
        )

    except Exception:

        db.rollback()
        raise

    return redirect(
        url_for(
            "gpa.calculator",
            semester_id=semester_id
        )
    )
