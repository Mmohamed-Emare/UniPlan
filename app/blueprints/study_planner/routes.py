from flask import (
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from itsdangerous import URLSafeTimedSerializer, BadSignature

from app.blueprints.study_planner import study_planner_bp
from app.database.connection import get_db
from app.repositories.study_planner_repository import (
    StudyPlannerRepository,
)
from app.services.study_planner_service import (
    StudyPlannerService,
)


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------

study_planner_repository = StudyPlannerRepository()
study_planner_service = StudyPlannerService(
    study_planner_repository
)


# ---------------------------------------------------------------------------
# Student authorization
# ---------------------------------------------------------------------------

@study_planner_bp.before_request
def require_student_account():
    """
    Restrict the Study Planner to authenticated student accounts.

    Account validation is performed by the application-level
    authentication hooks. This blueprint enforces the student role
    and verifies that a student profile exists.
    """

    authenticated_user = getattr(g, "current_user", None)

    if authenticated_user is None:
        return redirect(url_for("auth.login"))

    if authenticated_user.role != "STUDENT":
        abort(403)

    if not study_planner_service.has_student_profile(
        get_db(),
        authenticated_user.user_id,
    ):
        abort(403)

    session["role"] = "STUDENT"


# ---------------------------------------------------------------------------
# Controller helpers
# ---------------------------------------------------------------------------

def _student_id():
    return g.current_user.user_id


def _get_owned_plan(db, plan_id, student_id):
    plan = study_planner_service.get_owned_plan(
        db,
        plan_id,
        student_id,
    )

    if plan is None:
        abort(404)

    return plan


def _get_owned_session(db, session_id, student_id):
    study_session = study_planner_service.get_owned_session(
        db,
        session_id,
        student_id,
    )

    if study_session is None:
        abort(404)

    return study_session


def _redirect_to_plan(plan_id):
    return redirect(
        url_for(
            "study_planner.plan_detail",
            plan_id=plan_id,
        )
    )


# ---------------------------------------------------------------------------
# Study Planner workspace
# ---------------------------------------------------------------------------

@study_planner_bp.route("/", methods=["GET"])
def index():
    db = get_db()

    workspace = study_planner_service.get_workspace(
        db,
        _student_id(),
    )

    return render_template(
        "study_planner/index.html",
        plans=workspace["plans"],
        sessions=workspace["sessions"],
        tasks=workspace["tasks"],
    )


# ---------------------------------------------------------------------------
# Generate a study plan
# ---------------------------------------------------------------------------

@study_planner_bp.route("/generate", methods=["POST"])
def generate():
    result, error = study_planner_service.generate_plan(
        get_db(),
        _student_id(),
        request.form,
        preview_only=True,
    )

    if error:
        flash(error, "error")
        return redirect(url_for("study_planner.index"))

    serializer = URLSafeTimedSerializer(
        current_app.config["SECRET_KEY"],
        salt="study-plan-preview",
    )
    token = serializer.dumps(result)

    return render_template(
        "study_planner/preview.html",
        preview=result,
        preview_token=token,
    )


@study_planner_bp.route("/accept", methods=["POST"])
def accept_preview():
    serializer = URLSafeTimedSerializer(
        current_app.config["SECRET_KEY"],
        salt="study-plan-preview",
    )

    try:
        preview = serializer.loads(
            request.form.get("preview_token", ""),
            max_age=1800,
        )
    except BadSignature:
        flash("The preview expired or is invalid. Generate it again.", "error")
        return redirect(url_for("study_planner.index"))

    result, error = study_planner_service.accept_plan_preview(
        get_db(),
        _student_id(),
        preview,
    )

    if error:
        flash(error, "error")
        return redirect(url_for("study_planner.index"))

    flash(
        f"Study plan accepted with {result['sessions_created']} sessions.",
        "success",
    )
    return _redirect_to_plan(result["plan_id"])


# ---------------------------------------------------------------------------
# View one study plan
# ---------------------------------------------------------------------------

@study_planner_bp.route(
    "/plans/<int:plan_id>",
    methods=["GET"],
)
def plan_detail(plan_id):
    db = get_db()
    student_id = _student_id()

    plan = _get_owned_plan(
        db,
        plan_id,
        student_id,
    )

    sessions = study_planner_service.list_sessions(
        db,
        student_id,
        plan_id=plan_id,
    )

    tasks = study_planner_service.get_open_tasks(
        db,
        student_id,
    )

    return render_template(
        "study_planner/plan_detail.html",
        plan=plan,
        sessions=sessions,
        tasks=tasks,
    )


# ---------------------------------------------------------------------------
# Archive a study plan
# ---------------------------------------------------------------------------

@study_planner_bp.route(
    "/plans/<int:plan_id>/archive",
    methods=["POST"],
)
def archive_plan(plan_id):
    db = get_db()
    student_id = _student_id()

    _get_owned_plan(
        db,
        plan_id,
        student_id,
    )

    archived = study_planner_service.archive_plan(
        db,
        plan_id,
        student_id,
    )

    if not archived:
        flash("The study plan could not be archived.", "error")
    else:
        flash("Study plan archived successfully.", "success")

    return redirect(url_for("study_planner.index"))


# ---------------------------------------------------------------------------
# Create a study session
# ---------------------------------------------------------------------------

@study_planner_bp.route(
    "/plans/<int:plan_id>/sessions/create",
    methods=["POST"],
)
def create_session(plan_id):
    session_id, error = study_planner_service.create_session(
        get_db(),
        _student_id(),
        plan_id,
        request.form,
    )

    if error:
        flash(error, "error")
    else:
        flash("Study session created successfully.", "success")

    return _redirect_to_plan(plan_id)


# ---------------------------------------------------------------------------
# Edit a study session
# ---------------------------------------------------------------------------

@study_planner_bp.route(
    "/sessions/<int:session_id>/edit",
    methods=["POST"],
)
def edit_session(session_id):
    db = get_db()
    student_id = _student_id()

    current = _get_owned_session(
        db,
        session_id,
        student_id,
    )

    updated, error = study_planner_service.update_session(
        db,
        student_id,
        session_id,
        request.form,
    )

    if error:
        flash(error, "error")
    elif updated:
        flash("Study session updated successfully.", "success")
    else:
        flash("The study session could not be updated.", "error")

    return _redirect_to_plan(current["plan_id"])


# ---------------------------------------------------------------------------
# Update study-session status and progress
# ---------------------------------------------------------------------------

@study_planner_bp.route(
    "/sessions/<int:session_id>/status",
    methods=["POST"],
)
def update_session_status(session_id):
    db = get_db()
    student_id = _student_id()

    current = _get_owned_session(
        db,
        session_id,
        student_id,
    )

    updated, error = study_planner_service.update_session_status(
        db,
        student_id,
        session_id,
        request.form.get("status"),
        request.form,
    )

    if error:
        flash(error, "error")
    elif updated:
        flash("Study-session progress updated.", "success")
    else:
        flash("The study-session status could not be updated.", "error")

    return _redirect_to_plan(current["plan_id"])


# ---------------------------------------------------------------------------
# Delete a planned study session
# ---------------------------------------------------------------------------

@study_planner_bp.route(
    "/sessions/<int:session_id>/delete",
    methods=["POST"],
)
def delete_session(session_id):
    db = get_db()
    student_id = _student_id()

    current = _get_owned_session(
        db,
        session_id,
        student_id,
    )

    deleted, error = study_planner_service.delete_session(
        db,
        session_id,
        student_id,
    )

    if error:
        flash(error, "error")
    elif deleted:
        flash("Study session deleted successfully.", "success")
    else:
        flash("The study session could not be deleted.", "error")

    return _redirect_to_plan(current["plan_id"])


# ---------------------------------------------------------------------------
# Missed-session recovery
# ---------------------------------------------------------------------------

@study_planner_bp.route(
    "/sessions/<int:session_id>/recovery",
    methods=["GET", "POST"],
)
def recovery(session_id):
    db = get_db()
    student_id = _student_id()

    missed_session = _get_owned_session(
        db,
        session_id,
        student_id,
    )

    if request.method == "POST":
        new_session_id, error = study_planner_service.approve_recovery(
            db,
            session_id,
            student_id,
            request.form.get("selected_start"),
        )

        if error:
            flash(error, "error")
            return _redirect_to_plan(missed_session["plan_id"])

        flash(
            "A recovery study session was added to your plan.",
            "success",
        )
        return _redirect_to_plan(missed_session["plan_id"])

    suggestions, error = study_planner_service.suggest_recovery(
        db,
        session_id,
        student_id,
    )

    if error:
        flash(error, "warning")

    return render_template(
        "study_planner/recovery.html",
        missed_session=missed_session,
        suggestions=suggestions or [],
    )
