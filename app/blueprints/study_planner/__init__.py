from flask import Blueprint

study_planner_bp = Blueprint(
    "study_planner",
    __name__,
    url_prefix="/study-planner",
)

from app.blueprints.study_planner import routes
