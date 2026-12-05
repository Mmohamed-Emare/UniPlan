from flask import Blueprint

assignments_bp = Blueprint(
    "assignments",
    __name__
)

from app.blueprints.assignments import routes