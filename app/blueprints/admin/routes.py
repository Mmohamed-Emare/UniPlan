import sqlite3

from flask import (
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for
)


from app.database.connection import get_db
from app.services.gpa_dependencies import gpa_service
from app.services.assignment_dependencies import assignment_service
from app.services.admin_dependencies import (
    admin_dashboard_service,
    admin_user_service,
)

from app.services.academic_record_dependencies import (
    academic_record_service,
)

from app.services.course_administration_dependencies import (
    course_administration_service,
)

from app.services.semester_dependencies import semester_service
from app.services.course_offering_dependencies import course_offering_service



admin_bp = Blueprint(
    "admin",
    __name__,
    url_prefix="/admin"
)




@admin_bp.before_request
def require_administrator():
    """
    Protect the Admin workspace using the account already
    validated by the application-level authentication hook.
    """

    authenticated_user = getattr(g, "current_user", None)

    if authenticated_user is None:
        return redirect(url_for("auth.login"))

    role = str(authenticated_user.role).strip().upper()

    if role != "ADMIN":
        abort(403)

    session["user_id"] = authenticated_user.user_id
    session["full_name"] = authenticated_user.full_name
    session["role"] = role

def get_optional_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def get_assignment_redirect(context, staff_role):
    return redirect(
        url_for(
            "admin.assignments",
            semester_id=context.semester_id,
            course_id=context.course_id,
            role=staff_role,
        )
    )



# ============================================================
# ADMINISTRATOR DASHBOARD
# ============================================================

@admin_bp.route("/dashboard")
def dashboard():
    dashboard_data = admin_dashboard_service.build_dashboard(
        get_db()
    )

    return render_template(
        "admin/dashboard.html",
        stats=dashboard_data.stats,
        current_semester=dashboard_data.current_semester,
        recent_users=dashboard_data.recent_users,
    )


# ============================================================
# USER MANAGEMENT
# ============================================================

@admin_bp.route("/users", methods=["GET"])
def users():
    users_page = admin_user_service.get_users_page(
        get_db(),
        request.args,
    )

    return render_template(
        "admin/users.html",
        users=users_page.users,
        total_users=users_page.total_users,
        search_query=users_page.search_query,
        role_filter=users_page.role_filter,
        status_filter=users_page.status_filter,
        current_admin_id=session["user_id"],
    )


@admin_bp.route("/users/create", methods=["POST"])
def create_staff_user():
    result = admin_user_service.create_staff_user(
        get_db(),
        full_name=request.form.get("full_name", ""),
        email=request.form.get("email", ""),
        role=request.form.get("role", ""),
        password=request.form.get("password", ""),
        confirm_password=request.form.get("confirm_password", ""),
    )

    error_messages = {
        "invalid_role": (
            "Only TA and Instructor accounts can be created here."
        ),
        "invalid_name": (
            "Please enter a valid full name (maximum 150 characters)."
        ),
        "invalid_email": "Please enter a valid email address.",
        "short_password": (
            "The password must contain at least 12 characters."
        ),
        "password_mismatch": "The passwords do not match.",
        "duplicate_email": (
            "An account with this email address already exists."
        ),
        "integrity_error": (
            "The account could not be created because the email "
            "may already be registered."
        ),
    }

    if result.status == "created":
        flash(
            (
                f"{result.role} account created successfully. "
                f"User ID: {result.user_id}"
            ),
            "success",
        )
    else:
        flash(error_messages[result.status], "error")

    return redirect(url_for("admin.users"))


@admin_bp.route("/users/<int:user_id>/toggle-status", methods=["POST"])
def toggle_user_status(user_id):
    result = admin_user_service.toggle_user_status(
        get_db(),
        user_id,
        session["user_id"],
    )

    if result.status == "not_found":
        abort(404)

    if result.status == "own_account":
        flash(
            "You cannot change the status of your own account.",
            "error",
        )
    elif result.status == "last_admin":
        flash(
            "The last active Administrator cannot be deactivated.",
            "error",
        )
    else:
        status_label = (
            "activated"
            if result.is_active
            else "deactivated"
        )

        flash(
            f"Account for {result.full_name} was {status_label}.",
            "success",
        )

    return redirect(url_for("admin.users"))


