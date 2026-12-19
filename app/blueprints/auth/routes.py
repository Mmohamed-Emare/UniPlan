
import sqlite3

from flask import (
    Blueprint,
    abort,
    current_app,
    render_template,
    request,
    session,
    g,
    redirect,
    url_for
)

from app.database.connection import get_db
from app.blueprints.auth.forms import validate_registration_data
from app.repositories.user_repository import UserRepository

from app.repositories.dashboard_repository import DashboardRepository
from app.services.dashboard_service import DashboardService

from app.repositories.profile_repository import ProfileRepository
from app.services.profile_service import (
    DuplicateProfileEmailError,
    ProfileService,
    ProfileValidationError,
)
from app.services.auth_service import (
    AuthService,
    DuplicateEmailError,
    DuplicateStudentNumberError,
)


auth_bp = Blueprint("auth", __name__)

user_repository = UserRepository()
auth_service = AuthService(user_repository)
profile_repository = ProfileRepository()
profile_service = ProfileService(profile_repository)
dashboard_repository = DashboardRepository()
dashboard_service = DashboardService(dashboard_repository)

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


def _get_active_session_user():
    """
    Return the user validated by the application-level request hook.

    AuthService and UserRepository handle account retrieval
    and active-status validation.
    """

    return getattr(g, "current_user", None)



@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        db = get_db()
        user = auth_service.authenticate(db, email, password)

        if user is None:
            return render_template(
                "login.html",
                error="Invalid email or password."
            ), 401

        role = user.role

        if role not in SUPPORTED_ROLES:
            return render_template(
                "login.html",
                error=(
                    "This account has an unsupported role. "
                    "Please contact the administrator."
                )
            ), 403

        session.clear()
        session["user_id"] = user.user_id
        session["full_name"] = user.full_name
        session["role"] = role

        response = _redirect_to_role_dashboard(role)

        if response is not None:
            return response

        session.clear()
        return _workspace_not_configured(role)

    return render_template("login.html")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        error = validate_registration_data(request.form)

        if error:
            return render_template(
                "register.html",
                error=error
            ), 400

        try:
            academic_level = int(
                request.form["academic_level"]
            )

            auth_service.register_student(
                get_db(),
                full_name=request.form["full_name"],
                email=request.form["email"],
                password=request.form["password"],
                student_number=request.form["student_number"],
                program=request.form["program"],
                academic_level=academic_level,
            )

        except DuplicateEmailError:
            return render_template(
                "register.html",
                error="This email is already registered."
            ), 409

        except DuplicateStudentNumberError:
            return render_template(
                "register.html",
                error="This student number is already registered."
            ), 409

        except sqlite3.IntegrityError:
            return render_template(
                "register.html",
                error=(
                    "Could not create the account. "
                    "Please check your information."
                )
            ), 409

        except (TypeError, ValueError):
            return render_template(
                "register.html",
                error="Please enter valid registration information."
            ), 400

        return render_template(
            "register.html",
            success="Your account has been created successfully!"
        ), 201

    return render_template("register.html")


@auth_bp.route("/dashboard")
def dashboard():
    """Render the authenticated student's dashboard."""

    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    db = get_db()

    authenticated_user = _get_active_session_user()

    if authenticated_user is None:
        return redirect(url_for("auth.login"))

    role = authenticated_user.role

    if role != "STUDENT":
        response = _redirect_to_role_dashboard(role)

        if response is not None:
            return response

        return _workspace_not_configured(role)

    student_id = authenticated_user.user_id

    dashboard_data = dashboard_service.build_dashboard(
        db,
        student_id,
    )

    if dashboard_data is None:
        session.clear()
        return redirect(url_for("auth.login"))

    return render_template(
        "dashboard.html",
        full_name=dashboard_data.profile["full_name"],
        role=dashboard_data.profile["role"],
        student_profile=dashboard_data.profile,
        current_semester=dashboard_data.current_semester,
        active_timetable=dashboard_data.active_timetable,
        dashboard_stats=dashboard_data.dashboard_stats,
        task_counts=dashboard_data.task_counts,
        recent_tasks=dashboard_data.recent_tasks,
        courses=dashboard_data.courses,
        weekly_schedule=dashboard_data.weekly_schedule,
        upcoming_assignments=dashboard_data.upcoming_assignments,
    )


