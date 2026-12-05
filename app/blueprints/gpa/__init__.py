from flask import Blueprint


gpa_bp = Blueprint(
    "gpa",
    __name__,
    url_prefix="/gpa"
)


from app.blueprints.gpa import routes