# ============================================================
# STAFF ASSIGNMENTS
# ============================================================

@admin_bp.route("/assignments", methods=["GET"])
def assignments():

    page_data = assignment_service.get_admin_assignments_page(
        get_db(),
        request.args,
    )

    return render_template(
        "admin/assignments.html",
        semesters=page_data.semesters,
        courses=page_data.courses,
        sections=page_data.sections,
        staff_users=page_data.staff_users,
        assignments=page_data.assignments,
        total_assignments=page_data.total_assignments,
        selected_semester_id=page_data.selected_semester_id,
        selected_course_id=page_data.selected_course_id,
        role_filter=page_data.role_filter,
    )



@admin_bp.route("/assignments/create", methods=["POST"])
def create_staff_assignment():

    result = assignment_service.create_staff_assignment(
        get_db(),
        request.form,
    )

    if result.status == "invalid_selection":
        flash(
            "Please select a valid section and staff member.",
            "error",
        )
        return redirect(url_for("admin.assignments"))

    if result.status == "invalid_role":
        flash("Please select a valid staff role.", "error")
        return redirect(url_for("admin.assignments"))

    if result.status == "primary_must_be_instructor":
        flash(
            "Only an Instructor can be designated as Primary Instructor.",
            "error",
        )
        return redirect(url_for("admin.assignments"))

    if result.status == "invalid_section":
        flash(
            "The selected section does not exist or is inactive.",
            "error",
        )
        return redirect(url_for("admin.assignments"))

    if result.status == "integrity_error":
        flash(
            "The assignment could not be created. It may already exist, "
            "or the section may already have a Primary Instructor.",
            "error",
        )
        return redirect(url_for("admin.assignments"))

    if result.status == "invalid_staff":
        flash(
            "The selected staff account does not exist or is inactive.",
            "error",
        )

    elif result.status == "role_mismatch":
        flash(
            "The selected staff member does not match the selected role.",
            "error",
        )

    elif result.status == "duplicate":
        flash(
            "This staff member is already assigned to this section.",
            "error",
        )

    elif result.status == "primary_exists":
        flash(
            "This section already has a Primary Instructor. "
            "Remove the existing primary assignment before "
            "adding another one.",
            "error",
        )

    elif result.status == "created":
        flash(
            f"{result.staff_name} was assigned to the section successfully.",
            "success",
        )

    else:
        raise RuntimeError(
            f"Unexpected staff assignment result: {result.status}"
        )

    if result.context is not None:
        return get_assignment_redirect(
            result.context,
            result.context.staff_role,
        )

    return redirect(url_for("admin.assignments"))



@admin_bp.route(
    "/assignments/<int:assignment_id>/remove",
    methods=["POST"],
)
def remove_staff_assignment(assignment_id):

    result = assignment_service.remove_staff_assignment(
        get_db(),
        assignment_id,
    )

    if result.status == "not_found":
        abort(404)

    if result.status != "removed":
        raise RuntimeError(
            f"Unexpected staff assignment removal result: {result.status}"
        )

    flash(
        f"The assignment for {result.staff_name} "
        f"was removed from {result.course_code} "
        f"Section {result.section_code}.",
        "success",
    )

    return get_assignment_redirect(
        result.context,
        result.context.staff_role,
    )



# ============================================================
# ACADEMIC RECORDS - COMPLETED COURSES
# ============================================================

@admin_bp.route("/academic-records", methods=["GET"])
def academic_records():
    """View students' simulated course-completion attempts."""

    page = academic_record_service.get_records_page(
        get_db(),
        request.args,
    )

    return render_template(
        "admin/academic_records.html",
        students=page.students,
        courses=page.courses,
        semesters=page.semesters,
        records=page.records,
        record_stats=page.record_stats,
        selected_student_id=page.selected_student_id,
        selected_course_id=page.selected_course_id,
        selected_semester_id=page.selected_semester_id,
        status_filter=page.status_filter,
        search_query=page.search_query,
        today_utc=page.today_utc,
    )


