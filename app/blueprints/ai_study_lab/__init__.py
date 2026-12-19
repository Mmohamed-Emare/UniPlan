
from flask import Blueprint

ai_study_lab_bp = Blueprint(
    "ai_study_lab",
    __name__,
    url_prefix="/ai-study-lab",
)

from app.blueprints.ai_study_lab import routes
