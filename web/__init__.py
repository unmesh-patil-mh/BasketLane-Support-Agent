"""Flask web demonstration package for Basket Lane — Support Desk."""
from __future__ import annotations

import os
import secrets
from pathlib import Path

from flask import Flask

from web.routes import bp


def create_app(data_dir: Path | None = None, approval_timeout: float = 60.0) -> Flask:
    """Create and configure the Flask demonstration application."""
    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )
    app.secret_key = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
    app.config["DATA_DIR"] = Path(data_dir) if data_dir else Path(__file__).resolve().parents[1] / "data"
    app.config["APPROVAL_TIMEOUT"] = approval_timeout
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

    app.register_blueprint(bp)
    return app