@admin_bp.route("/academic-records/create", methods=["POST"])
def create_academic_record():
    """Append a simulated PASSED or FAILED course attempt for a student."""

    result = academic_record_service.create_academic_record(
        get_db(),
        student_id=request.form.get("student_id"),
        course_id=request.form.get("course_id"),
        semester_id=request.form.get("semester_id"),
        completion_status=request.form.get("completion_status", ""),
        completed_date_value=request.form.get("completed_at", ""),
    )

    error_messages = {
        "invalid_selection": (
            "Select a valid student, course, and semester."
        ),
        "invalid_status": "Select either PASSED or FAILED.",
        "invalid_date": "Enter a valid course completion date.",
        "future_date": "The completion date cannot be in the future.",
        "invalid_student": (
            "The selected account is not a valid student "
            "with a student profile."
        ),
        "invalid_course": "The selected course does not exist.",
        "invalid_semester": "The selected semester does not exist.",
        "integrity_error": (
            "The academic record could not be saved. "
            "Check the selected records and try again."
        ),
    }

    if result.status != "created":
        flash(error_messages[result.status], "error")
        return redirect(url_for("admin.academic_records"))

    if result.completion_status == "PASSED":
        flash(
            f"PASSED result recorded for {result.student_name} "
            f"in {result.course_code}. This attempt can satisfy "
            "the course prerequisite.",
            "success",
        )
    else:
        flash(
            f"FAILED result recorded for {result.student_name} "
            f"in {result.course_code}. Failed attempts remain "
            "in the academic history and do not satisfy prerequisites.",
            "success",
        )

    return redirect(
        url_for(
            "admin.academic_records",
            student_id=result.student_id,
            course_id=result.course_id,
            semester_id=result.semester_id,
        )
    )



# ============================================================
# ADMIN COURSE CATALOG MANAGEMENT
# ============================================================

COURSE_CATALOG_SPECIAL_DEPARTMENTS = {
    "Faculty Requirements",
    "University Requirements",
}




@admin_bp.route("/courses", methods=["GET"])
def course_catalog():
    page = course_administration_service.get_catalog_page(
        get_db(),
        request.args,
    )

    return render_template(
        "admin/courses.html",
        courses=page.courses,
        departments=page.departments,
        editing_course=page.editing_course,
        search_query=page.search_query,
        status_filter=page.status_filter,
        total_courses=page.total_courses,
        active_courses=page.active_courses,
        inactive_courses=page.inactive_courses,
        filtered_count=page.filtered_count,
        page=page.page,
        total_pages=page.total_pages,
    )


@admin_bp.route("/courses/create", methods=["POST"])
def create_course():
    result = course_administration_service.create_course(
        get_db(),
        request.form,
    )

    if result.status == "created":
        flash(
            f"{result.course_code} was added to the course catalogue.",
            "success",
        )
    else:
        flash(result.message, "error")

    return redirect(url_for("admin.course_catalog"))


@admin_bp.route(
    "/courses/<int:course_id>/update",
    methods=["POST"]
)
def update_course(course_id):
    result = course_administration_service.update_course(
        get_db(),
        course_id,
        request.form,
    )

    if result.status == "not_found":
        flash("The selected course was not found.", "error")
        return redirect(url_for("admin.course_catalog"))

    if result.status == "updated":
        flash(
            f"{result.course_code} was updated successfully.",
            "success",
        )
        return redirect(url_for("admin.course_catalog"))

    flash(result.message, "error")

    return redirect(
        url_for("admin.course_catalog", edit_id=course_id)
    )


@admin_bp.route(
    "/courses/<int:course_id>/toggle-status",
    methods=["POST"]
)
def toggle_course_status(course_id):
    result = course_administration_service.toggle_course_status(
        get_db(),
        course_id,
    )

    if result.status == "not_found":
        flash("The selected course was not found.", "error")
    else:
        action = (
            "activated"
            if result.is_active
            else "deactivated"
        )
        flash(
            f"{result.course_code} was {action}.",
            "success",
        )

    return redirect(url_for("admin.course_catalog"))


