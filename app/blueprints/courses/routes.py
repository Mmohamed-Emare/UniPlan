
from datetime import datetime

from flask import (
    Blueprint,
    abort,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from app.database.connection import get_db


courses_bp = Blueprint("courses", __name__)


@courses_bp.before_request
def require_student_account():
    """Restrict the entire course-planning area to authenticated students."""
    if session.get("user_id") is None:
        return redirect(url_for("auth.login"))

    # app.refresh_authenticated_account reloads this role from USER
    # before blueprint handlers run, so this is not an old session value.
    role = str(session.get("role", "")).strip().upper()

    if role != "STUDENT":
        abort(403)

    return None


def _now():
    """Return a consistent timestamp for database records."""
    return datetime.now().isoformat(timespec="seconds")


def _get_student_plan(db, student_id, semester_id):
    """Return the student's course plan for the selected semester, if any."""
    return db.execute(
        """
        SELECT plan_id
        FROM STUDENT_COURSE_PLAN
        WHERE student_id = ?
          AND semester_id = ?
        ORDER BY created_at DESC, plan_id DESC
        LIMIT 1
        """,
        (student_id, semester_id),
    ).fetchone()


def _course_details_redirect(course_id, notice):
    return redirect(
        url_for(
            "courses.course_details",
            course_id=course_id,
            notice=notice,
        )
    )


def _require_student():
    """Ensure the logged-in account has a student profile."""
    user_id = session.get("user_id")

    if user_id is None:
        return None

    db = get_db()
    student = db.execute(
        """
        SELECT sp.user_id
        FROM STUDENT_PROFILE sp
        JOIN USER u
            ON u.user_id = sp.user_id
        WHERE sp.user_id = ?
          AND UPPER(TRIM(u.role)) = 'STUDENT'
          AND u.is_active = 1
        LIMIT 1
        """,
        (user_id,),
    ).fetchone()

    return student


@courses_bp.route("/courses")
def catalog():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    db = get_db()

    search_query = request.args.get("q", "").strip()
    selected_department = request.args.get("department", "").strip()

    current_semester = db.execute(
        """
        SELECT semester_id, code, name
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

    departments = db.execute(
        """
        SELECT DISTINCT department
        FROM COURSE
        WHERE is_active = 1
        ORDER BY department
        """
    ).fetchall()

    conditions = ["c.is_active = 1"]
    parameters = []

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
            search_value,
        ])

    if selected_department:
        conditions.append("c.department = ?")
        parameters.append(selected_department)

    where_clause = " AND ".join(conditions)

    if semester_id is not None:
        course_rows = db.execute(
            f"""
            SELECT
                c.course_id,
                c.course_code,
                c.title,
                c.credits,
                c.department,

                COUNT(DISTINCT s.section_id) AS section_count,

                COALESCE(
                    SUM(
                        CASE
                            WHEN s.section_id IS NOT NULL
                             AND s.enrolled_count < s.capacity
                            THEN 1
                            ELSE 0
                        END
                    ),
                    0
                ) AS available_section_count

            FROM COURSE c

            LEFT JOIN SECTION s
                ON s.course_id = c.course_id
               AND s.semester_id = ?
               AND s.is_active = 1

            WHERE {where_clause}

            GROUP BY
                c.course_id,
                c.course_code,
                c.title,
                c.credits,
                c.department

            ORDER BY c.course_code
            """,
            [semester_id] + parameters,
        ).fetchall()

    else:
        course_rows = db.execute(
            f"""
            SELECT
                c.course_id,
                c.course_code,
                c.title,
                c.credits,
                c.department,
                0 AS section_count,
                0 AS available_section_count

            FROM COURSE c

            WHERE {where_clause}

            ORDER BY c.course_code
            """,
            parameters,
        ).fetchall()

    courses = [dict(row) for row in course_rows]
    course_ids = [course["course_id"] for course in courses]

    for course in courses:
        course["sections"] = []
        course["prerequisites"] = []

    if course_ids:
        placeholders = ",".join("?" for _ in course_ids)

        if semester_id is not None:
            section_rows = db.execute(
                f"""
                SELECT
                    s.section_id,
                    s.course_id,
                    s.section_code,
                    s.capacity,
                    s.enrolled_count,
                    (s.capacity - s.enrolled_count) AS available_seats,

                    GROUP_CONCAT(
                        sm.day_of_week || ' ' ||
                        sm.start_time || '–' ||
                        sm.end_time,
                        ' | '
                    ) AS meeting_times,

                    GROUP_CONCAT(
                        DISTINCT sm.location
                    ) AS locations

                FROM SECTION s

                LEFT JOIN SECTION_MEETING sm
                    ON sm.section_id = s.section_id

                WHERE s.course_id IN ({placeholders})
                  AND s.semester_id = ?
                  AND s.is_active = 1

                GROUP BY
                    s.section_id,
                    s.course_id,
                    s.section_code,
                    s.capacity,
                    s.enrolled_count

                ORDER BY s.course_id, s.section_code
                """,
                course_ids + [semester_id],
            ).fetchall()

            courses_by_id = {
                course["course_id"]: course
                for course in courses
            }

            for row in section_rows:
                courses_by_id[row["course_id"]]["sections"].append(
                    dict(row)
                )

        prerequisite_rows = db.execute(
            f"""
            SELECT
                cp.course_id,
                prerequisite.course_code,
                prerequisite.title

            FROM COURSE_PREREQUISITE cp

            JOIN COURSE prerequisite
                ON prerequisite.course_id = cp.prerequisite_course_id

            WHERE cp.course_id IN ({placeholders})

            ORDER BY prerequisite.course_code
            """,
            course_ids,
        ).fetchall()

        courses_by_id = {
            course["course_id"]: course
            for course in courses
        }

        for row in prerequisite_rows:
            courses_by_id[row["course_id"]]["prerequisites"].append(
                dict(row)
            )

    total_courses = len(courses)

    total_sections = sum(
        course["section_count"]
        for course in courses
    )

    available_sections = sum(
        course["available_section_count"]
        for course in courses
    )

    return render_template(
        "courses/catalog.html",
        courses=courses,
        departments=departments,
        current_semester=current_semester,
        search_query=search_query,
        selected_department=selected_department,
        total_courses=total_courses,
        total_sections=total_sections,
        available_sections=available_sections,
    )


@courses_bp.route("/courses/<int:course_id>")
def course_details(course_id):
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    db = get_db()

    course_row = db.execute(
        """
        SELECT
            course_id,
            course_code,
            title,
            credits,
            department
        FROM COURSE
        WHERE course_id = ?
          AND is_active = 1
        LIMIT 1
        """,
        (course_id,),
    ).fetchone()

    if course_row is None:
        abort(404)

    course = dict(course_row)

    current_semester = db.execute(
        """
        SELECT semester_id, code, name
        FROM SEMESTER
        WHERE is_current = 1
        LIMIT 1
        """
    ).fetchone()

    prerequisite_rows = db.execute(
        """
        SELECT
            prerequisite.course_id,
            prerequisite.course_code,
            prerequisite.title,
            prerequisite.credits,
            prerequisite.department

        FROM COURSE_PREREQUISITE cp

        JOIN COURSE prerequisite
            ON prerequisite.course_id = cp.prerequisite_course_id

        WHERE cp.course_id = ?
          AND prerequisite.is_active = 1

        ORDER BY prerequisite.course_code
        """,
        (course_id,),
    ).fetchall()

    prerequisites = [
        dict(row)
        for row in prerequisite_rows
    ]

    sections = []
    planned_section_ids = set()

    if current_semester is not None:
        semester_id = current_semester["semester_id"]

        section_rows = db.execute(
            """
            SELECT
                section_id,
                section_code,
                capacity,
                enrolled_count,
                (capacity - enrolled_count) AS available_seats

            FROM SECTION

            WHERE course_id = ?
              AND semester_id = ?
              AND is_active = 1

            ORDER BY section_code
            """,
            (course_id, semester_id),
        ).fetchall()

        sections = [
            dict(row)
            for row in section_rows
        ]

        if sections:
            section_ids = [
                section["section_id"]
                for section in sections
            ]

            placeholders = ",".join(
                "?" for _ in section_ids
            )

            meeting_rows = db.execute(
                f"""
                SELECT
                    section_id,
                    day_of_week,
                    start_time,
                    end_time,
                    location

                FROM SECTION_MEETING

                WHERE section_id IN ({placeholders})

                ORDER BY
                    section_id,
                    day_of_week,
                    start_time
                """,
                section_ids,
            ).fetchall()

            meetings_by_section = {
                section_id: []
                for section_id in section_ids
            }

            for row in meeting_rows:
                meetings_by_section[row["section_id"]].append(
                    dict(row)
                )

            for section in sections:
                section["meetings"] = meetings_by_section[
                    section["section_id"]
                ]

        student = _require_student()

        if student is not None:
            plan = _get_student_plan(
                db,
                student["user_id"],
                semester_id,
            )

            if plan is not None:
                planned_rows = db.execute(
                    """
                    SELECT section_id
                    FROM STUDENT_PLAN_SECTION
                    WHERE plan_id = ?
                    """,
                    (plan["plan_id"],),
                ).fetchall()

                planned_section_ids = {
                    row["section_id"]
                    for row in planned_rows
                }

    notice_messages = {
        "added": (
            "Section added to My Plan. This is a planning selection, "
            "not an official university registration."
        ),
        "removed": "Section removed from My Plan.",
        "already_planned": (
            "You already have a section for this course in My Plan."
        ),
        "prerequisite": (
            "You cannot add this section because you have not passed "
            "all required prerequisite courses."
        ),
        "full": (
            "This section is full according to the simulated demo "
            "capacity figures."
        ),
        "conflict": (
            "This section conflicts with another section already "
            "in your plan."
        ),
        "no_semester": "There is no current semester configured.",
        "invalid_section": (
            "This section is not available for this course "
            "in the current semester."
        ),
        "student_only": (
            "My Plan is available to student accounts only."
        ),
        "not_planned": "This section is not currently in your plan.",
    }

    notice = notice_messages.get(
        request.args.get("notice", ""),
    )

    return render_template(
        "courses/detail.html",
        course=course,
        current_semester=current_semester,
        prerequisites=prerequisites,
        sections=sections,
        planned_section_ids=planned_section_ids,
        notice=notice,
    )


@courses_bp.route(
    "/courses/<int:course_id>/sections/<int:section_id>/add",
    methods=["POST"],
)
def add_section_to_plan(course_id, section_id):
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    db = get_db()
    student = _require_student()

    if student is None:
        return _course_details_redirect(course_id, "student_only")

    student_id = student["user_id"]

    current_semester = db.execute(
        """
        SELECT semester_id
        FROM SEMESTER
        WHERE is_current = 1
        LIMIT 1
        """
    ).fetchone()

    if current_semester is None:
        return _course_details_redirect(course_id, "no_semester")

    semester_id = current_semester["semester_id"]

    section = db.execute(
        """
        SELECT
            section_id,
            course_id,
            semester_id,
            capacity,
            enrolled_count

        FROM SECTION

        WHERE section_id = ?
          AND course_id = ?
          AND semester_id = ?
          AND is_active = 1

        LIMIT 1
        """,
        (section_id, course_id, semester_id),
    ).fetchone()

    if section is None:
        return _course_details_redirect(course_id, "invalid_section")

    plan = _get_student_plan(
        db,
        student_id,
        semester_id,
    )

    plan_id = plan["plan_id"] if plan is not None else None

    # A student can select only one section of a particular course.
    if plan_id is not None:
        duplicate_course = db.execute(
            """
            SELECT 1

            FROM STUDENT_PLAN_SECTION sps

            JOIN SECTION existing_section
                ON existing_section.section_id = sps.section_id

            WHERE sps.plan_id = ?
              AND existing_section.course_id = ?

            LIMIT 1
            """,
            (plan_id, course_id),
        ).fetchone()

        if duplicate_course is not None:
            return _course_details_redirect(
                course_id,
                "already_planned",
            )

    # Every listed prerequisite must have at least one PASSED attempt.
    missing_prerequisite = db.execute(
        """
        SELECT 1

        FROM COURSE_PREREQUISITE cp

        WHERE cp.course_id = ?

          AND NOT EXISTS (
              SELECT 1

              FROM STUDENT_COMPLETED_COURSE completed

              WHERE completed.student_id = ?
                AND completed.course_id = cp.prerequisite_course_id
                AND completed.completion_status = 'PASSED'
          )

        LIMIT 1
        """,
        (course_id, student_id),
    ).fetchone()

    if missing_prerequisite is not None:
        return _course_details_redirect(
            course_id,
            "prerequisite",
        )

    # Capacity figures are simulated demo data.
    if section["enrolled_count"] >= section["capacity"]:
        return _course_details_redirect(course_id, "full")

    # Check timetable conflicts against sections already in this plan.
    if plan_id is not None:
        conflicting_section = db.execute(
            """
            SELECT
                existing_course.course_code,
                existing_section.section_code

            FROM STUDENT_PLAN_SECTION sps

            JOIN SECTION existing_section
                ON existing_section.section_id = sps.section_id

            JOIN SECTION_MEETING existing_meeting
                ON existing_meeting.section_id = existing_section.section_id

            JOIN COURSE existing_course
                ON existing_course.course_id = existing_section.course_id

            JOIN SECTION_MEETING candidate_meeting
                ON candidate_meeting.section_id = ?

            WHERE sps.plan_id = ?
              AND existing_meeting.day_of_week =
                  candidate_meeting.day_of_week
              AND existing_meeting.start_time <
                  candidate_meeting.end_time
              AND existing_meeting.end_time >
                  candidate_meeting.start_time

            LIMIT 1
            """,
            (section_id, plan_id),
        ).fetchone()

        if conflicting_section is not None:
            return _course_details_redirect(course_id, "conflict")

    # Create the student's semester plan only after validation succeeds.
    now = _now()

    if plan_id is None:
        cursor = db.execute(
            """
            INSERT INTO STUDENT_COURSE_PLAN (
                student_id,
                semester_id,
                title,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                student_id,
                semester_id,
                "My Course Plan",
                now,
                now,
            ),
        )

        plan_id = cursor.lastrowid

    db.execute(
        """
        INSERT INTO STUDENT_PLAN_SECTION (
            plan_id,
            section_id
        )
        VALUES (?, ?)
        """,
        (plan_id, section_id),
    )

    db.execute(
        """
        UPDATE STUDENT_COURSE_PLAN
        SET updated_at = ?
        WHERE plan_id = ?
        """,
        (now, plan_id),
    )

    db.commit()

    return _course_details_redirect(course_id, "added")


@courses_bp.route(
    "/courses/<int:course_id>/sections/<int:section_id>/remove",
    methods=["POST"],
)
def remove_section_from_plan(course_id, section_id):
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    db = get_db()
    student = _require_student()

    if student is None:
        return _course_details_redirect(course_id, "student_only")

    current_semester = db.execute(
        """
        SELECT semester_id
        FROM SEMESTER
        WHERE is_current = 1
        LIMIT 1
        """
    ).fetchone()

    if current_semester is None:
        return _course_details_redirect(course_id, "no_semester")

    plan = _get_student_plan(
        db,
        student["user_id"],
        current_semester["semester_id"],
    )

    if plan is None:
        return _course_details_redirect(course_id, "not_planned")

    # Delete only a selection owned by this student's plan.
    cursor = db.execute(
        """
        DELETE FROM STUDENT_PLAN_SECTION

        WHERE plan_id = ?
          AND section_id = ?
          AND section_id IN (
              SELECT section_id
              FROM SECTION
              WHERE course_id = ?
          )
        """,
        (
            plan["plan_id"],
            section_id,
            course_id,
        ),
    )

    if cursor.rowcount == 0:
        return _course_details_redirect(course_id, "not_planned")

    db.execute(
        """
        UPDATE STUDENT_COURSE_PLAN
        SET updated_at = ?
        WHERE plan_id = ?
        """,
        (_now(), plan["plan_id"]),
    )

    db.commit()

    return _course_details_redirect(course_id, "removed")
