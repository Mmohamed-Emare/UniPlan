from flask import (
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)

from app.blueprints.ai_study_lab import ai_study_lab_bp
from app.database.connection import get_db
from app.repositories.ai_study_lab_repository import AIStudyLabRepository
from app.services.ai_study_lab_service import (
    AIStudyLabError,
    AIStudyLabService,
)


ai_study_lab_repository = AIStudyLabRepository()
ai_study_lab_service = AIStudyLabService(
    ai_study_lab_repository,
    current_app.instance_path if current_app else "instance/ai_study_lab",
)


@ai_study_lab_bp.before_request
def require_student_account():
    authenticated_user = getattr(g, "current_user", None)
    if authenticated_user is None:
        return redirect(url_for("auth.login"))
    if authenticated_user.role != "STUDENT":
        abort(403)
    if not ai_study_lab_repository.has_student_profile(
        get_db(), authenticated_user.user_id
    ):
        abort(403)


def _student_id():
    return g.current_user.user_id


@ai_study_lab_bp.route("/", methods=["GET"])
def index():
    uploads = ai_study_lab_service.list_uploads(get_db(), _student_id())
    return render_template("ai_study_lab/index.html", uploads=uploads)


@ai_study_lab_bp.route("/upload", methods=["POST"])
def upload():
    try:
        upload_id = ai_study_lab_service.upload_material(
            get_db(),
            _student_id(),
            request.files.get("study_file"),
            request.form.get("title", ""),
        )
    except AIStudyLabError as exc:
        flash(str(exc), "error")
        return redirect(url_for("ai_study_lab.index"))

    flash("Study material uploaded and text extracted successfully.", "success")
    return redirect(url_for("ai_study_lab.material_detail", upload_id=upload_id))


@ai_study_lab_bp.route("/materials/<int:upload_id>", methods=["GET"])
def material_detail(upload_id):
    db = get_db()
    material = ai_study_lab_service.get_owned_upload(
        db, upload_id, _student_id()
    )
    if material is None:
        abort(404)

    quiz = ai_study_lab_service.get_latest_quiz(
        db, upload_id, _student_id()
    )
    attempts = (
        ai_study_lab_service.list_attempts(
            db, quiz["ai_output_id"], _student_id()
        )
        if quiz else []
    )
    return render_template(
        "ai_study_lab/material.html",
        material=material,
        quiz=quiz,
        attempts=attempts,
    )


@ai_study_lab_bp.route("/materials/<int:upload_id>/generate", methods=["POST"])
def generate_quiz(upload_id):
    try:
        quiz_id, error = ai_study_lab_service.generate_quiz(
            get_db(), upload_id, _student_id()
        )
    except AIStudyLabError as exc:
        flash(str(exc), "error")
        return redirect(url_for("ai_study_lab.material_detail", upload_id=upload_id))

    if error:
        abort(404)
    flash("Your practice quiz is ready.", "success")
    return redirect(url_for("ai_study_lab.take_quiz", quiz_id=quiz_id))


@ai_study_lab_bp.route("/quizzes/<int:quiz_id>", methods=["GET"])
def take_quiz(quiz_id):
    quiz = ai_study_lab_service.get_quiz(
        get_db(), quiz_id, _student_id()
    )
    if quiz is None:
        abort(404)
    return render_template("ai_study_lab/quiz.html", quiz=quiz)


@ai_study_lab_bp.route("/quizzes/<int:quiz_id>/submit", methods=["POST"])
def submit_quiz(quiz_id):
    attempt_id, error = ai_study_lab_service.submit_quiz(
        get_db(), quiz_id, _student_id(), request.form
    )
    if error:
        abort(404)
    return redirect(url_for("ai_study_lab.attempt_result", attempt_id=attempt_id))


@ai_study_lab_bp.route("/attempts/<int:attempt_id>", methods=["GET"])
def attempt_result(attempt_id):
    attempt = ai_study_lab_service.get_attempt(
        get_db(), attempt_id, _student_id()
    )
    if attempt is None:
        abort(404)
    return render_template("ai_study_lab/result.html", attempt=attempt)
