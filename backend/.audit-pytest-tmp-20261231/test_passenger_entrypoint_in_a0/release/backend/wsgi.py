"""Public Flask application loaded by the cPanel Python selector."""

import sys
from pathlib import Path

from pydantic_settings import SettingsError
from sqlalchemy.exc import ArgumentError

# Setup Python App can also load this startup file directly by filename.
backend_dir = str(Path(__file__).resolve().parent)
if sys.path[:1] != [backend_dir]:
    sys.path.insert(0, backend_dir)

from app import create_app
from app.core.config import Settings

try:
    application = create_app(Settings(app_env="production"))
except (SettingsError, ValueError, ArgumentError):
    # Passenger logs import failures. Parser errors can contain DATABASE_URL.
    raise RuntimeError(
        "Invalid production configuration. Check DATABASE_URL, CORS_ORIGINS and ADMIN_CORS_ORIGINS "
        "in the cPanel application environment or the private backend/.env file."
    ) from None