# ============================================================
# ADMIN COURSE COMPONENTS MANAGEMENT
# ============================================================





@admin_bp.route(
    "/courses/<int:course_id>/components",
    methods=["GET"]
)
def course_components(course_id):
    page = course_administration_service.get_components_page(
        get_db(),
        course_id,
    )

    if page is None:
        abort(404)

    return render_template(
        "admin/course_components.html",
        course=page.course,
        components=page.components,
        total_components=page.total_components,
        required_components=page.required_components,
        total_linked_sections=page.total_linked_sections,
    )


@admin_bp.route(
    "/courses/<int:course_id>/components/create",
    methods=["POST"]
)
def create_course_component(course_id):
    result = course_administration_service.create_course_component(
        get_db(),
        course_id,
        request.form,
    )

    if result.status == "not_found":
        abort(404)

    if result.status == "created":
        flash(
            (
                f"{result.component_code} was added "
                f"to {result.course_code}."
            ),
            "success",
        )
    else:
        flash(result.message, "error")

    return redirect(
        url_for("admin.course_components", course_id=course_id)
    )


@admin_bp.route(
    "/courses/<int:course_id>/components/<int:component_id>/update",
    methods=["POST"]
)
def update_course_component(course_id, component_id):
    result = course_administration_service.update_course_component(
        get_db(),
        course_id,
        component_id,
        request.form,
    )

    if result.status == "updated":
        flash(
            f"{result.component_code} was updated successfully.",
            "success",
        )
    else:
        flash(result.message, "error")

    return redirect(
        url_for("admin.course_components", course_id=course_id)
    )


# ============================================================
# ADMIN COURSE PREREQUISITES MANAGEMENT
# ============================================================




@admin_bp.route(
    "/courses/<int:course_id>/prerequisites",
    methods=["GET"]
)
def course_prerequisites(course_id):
    page = course_administration_service.get_prerequisites_page(
        get_db(),
        course_id,
    )

    if page is None:
        abort(404)

    return render_template(
        "admin/course_prerequisites.html",
        course=page.course,
        prerequisites=page.prerequisites,
        available_courses=page.available_courses,
        total_prerequisites=page.total_prerequisites,
        active_prerequisites=page.active_prerequisites,
        inactive_prerequisites=page.inactive_prerequisites,
    )


@admin_bp.route(
    "/courses/<int:course_id>/prerequisites/create",
    methods=["POST"]
)
def create_course_prerequisite(course_id):
    result = course_administration_service.create_course_prerequisite(
        get_db(),
        course_id,
        request.form.get("prerequisite_course_id"),
    )

    if result.status == "created":
        flash(
            (
                f"{result.prerequisite_code} was added as a prerequisite "
                f"for {result.course_code}."
            ),
            "success",
        )

        return redirect(
            url_for(
                "admin.course_prerequisites",
                course_id=course_id,
            )
        )

    flash(result.message, "error")

    if result.status == "not_found":
        return redirect(url_for("admin.course_catalog"))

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
    result = course_administration_service.remove_course_prerequisite(
        get_db(),
        course_id,
        prerequisite_course_id,
    )

    if result.status == "removed":
        flash(
            (
                f"{result.prerequisite_code} was removed "
                f"from the prerequisites of {result.course_code}."
            ),
            "success",
        )
    else:
        flash(result.message, "error")

    return redirect(
        url_for("admin.course_prerequisites", course_id=course_id)
    )
# ============================================================
# FR-04: SEMESTERS, COURSE OFFERINGS, SECTIONS AND MEETINGS
# ============================================================



def _fr04_offerings_redirect(course_id, semester_id=None):
    values = {"course_id": course_id}

    if semester_id is not None:
        values["semester_id"] = semester_id

    return redirect(url_for("admin.course_offerings", **values))




# ------------------------------------------------------------
# SEMESTER MANAGEMENT
# ------------------------------------------------------------

