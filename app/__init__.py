"""CekLabel Flask application factory."""

from __future__ import annotations

import os
from datetime import datetime

from flask import Flask, jsonify, render_template, request
from flask_cors import CORS
from werkzeug.exceptions import HTTPException

from app.config import config_by_name
from app.extensions import (
    bcrypt,
    csrf,
    db,
    init_celery,
    limiter,
    login_manager,
    migrate,
)
from app.utils.logging import configure_logging
from app.utils.responses import api_error


def create_app(config_name: str | None = None) -> Flask:
    """Buat dan konfigurasi aplikasi Flask.

    Parameters
    ----------
    config_name:
        ``development`` (default), ``test``/``testing``, atau ``production``.
        Bila None, dibaca dari environment variable ``FLASK_ENV``.
    """
    config_name = config_name or os.getenv("FLASK_ENV", "development")
    app = Flask(__name__, instance_relative_config=True, static_folder="static")
    app.config.from_object(config_by_name.get(config_name, config_by_name["default"]))

    # Pastikan folder privat (upload, instance) tersedia.
    for folder in (app.instance_path, app.config["UPLOAD_FOLDER"]):
        os.makedirs(folder, exist_ok=True)

    # --- Ekstensi ---
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    if bcrypt is not None:
        bcrypt.init_app(app)
    configure_logging(app)

    try:
        limiter.init_app(app)
        if hasattr(limiter, "enabled"):
            limiter.enabled = app.config.get("RATELIMIT_ENABLED", False)
    except Exception:  # pragma: no cover - jangan gagalkan startup
        app.logger.warning("Rate limiter tidak aktif", exc_info=True)

    CORS(
        app,
        resources={r"/api/*": {"origins": os.getenv("CORS_ORIGINS", "*").split(",")}},
        supports_credentials=True,
    )
    init_celery(app)

    # --- Blueprint ---
    from app.blueprints.auth import auth_bp
    from app.blueprints.chat import bp as chat_bp
    from app.blueprints.compare import bp as compare_bp
    from app.blueprints.dashboard import bp as dashboard_bp
    from app.blueprints.main import main_bp
    from app.blueprints.profile import bp as profile_bp
    from app.blueprints.scan import scan_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(profile_bp)
    app.register_blueprint(scan_bp)
    app.register_blueprint(compare_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(dashboard_bp)

    from app.blueprints.api import bp as api_bp

    app.register_blueprint(api_bp)  # prefix sudah didefinisikan di blueprint

    # --- Context & filter template ---
    @app.context_processor
    def inject_globals():
        return {
            "disclaimer": app.config["DISCLAIMER"],
            "current_year": datetime.now().year,
        }

    @app.template_filter("datetime_id")
    def datetime_id(value, format="%d %b %Y, %H:%M"):
        if not value:
            return "-"
        if isinstance(value, str):
            return value
        return value.strftime(format)

    @app.template_filter("num")
    def num(value, digits=1):
        if value is None:
            return "-"
        try:
            return f"{float(value):.{digits}f}".rstrip("0").rstrip(".")
        except (TypeError, ValueError):
            return str(value)

    # --- Error handler ---
    @app.errorhandler(404)
    def not_found(error):
        if request.path.startswith("/api/"):
            return api_error("NOT_FOUND", "Resource tidak ditemukan", status=404)
        return render_template("errors/404.html"), 404

    @app.errorhandler(403)
    def forbidden(error):
        if request.path.startswith("/api/"):
            return api_error("FORBIDDEN", "Akses ditolak", status=403)
        return render_template("errors/403.html"), 403

    @app.errorhandler(405)
    def method_not_allowed(error):
        if request.path.startswith("/api/"):
            return api_error("METHOD_NOT_ALLOWED", "Metode tidak diizinkan", status=405)
        return render_template("errors/404.html"), 405

    @app.errorhandler(413)
    def payload_too_large(error):
        if request.path.startswith("/api/"):
            return api_error(
                "FILE_TOO_LARGE", "Ukuran unggahan melebihi batas", status=413
            )
        return render_template("errors/413.html"), 413

    @app.errorhandler(HTTPException)
    def handle_http_exception(error: HTTPException):
        if request.path.startswith("/api/"):
            return api_error(
                error.name.upper().replace(" ", "_"), error.description, status=error.code or 500
            )
        return error

    @app.errorhandler(Exception)
    def internal_error(error):
        app.logger.exception("Error tidak tertangani: %s", error)
        if request.path.startswith("/api/"):
            return api_error("INTERNAL_ERROR", "Terjadi kesalahan internal", status=500)
        return render_template("errors/500.html"), 500

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    # --- CLI ---
    @app.cli.command("init-db")
    def init_db_command():
        """Buat seluruh tabel database (untuk demo/pengembangan)."""
        db.create_all()
        print("Database berhasil diinisialisasi.")

    @app.cli.command("seed-demo")
    def seed_demo_command():
        """Isi data demo: kamus bahan, produk contoh, dan metrik evaluasi."""
        from app.utils.seed import seed_demo_data

        seed_demo_data()
        print("Data demo berhasil ditambahkan.")

    return app
