from datetime import datetime, timedelta, timezone
import sqlite3

from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from app.database.connection import get_db


timetable_bp = Blueprint("timetable", __name__)

MAX_AUTO_OPTIONS = 5
MAX_SEARCH_NODES = 200_000
UNSELECTED_OPTION_TTL_HOURS = 48


# ---------------------------------------------------------------------------
# Basic student-plan and schedule helpers
# ---------------------------------------------------------------------------

def _get_student_plan(db, student_id, semester_id):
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


def _delete_expired_unselected_options(db, plan_id):
    """Delete unselected timetable options older than the configured TTL."""
    cutoff = (
        datetime.now(timezone.utc)
        - timedelta(hours=UNSELECTED_OPTION_TTL_HOURS)
    ).isoformat(timespec="seconds")

    cursor = db.execute(
        """
        DELETE FROM TIMETABLE
        WHERE plan_id = ?
          AND is_selected = 0
          AND datetime(generated_at) <= datetime(?)
        """,
        (plan_id, cutoff),
    )
    return cursor.rowcount


def _is_option_expired(generated_at):
    """Return whether an unselected option is older than the configured TTL."""
    if not generated_at:
        return False

    try:
        created = datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
        if created.tzinfo is None:
            # Legacy naive timestamps are treated as UTC for a stable policy.
            created = created.replace(tzinfo=timezone.utc)
        age = datetime.now(timezone.utc) - created.astimezone(timezone.utc)
        return age >= timedelta(hours=UNSELECTED_OPTION_TTL_HOURS)
    except (TypeError, ValueError):
        # Do not delete an option automatically when its timestamp is malformed.
        return False


