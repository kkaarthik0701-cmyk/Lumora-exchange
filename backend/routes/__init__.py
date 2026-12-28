"""Register all API blueprints."""

from routes.admin import admin_bp
from routes.agreements import agreements_bp
from routes.ai import ai_bp
from routes.auth import auth_bp
from routes.balance import balance_bp
from routes.feedback import feedback_bp
from routes.matches import matches_bp
from routes.notifications import notifications_bp
from routes.profile import profile_bp
from routes.skills import skills_bp
from routes.workspace import workspace_bp

ALL_BLUEPRINTS = [
    auth_bp,
    skills_bp,
    profile_bp,
    matches_bp,
    agreements_bp,
    workspace_bp,
    balance_bp,
    ai_bp,
    notifications_bp,
    feedback_bp,
    admin_bp,
]
