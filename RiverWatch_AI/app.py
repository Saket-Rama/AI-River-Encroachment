"""Flask application factory for RiverWatch AI."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    _app_dir = Path(__file__).resolve().parent
    _venv_py = _app_dir / ".venv" / "Scripts" / "python.exe"
    if not _venv_py.exists():
        _venv_py = _app_dir / ".venv" / "bin" / "python"
    if (
        _venv_py.exists()
        and Path(sys.executable).resolve() != _venv_py.resolve()
        and os.environ.get("RIVERWATCH_VENV_REEXEC") != "1"
    ):
        _env = os.environ.copy()
        _env["RIVERWATCH_VENV_REEXEC"] = "1"
        raise SystemExit(
            subprocess.call(
                [str(_venv_py), str(Path(__file__).resolve()), *sys.argv[1:]],
                cwd=str(_app_dir),
                env=_env,
            )
        )
    os.chdir(_app_dir)

from flask import Flask, g, jsonify, render_template, request
from flask_wtf.csrf import CSRFError

from config import Config
from extensions import csrf, limiter
from routes.admin_api import admin_api_bp
from routes.analysis_api import analysis_api_bp
from routes.auth_api import auth_api_bp
from routes.contact_api import contact_api_bp
from routes.pages import pages_bp
from services.auth_service import load_logged_in_user
from services.db import check_database_health
from utils.geospatial import RASTERIO_AVAILABLE
from utils.segmentation import check_tensorflow_runtime


def create_app(config_object: type[Config] = Config) -> Flask:
    """Create and configure the RiverWatch AI Flask application."""
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config.from_object(config_object)

    # Ensure required local storage directories exist
    for folder_key in ("UPLOAD_FOLDER", "OUTPUT_FOLDER", "DATA_FOLDER"):
        Path(app.config[folder_key]).mkdir(parents=True, exist_ok=True)

    csrf.init_app(app)
    limiter.init_app(app)

    app.before_request(load_logged_in_user)

    @app.context_processor
    def inject_globals():
        return {"current_user": g.get("current_user")}

    # Register modular Blueprints
    app.register_blueprint(pages_bp)
    app.register_blueprint(auth_api_bp)
    app.register_blueprint(analysis_api_bp)
    app.register_blueprint(admin_api_bp)
    app.register_blueprint(contact_api_bp)

    @app.get("/api/health")
    def health():
        db_ok, db_msg = check_database_health(app.config)
        model_exists = Path(app.config["MODEL_PATH"]).exists()
        tf_ok, _ = check_tensorflow_runtime() if model_exists else (False, None)
        status_code = 200 if db_ok else 503
        return (
            jsonify(
                {
                    "status": "ok" if db_ok else "degraded",
                    "database": {"connected": db_ok, "detail": db_msg},
                    "unet_model": {
                        "available": model_exists and tf_ok,
                        "file_present": model_exists,
                        "path": app.config["MODEL_PATH"],
                    },
                    "runtimes": {
                        "tensorflow_available": tf_ok,
                        "rasterio_available": RASTERIO_AVAILABLE,
                    },
                }
            ),
            status_code,
        )

    @app.errorhandler(CSRFError)
    def handle_csrf_error(err: CSRFError):
        if request.path.startswith("/api/"):
            return jsonify({"error": f"Security token invalid or expired: {err.description}"}), 400
        return render_template("login.html", active_page="login", next_url="/analysis"), 400

    @app.errorhandler(413)
    def handle_too_large(_err):
        return jsonify({"error": "Uploaded satellite file exceeds the maximum allowed size."}), 413

    @app.errorhandler(429)
    def handle_rate_limit(_err):
        return jsonify({"error": "Too many requests. Please wait before retrying."}), 429

    return app


app = create_app()

if __name__ == "__main__":
    print("RiverWatch AI running at http://127.0.0.1:5000", flush=True)
    app.run(host="127.0.0.1", port=5000, debug=False)
