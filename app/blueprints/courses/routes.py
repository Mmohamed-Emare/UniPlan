from flask import (
    Blueprint,
    abort,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from app.database.connection import get_db
from app.services.course_dependencies import course_service


courses_bp = Blueprint("courses", __name__)


# ============================================================
# STUDENT AUTHORIZATION
# ============================================================

@courses_bp.before_request
def require_student_account():
    """
    Protect the course-planning area.

    The application-level authentication hook validates the
    active account and exposes it through g.current_user.
    """

    authenticated_user = getattr(g, "current_user", None)

    if authenticated_user is None:
        return redirect(url_for("auth.login"))

    role = str(authenticated_user.role).strip().upper()

    if role != "STUDENT":
        abort(403)

    session["role"] = "STUDENT"

    return None


# ============================================================
# USER-FACING PLAN NOTICES
# ============================================================

PLAN_NOTICE_MESSAGES = {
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


def _course_details_redirect(course_id, notice):
    """Redirect to course details with a user-facing notice code."""

    return redirect(
        url_for(
            "courses.course_details",
            course_id=course_id,
            notice=notice,
        )
    )


# ============================================================
# COURSE CATALOG
# ============================================================

@courses_bp.route("/courses")
def catalog():

    catalog_data = course_service.get_catalog(
        get_db(),
        request.args,
    )

    return render_template(
        "courses/catalog.html",
        courses=catalog_data.courses,
        departments=catalog_data.departments,
        current_semester=catalog_data.current_semester,
        search_query=catalog_data.search_query,
        selected_department=catalog_data.selected_department,
        total_courses=catalog_data.total_courses,
        total_sections=catalog_data.total_sections,
        available_sections=catalog_data.available_sections,
    )


# ============================================================
# COURSE DETAILS
# ============================================================

@courses_bp.route("/courses/<int:course_id>")
def course_details(course_id):

    details = course_service.get_course_details(
        get_db(),
        course_id,
        g.current_user.user_id,
    )

    if details is None:
        abort(404)

    notice = PLAN_NOTICE_MESSAGES.get(
        request.args.get("notice", "")
    )

    return render_template(
        "courses/detail.html",
        course=details.course,
        current_semester=details.current_semester,
        prerequisites=details.prerequisites,
        sections=details.sections,
        planned_section_ids=details.planned_section_ids,
        notice=notice,
    )


# ============================================================
# ADD SECTION TO MY PLAN
# ============================================================

@courses_bp.route(
    "/courses/<int:course_id>/sections/<int:section_id>/add",
    methods=["POST"],
)
def add_section_to_plan(course_id, section_id):

    result = course_service.add_section_to_plan(
        get_db(),
        student_id=g.current_user.user_id,
        course_id=course_id,
        section_id=section_id,
    )

    if result.status not in PLAN_NOTICE_MESSAGES:
        raise RuntimeError(
            f"Unexpected course plan add result: {result.status}"
        )

    return _course_details_redirect(
        course_id,
        result.status,
    )


# ============================================================
# REMOVE SECTION FROM MY PLAN
# ============================================================

@courses_bp.route(
    "/courses/<int:course_id>/sections/<int:section_id>/remove",
    methods=["POST"],
)
def remove_section_from_plan(course_id, section_id):

    result = course_service.remove_section_from_plan(
        get_db(),
        student_id=g.current_user.user_id,
        course_id=course_id,
        section_id=section_id,
    )

    if result.status not in PLAN_NOTICE_MESSAGES:
        raise RuntimeError(
            f"Unexpected course plan remove result: {result.status}"
        )

    return _course_details_redirect(
        course_id,
        result.status,
    )