@auth_bp.route("/profile", methods=["GET", "POST"])
def profile():
    """View and update the authenticated student's personal profile."""

    if session.get("user_id") is None:
        return redirect(url_for("auth.login"))

    db = get_db()
    authenticated_user = _get_active_session_user()

    if authenticated_user is None:
        return redirect(url_for("auth.login"))

    if authenticated_user.role != "STUDENT":
        abort(403)

    student_id = authenticated_user.user_id

    profile_record = profile_service.get_student_profile(
        db,
        student_id,
    )

    if profile_record is None:
        session.clear()
        return redirect(url_for("auth.login"))

    study_settings = profile_service.get_study_settings(db, student_id)
    course_profiles = profile_service.get_course_profiles(db, student_id)

    if request.method == "POST":
        form_values = {
            "full_name": request.form.get("full_name", "").strip(),
            "email": request.form.get("email", "").strip().lower(),
            "program": request.form.get("program", "").strip(),
            "academic_level": request.form.get(
                "academic_level", ""
            ).strip(),
        }

        study_form_values = {
            "preferred_study_start": request.form.get("preferred_study_start", "").strip(),
            "preferred_study_end": request.form.get("preferred_study_end", "").strip(),
            "preferred_session_minutes": request.form.get("preferred_session_minutes", ""),
            "preferred_break_minutes": request.form.get("preferred_break_minutes", ""),
            "max_daily_study_minutes": request.form.get("max_daily_study_minutes", ""),
            "reminders_enabled": 1 if request.form.get("reminders_enabled") else 0,
            "available_days": request.form.getlist("available_days"),
            "availability_start": request.form.get("availability_start", "").strip(),
            "availability_end": request.form.get("availability_end", "").strip(),
        }

        study_settings["preferences"].update({
            key: study_form_values[key]
            for key in (
                "preferred_study_start",
                "preferred_study_end",
                "preferred_session_minutes",
                "preferred_break_minutes",
                "max_daily_study_minutes",
                "reminders_enabled",
            )
        })
        study_settings["available_days"] = [
            int(day) for day in study_form_values["available_days"]
            if day.isdigit()
        ]
        study_settings["availability_start"] = study_form_values["availability_start"]
        study_settings["availability_end"] = study_form_values["availability_end"]

        try:
            updated_profile = profile_service.update_student_profile(
                db,
                user_id=student_id,
                full_name=form_values["full_name"],
                email=form_values["email"],
                program=form_values["program"],
                academic_level=form_values["academic_level"],
            )

            profile_service.save_study_settings(
                db,
                student_id,
                values={
                    key: study_form_values[key]
                    for key in (
                        "preferred_study_start",
                        "preferred_study_end",
                        "preferred_session_minutes",
                        "preferred_break_minutes",
                        "max_daily_study_minutes",
                        "reminders_enabled",
                    )
                },
                available_days=study_form_values["available_days"],
                availability_start=study_form_values["availability_start"],
                availability_end=study_form_values["availability_end"],
            )

            profile_service.save_course_profiles(
                db, student_id, request.form
            )

        except ProfileValidationError as exc:
            return render_template(
                "profile.html",
                student_profile=profile_record,
                study_settings=study_settings,
                course_profiles=course_profiles,
                form_values=form_values,
                error=str(exc),
                updated=False,
            ), 400

        except DuplicateProfileEmailError:
            return render_template(
                "profile.html",
                student_profile=profile_record,
                study_settings=study_settings,
                course_profiles=course_profiles,
                form_values=form_values,
                error=(
                    "That email address is already used "
                    "by another account."
                ),
                updated=False,
            ), 400

        except sqlite3.IntegrityError:
            return render_template(
                "profile.html",
                student_profile=profile_record,
                study_settings=study_settings,
                course_profiles=course_profiles,
                form_values=form_values,
                error=(
                    "The profile could not be saved. Check that "
                    "the email address is not already in use."
                ),
                updated=False,
            ), 409

        except sqlite3.Error:
            current_app.logger.exception(
                "Failed to update student profile for user_id=%s",
                student_id,
            )
            return render_template(
                "profile.html",
                student_profile=profile_record,
                study_settings=study_settings,
                course_profiles=course_profiles,
                form_values=form_values,
                error=(
                    "A database error prevented your profile "
                    "from being saved. Your previous information "
                    "was kept."
                ),
                updated=False,
            ), 500

        session["full_name"] = updated_profile["full_name"]

        return redirect(url_for("auth.profile", updated=1))

    form_values = {
        "full_name": profile_record.full_name,
        "email": profile_record.email,
        "program": profile_record.program,
        "academic_level": str(profile_record.academic_level),
    }

    return render_template(
        "profile.html",
        student_profile=profile_record,
        study_settings=study_settings,
        course_profiles=course_profiles,
        form_values=form_values,
        error=None,
        updated=request.args.get("updated") == "1",
    )


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