@admin_bp.route("/semesters")
def semesters():
    page = semester_service.get_semesters(get_db())

    return render_template(
        "admin/semesters.html",
        semesters=page.semesters,
    )


@admin_bp.route("/semesters/create", methods=["POST"])
def create_semester():
    result = semester_service.create_semester(
        get_db(),
        request.form,
    )

    flash(
        result.message,
        "success" if result.status == "created" else "error",
    )

    return redirect(url_for("admin.semesters"))


@admin_bp.route(
    "/semesters/<int:semester_id>/update",
    methods=["POST"]
)
def update_semester(semester_id):
    result = semester_service.update_semester(
        get_db(),
        semester_id,
        request.form,
    )

    flash(
        result.message,
        "success" if result.status == "updated" else "error",
    )

    return redirect(url_for("admin.semesters"))


@admin_bp.route(
    "/semesters/<int:semester_id>/set-current",
    methods=["POST"]
)
def set_current_semester(semester_id):
    result = semester_service.set_current_semester(
        get_db(),
        semester_id,
    )

    flash(
        result.message,
        "success" if result.status == "updated" else "error",
    )

    return redirect(url_for("admin.semesters"))


# ------------------------------------------------------------
# COURSE OFFERINGS
# ------------------------------------------------------------

@admin_bp.route("/courses/<int:course_id>/offerings")
def course_offerings(course_id):
    page = course_offering_service.get_offerings_page(
        get_db(),
        course_id,
        request.args.get("semester_id"),
    )

    if page is None:
        abort(404)

    return render_template(
        "admin/course_offerings.html",
        course=page.course,
        semesters=page.semesters,
        selected_semester=page.selected_semester,
        components=page.components,
        sections=page.sections,
        days=page.days,
    )


# ------------------------------------------------------------
# SECTION MANAGEMENT
# ------------------------------------------------------------

@admin_bp.route(
    "/courses/<int:course_id>/offerings/sections/create",
    methods=["POST"]
)
def create_course_section(course_id):
    result = course_offering_service.create_section(
        get_db(),
        course_id,
        request.form,
    )

    if result.status == "not_found":
        abort(404)

    flash(
        result.message,
        "success" if result.status == "created" else "error",
    )

    return _fr04_offerings_redirect(
        course_id,
        result.semester_id,
    )


@admin_bp.route(
    (
        "/courses/<int:course_id>/offerings/"
        "sections/<int:section_id>/update"
    ),
    methods=["POST"]
)
def update_course_section(course_id, section_id):
    result = course_offering_service.update_section(
        get_db(),
        course_id,
        section_id,
        request.form,
    )

    flash(
        result.message,
        "success" if result.status == "updated" else "error",
    )

    return _fr04_offerings_redirect(
        course_id,
        result.semester_id,
    )


