
from flask import Blueprint, redirect, session, url_for


main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def home():

    # Visitors who are not authenticated go directly to Login.
    if not session.get("user_id"):
        return redirect(url_for("auth.login"))

    role = str(
        session.get("role", "")
    ).strip().upper()

    # Administrator goes directly to the Admin Dashboard.
    if role == "ADMIN":
        return redirect(url_for("admin.dashboard"))

    # Students go directly to the Student Dashboard.
    # TA and INSTRUCTOR accounts are handled by the existing
    # dashboard role-protection mechanism.
    if role in {"STUDENT", "TA", "INSTRUCTOR"}:
        return redirect(url_for("auth.dashboard"))

    # Unknown or unsupported sessions are cleared.
    session.clear()

    return redirect(url_for("auth.login"))