def _get_plan_courses(db, plan_id):
    rows = db.execute(
        """
        SELECT
            c.course_id,
            c.course_code,
            c.title,
            c.credits,
            MIN(ps.section_id) AS current_section_id
        FROM STUDENT_PLAN_SECTION ps
        JOIN SECTION selected_section
            ON selected_section.section_id = ps.section_id
        JOIN COURSE c
            ON c.course_id = selected_section.course_id
        WHERE ps.plan_id = ?
        GROUP BY c.course_id, c.course_code, c.title, c.credits
        ORDER BY c.course_code
        """,
        (plan_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _get_required_components(db, course_ids):
    if not course_ids:
        return []

    placeholders = ",".join("?" for _ in course_ids)
    rows = db.execute(
        f"""
        SELECT
            cc.component_id,
            cc.course_id,
            cc.component_code,
            cc.component_type,
            cc.component_name,
            cc.is_required,
            cc.display_order,
            c.course_code,
            c.title AS course_title
        FROM COURSE_COMPONENT cc
        JOIN COURSE c
            ON c.course_id = cc.course_id
        WHERE cc.course_id IN ({placeholders})
          AND cc.is_required = 1
        ORDER BY c.course_code, cc.display_order, cc.component_id
        """,
        course_ids,
    ).fetchall()
    return [dict(row) for row in rows]


def _get_missing_prerequisites(db, student_id, course_ids):
    if not course_ids:
        return []

    placeholders = ",".join("?" for _ in course_ids)
    rows = db.execute(
        f"""
        SELECT DISTINCT
            c.course_code,
            prerequisite.course_code AS prerequisite_code
        FROM COURSE_PREREQUISITE cp
        JOIN COURSE c
            ON c.course_id = cp.course_id
        JOIN COURSE prerequisite
            ON prerequisite.course_id = cp.prerequisite_course_id
        WHERE cp.course_id IN ({placeholders})
          AND NOT EXISTS (
              SELECT 1
              FROM STUDENT_COMPLETED_COURSE completed
              WHERE completed.student_id = ?
                AND completed.course_id = cp.prerequisite_course_id
                AND completed.completion_status = 'PASSED'
          )
        ORDER BY c.course_code, prerequisite.course_code
        """,
        list(course_ids) + [student_id],
    ).fetchall()
    return [dict(row) for row in rows]


def _get_meetings(db, section_ids):
    if not section_ids:
        return []

    placeholders = ",".join("?" for _ in section_ids)
    return db.execute(
        f"""
        SELECT
            sm.meeting_id,
            sm.section_id,
            sm.day_of_week,
            sm.start_time,
            sm.end_time,
            sm.location,
            c.course_code,
            c.title AS course_title,
            s.section_code
        FROM SECTION_MEETING sm
        JOIN SECTION s
            ON s.section_id = sm.section_id
        JOIN COURSE c
            ON c.course_id = s.course_id
        WHERE sm.section_id IN ({placeholders})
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
            sm.section_id
        """,
        section_ids,
    ).fetchall()


def _group_meetings_by_section(meetings):
    grouped = {}
    for meeting in meetings:
        grouped.setdefault(meeting["section_id"], []).append(dict(meeting))
    return grouped


def _has_conflict(meetings):
    """Return True when two different sections overlap on the same day."""
    for index, first in enumerate(meetings):
        for second in meetings[index + 1:]:
            same_day = (
                str(first["day_of_week"]).upper()
                == str(second["day_of_week"]).upper()
            )
            overlaps = (
                first["start_time"] < second["end_time"]
                and first["end_time"] > second["start_time"]
            )

            if (
                same_day
                and overlaps
                and first["section_id"] != second["section_id"]
            ):
                return True

    return False


def _schedule_metrics(meetings):
    day_order = {
        "SUNDAY": 1,
        "MONDAY": 2,
        "TUESDAY": 3,
        "WEDNESDAY": 4,
        "THURSDAY": 5,
        "FRIDAY": 6,
        "SATURDAY": 7,
    }

    by_day = {}
    for meeting in meetings:
        by_day.setdefault(meeting["day_of_week"].upper(), []).append(meeting)

    def to_minutes(value):
        hours, minutes = value.split(":", 1)
        return int(hours) * 60 + int(minutes)

    earliest = None
    latest = None
    total_gaps = 0

    for day_meetings in by_day.values():
        ordered = sorted(day_meetings, key=lambda item: item["start_time"])
        if not ordered:
            continue

        day_start = ordered[0]["start_time"]
        day_end = max(item["end_time"] for item in ordered)

        earliest = day_start if earliest is None else min(earliest, day_start)
        latest = day_end if latest is None else max(latest, day_end)

        for previous, current in zip(ordered, ordered[1:]):
            gap = to_minutes(current["start_time"]) - to_minutes(previous["end_time"])
            if gap > 0:
                total_gaps += gap

    ordered_days = sorted(by_day, key=lambda day: day_order.get(day, 99))

    return {
        "class_days": len(ordered_days),
        "days": ordered_days,
        "earliest_start": earliest,
        "latest_end": latest,
        "total_gap_minutes": total_gaps,
    }


# ---------------------------------------------------------------------------
# Component-aware section loading and timetable generation
# ---------------------------------------------------------------------------

def _load_component_sections(db, semester_id, component_rows):
    """Load active, component-mapped sections and their meeting records."""
    component_ids = [row["component_id"] for row in component_rows]
    if not component_ids:
        return {}

    placeholders = ",".join("?" for _ in component_ids)
    rows = db.execute(
        f"""
        SELECT
            s.section_id,
            s.course_id,
            s.component_id,
            s.section_code,
            s.capacity,
            s.enrolled_count,
            (s.capacity - s.enrolled_count) AS available_seats,
            c.course_code,
            cc.component_code,
            cc.component_type,
            cc.component_name
        FROM SECTION s
        JOIN COURSE c
            ON c.course_id = s.course_id
        JOIN COURSE_COMPONENT cc
            ON cc.component_id = s.component_id
           AND cc.course_id = s.course_id
        WHERE s.semester_id = ?
          AND s.is_active = 1
          AND c.is_active = 1
          AND cc.is_required = 1
          AND cc.component_id IN ({placeholders})
        ORDER BY
            cc.component_id,
            s.enrolled_count ASC,
            s.section_code
        """,
        [semester_id] + component_ids,
    ).fetchall()

    section_rows = [dict(row) for row in rows]
    section_ids = [row["section_id"] for row in section_rows]
    meeting_rows = _get_meetings(db, section_ids)
    meetings_by_section = _group_meetings_by_section(meeting_rows)

    sections_by_component = {}
    for section in section_rows:
        section["meetings"] = meetings_by_section.get(section["section_id"], [])
        section["has_meetings"] = bool(section["meetings"])
        section["is_selectable"] = (
            section["enrolled_count"] < section["capacity"]
            and section["has_meetings"]
        )
        sections_by_component.setdefault(section["component_id"], []).append(section)

    return sections_by_component


def _build_auto_candidates(component_rows, sections_by_component):
    """Return search groups or precise component-level blocking reasons."""
    groups = []
    blockers = []

    for component in component_rows:
        all_sections = sections_by_component.get(component["component_id"], [])
        candidates = [section for section in all_sections if section["is_selectable"]]

        if not candidates:
            if not all_sections:
                reason = "no active mapped sections"
            elif not any(section["enrolled_count"] < section["capacity"] for section in all_sections):
                reason = "all active sections are full"
            else:
                reason = "available section(s) have no meeting-time records"

            blockers.append(
                f"{component['course_code']} — {component['component_type']} "
                f"({component['component_code']}): {reason}"
            )
            continue

        groups.append({
            "component_id": component["component_id"],
            "course_id": component["course_id"],
            "course_code": component["course_code"],
            "component_type": component["component_type"],
            "component_code": component["component_code"],
            "sections": candidates,
        })

    # Search the most constrained component first to prune conflicts early.
    groups.sort(
        key=lambda group: (
            len(group["sections"]),
            group["course_code"],
            group["component_type"],
        )
    )

    return groups, blockers


def _generate_combinations(component_groups):
    """Backtracking search for up to five conflict-free component combinations."""
    options = []
    visited_nodes = 0
    search_limit_reached = False

    def search(index, chosen_sections, chosen_meetings):
        nonlocal visited_nodes, search_limit_reached

        if len(options) >= MAX_AUTO_OPTIONS:
            return

        if visited_nodes >= MAX_SEARCH_NODES:
            search_limit_reached = True
            return

        if index == len(component_groups):
            options.append(list(chosen_sections))
            return

        group = component_groups[index]

        for section in group["sections"]:
            if len(options) >= MAX_AUTO_OPTIONS:
                return

            visited_nodes += 1
            candidate_meetings = section["meetings"]

            if _has_conflict(chosen_meetings + candidate_meetings):
                continue

            chosen_sections.append(section)
            search(
                index + 1,
                chosen_sections,
                chosen_meetings + candidate_meetings,
            )
            chosen_sections.pop()

            if search_limit_reached:
                return

    search(0, [], [])
    return options, search_limit_reached


def _validate_plan_prerequisites(db, student_id, course_ids):
    missing = _get_missing_prerequisites(db, student_id, course_ids)
    if not missing:
        return None

    descriptions = [
        f"{row['course_code']} requires {row['prerequisite_code']}"
        for row in missing
    ]
    return "Unmet prerequisites: " + "; ".join(descriptions)


def _generate_options_for_plan(db, student_id, semester_id, plan_id):
    courses = _get_plan_courses(db, plan_id)
    if not courses:
        return [], "Your course plan is empty. Add courses before generating a timetable.", False

    course_ids = [course["course_id"] for course in courses]

    prerequisite_error = _validate_plan_prerequisites(db, student_id, course_ids)
    if prerequisite_error:
        return [], prerequisite_error, False

    component_rows = _get_required_components(db, course_ids)
    components_by_course = {course_id: 0 for course_id in course_ids}
    for component in component_rows:
        components_by_course[component["course_id"]] += 1

    courses_without_components = [
        course["course_code"]
        for course in courses
        if components_by_course[course["course_id"]] == 0
    ]

    if courses_without_components:
        return [], (
            "Required component definitions are missing for: "
            + ", ".join(courses_without_components)
        ), False

    sections_by_component = _load_component_sections(
        db,
        semester_id,
        component_rows,
    )

    groups, blockers = _build_auto_candidates(
        component_rows,
        sections_by_component,
    )

    if blockers:
        return [], "Timetable generation was blocked: " + " | ".join(blockers), False

    options, search_limit_reached = _generate_combinations(groups)

    if not options:
        if search_limit_reached:
            return [], "The timetable search limit was reached before a valid option was found.", True
        return [], (
            "No conflict-free timetable can be generated from the currently "
            "available sections. Try changing your selected courses."
        ), False

    return options, None, search_limit_reached


def _validate_saved_timetable(db, student_id, semester_id, plan_id, timetable_id):
    courses = _get_plan_courses(db, plan_id)
    if not courses:
        return "Your course plan is empty."

    course_ids = [course["course_id"] for course in courses]

    prerequisite_error = _validate_plan_prerequisites(db, student_id, course_ids)
    if prerequisite_error:
        return prerequisite_error

    required_components = _get_required_components(db, course_ids)
    expected_component_ids = {
        component["component_id"] for component in required_components
    }

    if len(expected_component_ids) != len(required_components):
        return "The course plan contains invalid component definitions."

    selected_rows = db.execute(
        """
        SELECT
            s.section_id,
            s.course_id,
            s.component_id,
            s.capacity,
            s.enrolled_count,
            s.is_active,
            s.semester_id
        FROM TIMETABLE_SECTION ts
        JOIN SECTION s
            ON s.section_id = ts.section_id
        WHERE ts.timetable_id = ?
        """,
        (timetable_id,),
    ).fetchall()

    if not selected_rows:
        return "This timetable contains no sections."

    actual_component_ids = []
    selected_section_ids = []

    for row in selected_rows:
        if row["course_id"] not in course_ids:
            return "This timetable contains a section outside your current course plan."

        if row["semester_id"] != semester_id or not row["is_active"]:
            return "A section in this timetable is no longer active for the current semester."

        if row["enrolled_count"] >= row["capacity"]:
            return "A section in this timetable is now full. Generate or select another option."

        if row["component_id"] is None:
            return "This is an older timetable with unmapped sections. Generate a new component-complete timetable."

        actual_component_ids.append(row["component_id"])
        selected_section_ids.append(row["section_id"])

    if len(actual_component_ids) != len(set(actual_component_ids)):
        return "This timetable selects more than one section for a required component."

    if set(actual_component_ids) != expected_component_ids:
        return "This timetable does not contain every required course component. Generate a complete alternative."

    meetings = _get_meetings(db, selected_section_ids)
    if len(meetings) == 0:
        return "This timetable has no meeting-time information and cannot be activated."

    sections_with_meetings = {row["section_id"] for row in meetings}
    if sections_with_meetings != set(selected_section_ids):
        return "At least one selected section is missing meeting-time information."

    if _has_conflict(meetings):
        return "This timetable now contains overlapping class meetings."

    return None


# ---------------------------------------------------------------------------
# Data for Schedule Lab page
# ---------------------------------------------------------------------------

def _get_page_data(db, student_id, semester_id, plan_id):
    courses = _get_plan_courses(db, plan_id)
    course_ids = [course["course_id"] for course in courses]

    component_rows = _get_required_components(db, course_ids)
    sections_by_component = _load_component_sections(
        db,
        semester_id,
        component_rows,
    )

    components_by_course = {}
    for component in component_rows:
        component_data = dict(component)
        component_data["sections"] = sections_by_component.get(
            component["component_id"], []
        )
        components_by_course.setdefault(component["course_id"], []).append(component_data)

    for course in courses:
        course["components"] = components_by_course.get(course["course_id"], [])

    alternatives = db.execute(
        """
        SELECT
            t.timetable_id,
            t.name,
            t.is_selected,
            t.generation_mode,
            t.generated_at,
            COUNT(ts.section_id) AS section_count
        FROM TIMETABLE t
        LEFT JOIN TIMETABLE_SECTION ts
            ON ts.timetable_id = t.timetable_id
        WHERE t.plan_id = ?
        GROUP BY t.timetable_id
        ORDER BY t.generated_at DESC, t.timetable_id DESC
        """,
        (plan_id,),
    ).fetchall()

    alternative_details = {}

    for alternative in alternatives:
        selected_sections = db.execute(
            """
            SELECT
                s.section_id,
                s.section_code,
                s.component_id,
                cc.component_type,
                cc.component_code,
                c.course_code,
                c.title AS course_title
            FROM TIMETABLE_SECTION ts
            JOIN SECTION s
                ON s.section_id = ts.section_id
            JOIN COURSE c
                ON c.course_id = s.course_id
            LEFT JOIN COURSE_COMPONENT cc
                ON cc.component_id = s.component_id
            WHERE ts.timetable_id = ?
            ORDER BY c.course_code, cc.display_order, s.section_code
            """,
            (alternative["timetable_id"],),
        ).fetchall()

        section_ids = [row["section_id"] for row in selected_sections]
        meetings = _get_meetings(db, section_ids)

        selected_component_ids = [
            row["component_id"]
            for row in selected_sections
            if row["component_id"] is not None
        ]
        expected_component_ids = {
            row["component_id"] for row in component_rows
        }
        component_complete = (
            len(selected_component_ids) == len(component_rows)
            and len(selected_component_ids) == len(set(selected_component_ids))
            and set(selected_component_ids) == expected_component_ids
        )

        alternative_details[alternative["timetable_id"]] = {
            "sections": selected_sections,
            "meetings": meetings,
            "metrics": _schedule_metrics(meetings),
            "component_complete": component_complete,
        }

    can_generate = bool(courses) and len(component_rows) > 0 and all(
        course["components"] for course in courses
    )

    return {
        "courses": courses,
        "alternatives": alternatives,
        "alternative_details": alternative_details,
        "total_required_components": len(component_rows),
        "can_generate": can_generate,
    }


# ---------------------------------------------------------------------------
# POST actions
# ---------------------------------------------------------------------------

def _handle_auto_generation(db, student_id, semester, plan_id):
    try:
        # Lock the database against concurrent writes while validating and saving.
        db.execute("BEGIN IMMEDIATE")
        _delete_expired_unselected_options(db, plan_id)

        options, error, search_limit_reached = _generate_options_for_plan(
            db,
            student_id,
            semester["semester_id"],
            plan_id,
        )

        if error:
            db.rollback()
            flash(error, "error")
            return redirect(url_for("timetable.schedule_lab"))

        generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        name_timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")

        for index, option_sections in enumerate(options, start=1):
            cursor = db.execute(
                """
                INSERT INTO TIMETABLE (
                    plan_id,
                    name,
                    is_selected,
                    generation_mode,
                    generated_at
                )
                VALUES (?, ?, 0, 'AUTO', ?)
                """,
                (
                    plan_id,
                    f"Auto Option {index} - {name_timestamp}",
                    generated_at,
                ),
            )

            timetable_id = cursor.lastrowid

            db.executemany(
                """
                INSERT INTO TIMETABLE_SECTION (
                    timetable_id,
                    section_id
                )
                VALUES (?, ?)
                """,
                [
                    (timetable_id, section["section_id"])
                    for section in option_sections
                ],
            )

        db.commit()

        if len(options) < 3 and search_limit_reached:
            flash(
                f"Generated and saved {len(options)} valid timetable option(s). "
                "The search limit was reached, so additional possible combinations "
                "could not be confirmed.",
                "warning",
            )
        elif len(options) < 3:
            flash(
                f"Generated and saved {len(options)} valid timetable option(s). "
                "Fewer than three were possible with the current section availability "
                "and conflict constraints.",
                "success",
            )
        else:
            flash(
                f"Successfully generated and saved {len(options)} timetable alternatives.",
                "success",
            )

    except sqlite3.IntegrityError:
        db.rollback()
        flash(
            "The generated alternatives could not be saved because a database constraint was not satisfied.",
            "error",
        )
    except Exception:
        db.rollback()
        raise

    return redirect(url_for("timetable.schedule_lab"))


def _handle_manual_creation(db, student_id, semester, plan_id):
    name = request.form.get("name", "").strip()
    if not name:
        flash("Enter a name for your timetable.", "error")
        return redirect(url_for("timetable.schedule_lab"))

    if len(name) > 80:
        flash("Timetable name must be 80 characters or fewer.", "error")
        return redirect(url_for("timetable.schedule_lab"))

    try:
        db.execute("BEGIN IMMEDIATE")
        _delete_expired_unselected_options(db, plan_id)

        courses = _get_plan_courses(db, plan_id)
        if not courses:
            db.rollback()
            flash("Your course plan is empty.", "error")
            return redirect(url_for("timetable.schedule_lab"))

        course_ids = [course["course_id"] for course in courses]
        prerequisite_error = _validate_plan_prerequisites(db, student_id, course_ids)
        if prerequisite_error:
            db.rollback()
            flash(prerequisite_error, "error")
            return redirect(url_for("timetable.schedule_lab"))

        components = _get_required_components(db, course_ids)
        if not components:
            db.rollback()
            flash("No required course components are configured for this plan.", "error")
            return redirect(url_for("timetable.schedule_lab"))

        selected_section_ids = []

        for component in components:
            field_name = f"component_{component['component_id']}"
            raw_section_id = request.form.get(field_name, "").strip()

            try:
                section_id = int(raw_section_id)
            except (TypeError, ValueError):
                db.rollback()
                flash(
                    f"Choose a section for {component['course_code']} — {component['component_type']}.",
                    "error",
                )
                return redirect(url_for("timetable.schedule_lab"))

            section = db.execute(
                """
                SELECT
                    section_id,
                    course_id,
                    component_id,
                    capacity,
                    enrolled_count,
                    is_active
                FROM SECTION
                WHERE section_id = ?
                  AND course_id = ?
                  AND component_id = ?
                  AND semester_id = ?
                LIMIT 1
                """,
                (
                    section_id,
                    component["course_id"],
                    component["component_id"],
                    semester["semester_id"],
                ),
            ).fetchone()

            if section is None or not section["is_active"]:
                db.rollback()
                flash("One of the selected sections is invalid or inactive.", "error")
                return redirect(url_for("timetable.schedule_lab"))

            if section["enrolled_count"] >= section["capacity"]:
                db.rollback()
                flash(
                    f"The selected section for {component['course_code']} — "
                    f"{component['component_type']} is full.",
                    "error",
                )
                return redirect(url_for("timetable.schedule_lab"))

            selected_section_ids.append(section_id)

        if len(selected_section_ids) != len(set(selected_section_ids)):
            db.rollback()
            flash("A section cannot be selected more than once.", "error")
            return redirect(url_for("timetable.schedule_lab"))

        meetings = _get_meetings(db, selected_section_ids)
        sections_with_meetings = {row["section_id"] for row in meetings}
        if sections_with_meetings != set(selected_section_ids):
            db.rollback()
            flash("Every selected component section must have meeting-time information.", "error")
            return redirect(url_for("timetable.schedule_lab"))

        if _has_conflict(meetings):
            db.rollback()
            flash(
                "This timetable contains overlapping meetings. Choose different sections.",
                "error",
            )
            return redirect(url_for("timetable.schedule_lab"))

        has_selected_timetable = db.execute(
            """
            SELECT timetable_id
            FROM TIMETABLE
            WHERE plan_id = ?
              AND is_selected = 1
            LIMIT 1
            """,
            (plan_id,),
        ).fetchone()

        cursor = db.execute(
            """
            INSERT INTO TIMETABLE (
                plan_id,
                name,
                is_selected,
                generation_mode,
                generated_at
            )
            VALUES (?, ?, ?, 'MANUAL', ?)
            """,
            (
                plan_id,
                name,
                0 if has_selected_timetable else 1,
                datetime.now(timezone.utc).isoformat(),
            ),
        )

        timetable_id = cursor.lastrowid
        db.executemany(
            """
            INSERT INTO TIMETABLE_SECTION (
                timetable_id,
                section_id
            )
            VALUES (?, ?)
            """,
            [(timetable_id, section_id) for section_id in selected_section_ids],
        )

        db.commit()
        flash("Your manual timetable alternative has been saved.", "success")

    except sqlite3.IntegrityError:
        db.rollback()
        flash("Could not save this timetable. Please review your selections.", "error")
    except Exception:
        db.rollback()
        raise

    return redirect(url_for("timetable.schedule_lab"))


def _handle_timetable_selection(db, student_id, semester, plan_id):
    try:
        timetable_id = int(request.form.get("timetable_id", ""))
    except (TypeError, ValueError):
        flash("Invalid timetable selection.", "error")
        return redirect(url_for("timetable.schedule_lab"))

    try:
        db.execute("BEGIN IMMEDIATE")

        owned_timetable = db.execute(
            """
            SELECT timetable_id, generated_at, is_selected
            FROM TIMETABLE
            WHERE timetable_id = ?
              AND plan_id = ?
            """,
            (timetable_id, plan_id),
        ).fetchone()

        if owned_timetable is None:
            db.rollback()
            flash("This timetable does not belong to your course plan or has expired.", "error")
            return redirect(url_for("timetable.schedule_lab"))

        if (
            not owned_timetable["is_selected"]
            and _is_option_expired(owned_timetable["generated_at"])
        ):
            db.execute(
                "DELETE FROM TIMETABLE WHERE timetable_id = ? AND plan_id = ?",
                (timetable_id, plan_id),
            )
            db.commit()
            flash(
                f"This timetable option expired after {UNSELECTED_OPTION_TTL_HOURS} hours. Generate new options to continue.",
                "warning",
            )
            return redirect(url_for("timetable.schedule_lab"))

        validation_error = _validate_saved_timetable(
            db,
            student_id,
            semester["semester_id"],
            plan_id,
            timetable_id,
        )

        if validation_error:
            db.rollback()
            flash(validation_error, "error")
            return redirect(url_for("timetable.schedule_lab"))

        db.execute(
            """
            UPDATE TIMETABLE
            SET is_selected = 0
            WHERE plan_id = ?
            """,
            (plan_id,),
        )

        db.execute(
            """
            UPDATE TIMETABLE
            SET is_selected = 1
            WHERE timetable_id = ?
              AND plan_id = ?
            """,
            (timetable_id, plan_id),
        )

        # Once the student explicitly selects an option, keep only that
        # selected timetable for this plan. TIMETABLE_SECTION rows are
        # removed by the existing ON DELETE CASCADE relationship.
        db.execute(
            """
            DELETE FROM TIMETABLE
            WHERE plan_id = ?
              AND timetable_id <> ?
            """,
            (plan_id, timetable_id),
        )

        db.commit()
        flash(
            "Your active timetable has been saved. Other alternatives were removed.",
            "success",
        )

    except sqlite3.IntegrityError:
        db.rollback()
        flash("Could not select this timetable. Please try again.", "error")
    except Exception:
        db.rollback()
        raise

    return redirect(url_for("timetable.schedule_lab"))


# ---------------------------------------------------------------------------
# Schedule Lab route
# ---------------------------------------------------------------------------

@timetable_bp.route("/timetable", methods=["GET", "POST"])
def schedule_lab():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    if session.get("role") != "STUDENT":
        return "This page is available to student accounts only.", 403

    db = get_db()
    student_id = session["user_id"]

    semester = db.execute(
        """
        SELECT semester_id, name
        FROM SEMESTER
        WHERE is_current = 1
        LIMIT 1
        """
    ).fetchone()

    if semester is None:
        return render_template(
            "timetable/schedule_lab.html",
            semester=None,
            courses=[],
            alternatives=[],
            alternative_details={},
            total_required_components=0,
            can_generate=False,
            error="No current semester is configured.",
        )

    plan = _get_student_plan(db, student_id, semester["semester_id"])

    if plan is None:
        return render_template(
            "timetable/schedule_lab.html",
            semester=semester,
            courses=[],
            alternatives=[],
            alternative_details={},
            total_required_components=0,
            can_generate=False,
            error="Add courses to My Plan before creating a timetable.",
        )

    plan_id = plan["plan_id"]

    if request.method == "GET":
        try:
            db.execute("BEGIN IMMEDIATE")
            expired_count = _delete_expired_unselected_options(db, plan_id)
            db.commit()
            if expired_count:
                flash(
                    f"{expired_count} unselected timetable option(s) expired and were removed after {UNSELECTED_OPTION_TTL_HOURS} hours.",
                    "warning",
                )
        except Exception:
            db.rollback()
            raise

    if request.method == "POST":
        action = request.form.get("action", "").strip().lower()

        if action == "generate":
            return _handle_auto_generation(db, student_id, semester, plan_id)

        if action == "create":
            return _handle_manual_creation(db, student_id, semester, plan_id)

        if action == "select":
            return _handle_timetable_selection(db, student_id, semester, plan_id)

        flash("Unknown Schedule Lab action.", "error")
        return redirect(url_for("timetable.schedule_lab"))

    page_data = _get_page_data(
        db,
        student_id,
        semester["semester_id"],
        plan_id,
    )

    return render_template(
        "timetable/schedule_lab.html",
        semester=semester,
        courses=page_data["courses"],
        alternatives=page_data["alternatives"],
        alternative_details=page_data["alternative_details"],
        total_required_components=page_data["total_required_components"],
        can_generate=page_data["can_generate"],
        error=None,
    )