@admin_bp.route(
    (
        "/courses/<int:course_id>/offerings/"
        "sections/<int:section_id>/toggle-status"
    ),
    methods=["POST"]
)
def toggle_course_section_status(course_id, section_id):
    result = course_offering_service.toggle_section_status(
        get_db(),
        course_id,
        section_id,
    )

    flash(
        result.message,
        "success"
        if result.status in ("activated", "deactivated")
        else "error",
    )

    return _fr04_offerings_redirect(
        course_id,
        result.semester_id,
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
    result = course_offering_service.create_section_meeting(
        get_db(),
        course_id,
        section_id,
        request.form,
    )

    flash(
        result.message,
        "success" if result.status == "created" else "error",
    )

    return _fr04_offerings_redirect(
        course_id,
        result.semester_id,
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
    result = course_offering_service.update_section_meeting(
        get_db(),
        course_id,
        section_id,
        meeting_id,
        request.form,
    )

    flash(
        result.message,
        "success" if result.status == "updated" else "error",
    )

    return _fr04_offerings_redirect(
        course_id,
        result.semester_id,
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
    result = course_offering_service.remove_section_meeting(
        get_db(),
        course_id,
        section_id,
        meeting_id,
    )

    flash(
        result.message,
        "success" if result.status == "removed" else "error",
    )

    return _fr04_offerings_redirect(
        course_id,
        result.semester_id,
    )
# ============================================================
# GPA SCALE MANAGEMENT
# ============================================================

@admin_bp.route("/gpa-scale", methods=["GET"])
def gpa_scale():

    grade_scales = gpa_service.get_grade_scale_management(
        get_db()
    )

    return render_template(
        "admin/gpa_scale.html",
        grade_scales=grade_scales,
    )


@admin_bp.route(
    "/gpa-scale/create",
    methods=["POST"]
)
def create_gpa_scale():

    db = get_db()

    scale, error = gpa_service.validate_grade_scale_form(
        request.form
    )

    if error:
        flash(error, "error")
        return redirect(url_for("admin.gpa_scale"))

    try:
        status, conflict = gpa_service.create_grade_scale(
            db,
            scale,
        )

    except sqlite3.IntegrityError:
        flash(
            "The grade could not be created. Its letter grade may already exist.",
            "error",
        )

        return redirect(url_for("admin.gpa_scale"))

    if status == "overlap":
        flash(
            (
                f"This numeric range overlaps the existing "
                f"{conflict} grade range."
            ),
            "error",
        )

    elif status == "created":
        flash(
            f"Grade {scale.letter_grade} created successfully.",
            "success",
        )

    else:
        raise RuntimeError(
            f"Unexpected GPA scale create result: {status}"
        )

    return redirect(url_for("admin.gpa_scale"))


@admin_bp.route(
    "/gpa-scale/<int:grade_scale_id>/update",
    methods=["POST"]
)
def update_gpa_scale(grade_scale_id):

    db = get_db()

    scale, error = gpa_service.validate_grade_scale_form(
        request.form
    )

    if error:
        flash(error, "error")
        return redirect(url_for("admin.gpa_scale"))

    try:
        status, result = gpa_service.update_grade_scale(
            db,
            grade_scale_id,
            scale,
        )

    except sqlite3.IntegrityError:
        flash(
            "The update was rejected. The letter grade may already exist.",
            "error",
        )

        return redirect(url_for("admin.gpa_scale"))

    if status == "not_found":
        flash(
            "The selected GPA scale entry was not found.",
            "error",
        )

    elif status == "overlap":
        flash(
            (
                f"This range overlaps the existing "
                f"{result} grade range."
            ),
            "error",
        )

    elif status == "updated":
        flash(
            f"Grade {scale.letter_grade} updated successfully.",
            "success",
        )

    else:
        raise RuntimeError(
            f"Unexpected GPA scale update result: {status}"
        )

    return redirect(url_for("admin.gpa_scale"))


@admin_bp.route(
    "/gpa-scale/<int:grade_scale_id>/delete",
    methods=["POST"]
)
def delete_gpa_scale(grade_scale_id):

    db = get_db()

    status, letter_grade, usage_count = (
        gpa_service.delete_grade_scale(
            db,
            grade_scale_id,
        )
    )

    if status == "not_found":
        flash(
            "The selected grade scale entry was not found.",
            "error",
        )

    elif status == "in_use":
        flash(
            (
                f"Grade {letter_grade} is used by "
                f"{usage_count} GPA record(s) and cannot be deleted."
            ),
            "error",
        )

    elif status == "deleted":
        flash(
            f"Grade {letter_grade} deleted successfully.",
            "success",
        )

    else:
        raise RuntimeError(
            f"Unexpected GPA scale delete result: {status}"
        )

    return redirect(url_for("admin.gpa_scale"))


@admin_bp.route(
    "/gpa-scale/load-demo",
    methods=["POST"]
)
def load_demo_gpa_scale():

    loaded = gpa_service.load_demo_scale(
        get_db()
    )

    if loaded:
        flash(
            (
                "Demo 4.0 GPA scale loaded successfully. "
                "Review and adjust it to match the approved university grading policy."
            ),
            "success",
        )

    else:
        flash(
            (
                "The demo scale can only be loaded when the GPA scale "
                "table is empty. Existing scale records were preserved."
            ),
            "error",
        )

    return redirect(url_for("admin.gpa_scale"))
