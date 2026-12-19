
import secrets

from flask import (
    Flask,
    abort,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)


SERVER_RUN_ID = secrets.token_urlsafe(32)


def create_app():
    app = Flask(__name__)

    app.config.from_object("app.config.Config")
    app.config["SERVER_RUN_ID"] = SERVER_RUN_ID

    # Initialize CSRF Protection.
    from app.extensions import csrf
    csrf.init_app(app)

    # Register Blueprints.
    from app.blueprints.main import main_bp
    from app.blueprints.auth import auth_bp
    from app.blueprints.courses import courses_bp
    from app.blueprints.timetable import timetable_bp
    from app.blueprints.gpa import gpa_bp
    from app.blueprints.admin import admin_bp
    from app.blueprints.assignments import assignments_bp
    from app.blueprints.tasks import tasks_bp
    from app.blueprints.study_planner import study_planner_bp
    from app.blueprints.notifications import notifications_bp
    from app.blueprints.ai_study_lab import ai_study_lab_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(courses_bp)
    app.register_blueprint(timetable_bp)
    app.register_blueprint(gpa_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(assignments_bp)
    app.register_blueprint(tasks_bp)
    app.register_blueprint(study_planner_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(ai_study_lab_bp)

    # Configure role-aware dashboard routing.
    role_dashboard_endpoints = dict(
        app.config.get("ROLE_DASHBOARD_ENDPOINTS", {})
    )

    role_dashboard_endpoints["ADMIN"] = "admin.dashboard"
    role_dashboard_endpoints["TA"] = "assignments.staff_dashboard"
    role_dashboard_endpoints["INSTRUCTOR"] = "assignments.staff_dashboard"

    app.config["ROLE_DASHBOARD_ENDPOINTS"] = role_dashboard_endpoints

    # --------------------------------------------------------
    # INVALIDATE SESSIONS FROM PREVIOUS SERVER RUNS
    # --------------------------------------------------------

    @app.before_request
    def invalidate_previous_server_sessions():

        user_id = session.get("user_id")

        if user_id is None:
            return None

        session_run_id = session.get("server_run_id")

        if session_run_id != app.config["SERVER_RUN_ID"]:
            session.clear()

        return None

    # Shared authentication service for request-level validation.
    from app.repositories.user_repository import UserRepository
    from app.services.auth_service import AuthService

    session_auth_service = AuthService(UserRepository())

    # --------------------------------------------------------
    # REVALIDATE AUTHENTICATED ACCOUNTS ON EVERY REQUEST
    # --------------------------------------------------------

    @app.before_request
    def refresh_authenticated_account():

        # Keep the validated user available during this request.
        g.current_user = None

        user_id = session.get("user_id")

        if user_id is None:
            return None

        from app.database.connection import get_db

        user = session_auth_service.get_active_user(
            get_db(),
            user_id,
        )

        supported_roles = {
            "STUDENT",
            "TA",
            "INSTRUCTOR",
            "ADMIN",
        }

        if user is None or user.role not in supported_roles:
            session.clear()
            return None

        # Refresh session information using database values.
        session["user_id"] = user.user_id
        session["full_name"] = user.full_name
        session["role"] = user.role

        g.current_user = user

        return None

    # --------------------------------------------------------
    # ATTACH CURRENT SERVER RUN ID TO AUTHENTICATED SESSIONS
    # --------------------------------------------------------

    @app.after_request
    def attach_server_run_id(response):

        if session.get("user_id") is not None:
            session["server_run_id"] = app.config["SERVER_RUN_ID"]

        return response

    # --------------------------------------------------------
    # ROLE-AWARE STUDENT DASHBOARD PROTECTION
    # --------------------------------------------------------

    @app.before_request
    def enforce_dashboard_role():

        if request.endpoint != "auth.dashboard":
            return None

        role = str(session.get("role", "")).strip().upper()

        if role == "ADMIN":
            return redirect(url_for("admin.dashboard"))

        if role in {"TA", "INSTRUCTOR"}:
            return redirect(url_for("assignments.staff_dashboard"))

        return None

    # Register Database Connection Cleanup.
    from app.database.connection import close_db
    app.teardown_appcontext(close_db)

    return app
