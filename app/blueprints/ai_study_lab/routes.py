
from pathlib import Path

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

from app.blueprints.ai_study_lab import ai_study_lab_bp
from app.database.connection import get_db
from app.repositories.ai_study_lab_repository import (
    AIStudyLabRepository,
)
from app.services.ai_study_lab_service import (
    AIStudyLabService,
)


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------

ai_study_lab_repository = AIStudyLabRepository()

ai_study_lab_service = AIStudyLabService(
    ai_study_lab_repository
)


# ---------------------------------------------------------------------------
# Student authorization
# ---------------------------------------------------------------------------

@ai_study_lab_bp.before_request
def require_student_account():
    """Restrict the AI Study Lab to authenticated student accounts."""

    authenticated_user = getattr(g, "current_user", None)

    if authenticated_user is None:
        return redirect(url_for("auth.login"))

    if authenticated_user.role != "STUDENT":
        abort(403)

    if not ai_study_lab_service.has_student_profile(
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


def _upload_directory() -> Path:
    """Return the private storage directory for student study materials."""

    return (
        Path(current_app.instance_path)
        / "ai_study_lab_uploads"
    )


# ---------------------------------------------------------------------------
# AI Study Lab workspace
# ---------------------------------------------------------------------------

@ai_study_lab_bp.route("/", methods=["GET"])
def index():

    uploads = ai_study_lab_service.list_uploads(
        get_db(),
        _student_id(),
    )

    return render_template(
        "ai_study_lab/index.html",
        uploads=uploads,
    )


# ---------------------------------------------------------------------------
# Upload study material
# ---------------------------------------------------------------------------

@ai_study_lab_bp.route(
    "/uploads",
    methods=["POST"],
)
def upload_material():

    uploaded_file = request.files.get("study_file")

    result = ai_study_lab_service.upload_material(
        get_db(),
        student_id=_student_id(),
        uploaded_stream=(
            uploaded_file.stream
            if uploaded_file is not None
            else None
        ),
        original_filename=(
            uploaded_file.filename
            if uploaded_file is not None
            else None
        ),
        title=request.form.get("title"),
        storage_directory=_upload_directory(),
    )

    if result["status"] == "success":
        flash(
            "Study material uploaded and processed successfully.",
            "success",
        )
        return redirect(url_for("ai_study_lab.index"))

    error_messages = {
        "missing_file": "Please choose a PDF or TXT file.",
        "invalid_filename": "The selected filename is invalid.",
        "invalid_extension": "Only PDF and TXT files are supported.",
        "file_read_error": "The uploaded file could not be read.",
        "empty_file": "The selected file is empty.",
        "file_too_large": "The maximum upload size is 10 MB.",
        "title_too_long": "The material title must not exceed 120 characters.",
        "save_error": "The study material could not be saved.",
    }

    message = result.get(
        "message",
        error_messages.get(
            result["status"],
            "The study material could not be processed.",
        ),
    )

    flash(message, "error")

    return redirect(url_for("ai_study_lab.index"))


# ---------------------------------------------------------------------------
# Generate a quiz from an owned upload
# ---------------------------------------------------------------------------

@ai_study_lab_bp.route(
    "/uploads/<int:upload_id>/generate",
    methods=["POST"],
)
def generate_quiz(upload_id):

    result = ai_study_lab_service.generate_quiz(
        get_db(),
        student_id=_student_id(),
        upload_id=upload_id,
        question_count=request.form.get(
            "question_count",
            5,
        ),
    )

    if result["status"] == "not_found":
        abort(404)

    if result["status"] != "success":
        error_messages = {
            "insufficient_text": (
                "This material does not contain enough readable text."
            ),
            "generation_error": (
                "The local AI could not generate a valid quiz. "
                "Check that Ollama is running and try again."
            ),
            "save_error": (
                "The generated quiz could not be saved."
            ),
        }

        flash(
            error_messages.get(
                result["status"],
                "Quiz generation failed.",
            ),
            "error",
        )

        return redirect(url_for("ai_study_lab.index"))

    flash(
        f"Practice quiz generated with "
        f"{result['question_count']} questions.",
        "success",
    )

    return redirect(
        url_for(
            "ai_study_lab.view_quiz",
            ai_output_id=result["ai_output_id"],
        )
    )


# ---------------------------------------------------------------------------
# View a generated quiz
# ---------------------------------------------------------------------------

@ai_study_lab_bp.route(
    "/quizzes/<int:ai_output_id>",
    methods=["GET"],
)
def view_quiz(ai_output_id):

    quiz_data = ai_study_lab_service.get_quiz_for_student(
        get_db(),
        ai_output_id,
        _student_id(),
    )

    if quiz_data is None:
        abort(404)

    return render_template(
        "ai_study_lab/quiz.html",
        quiz=quiz_data["quiz"],
        questions=quiz_data["questions"],
    )


# ---------------------------------------------------------------------------
# Start a quiz attempt
# ---------------------------------------------------------------------------

@ai_study_lab_bp.route(
    "/quizzes/<int:ai_output_id>/start",
    methods=["POST"],
)
def start_attempt(ai_output_id):

    result = ai_study_lab_service.start_attempt(
        get_db(),
        student_id=_student_id(),
        ai_output_id=ai_output_id,
    )

    if result["status"] != "success":
        abort(404)

    return redirect(
        url_for(
            "ai_study_lab.take_quiz",
            attempt_id=result["attempt_id"],
        )
    )


# ---------------------------------------------------------------------------
# Take an active quiz attempt
# ---------------------------------------------------------------------------

@ai_study_lab_bp.route(
    "/attempts/<int:attempt_id>",
    methods=["GET"],
)
def take_quiz(attempt_id):

    attempt_data = ai_study_lab_service.get_active_attempt(
        get_db(),
        attempt_id,
        _student_id(),
    )

    if attempt_data is None:
        abort(404)

    return render_template(
        "ai_study_lab/take_quiz.html",
        attempt=attempt_data["attempt"],
        quiz=attempt_data["quiz"]["quiz"],
        questions=attempt_data["quiz"]["questions"],
    )


# ---------------------------------------------------------------------------
# Submit quiz answers
# ---------------------------------------------------------------------------

@ai_study_lab_bp.route(
    "/attempts/<int:attempt_id>/submit",
    methods=["POST"],
)
def submit_attempt(attempt_id):

    submitted_answers = {}

    for key, value in request.form.items():
        if key.startswith("answer_"):
            question_id = key[len("answer_"):]
            submitted_answers[question_id] = value

    result = ai_study_lab_service.submit_attempt(
        get_db(),
        attempt_id=attempt_id,
        student_id=_student_id(),
        submitted_answers=submitted_answers,
    )

    if result["status"] == "not_found":
        abort(404)

    if result["status"] != "success":
        error_messages = {
            "already_submitted": (
                "This quiz attempt has already been submitted."
            ),
            "empty_quiz": "This quiz has no questions.",
            "incomplete_answers": (
                "Please answer every question before submitting."
            ),
            "invalid_answer": (
                "One or more selected answers are invalid."
            ),
            "save_error": (
                "Your answers could not be saved. Please try again."
            ),
        }

        flash(
            error_messages.get(
                result["status"],
                "The quiz could not be submitted.",
            ),
            "error",
        )

        return redirect(
            url_for(
                "ai_study_lab.take_quiz",
                attempt_id=attempt_id,
            )
        )

    flash(
        "Your practice quiz has been submitted successfully.",
        "success",
    )

    return redirect(
        url_for(
            "ai_study_lab.attempt_result",
            attempt_id=attempt_id,
        )
    )


# ---------------------------------------------------------------------------
# View submitted attempt result
# ---------------------------------------------------------------------------

@ai_study_lab_bp.route(
    "/attempts/<int:attempt_id>/result",
    methods=["GET"],
)
def attempt_result(attempt_id):

    result = ai_study_lab_service.get_attempt_result(
        get_db(),
        attempt_id,
        _student_id(),
    )

    if result is None:
        abort(404)

    return render_template(
        "ai_study_lab/result.html",
        attempt=result["attempt"],
        questions=result["questions"],
    )
