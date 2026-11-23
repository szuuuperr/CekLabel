"""Ekstensi Flask yang dipakai bersama oleh seluruh blueprint.

Semua ekstensi dibuat di sini tanpa aplikasi (pattern ``init_app``) supaya
dapat dipakai dari app factory dan dari test dengan konfigurasi berbeda.
"""

from __future__ import annotations

from flask_login import LoginManager
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from werkzeug.exceptions import HTTPException

db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()
csrf = CSRFProtect()

# Flask-Bcrypt opsional: bcrypt langsung dipakai di model dengan fallback werkzeug.
try:  # pragma: no cover - tergantung environment
    from flask_bcrypt import Bcrypt

    bcrypt = Bcrypt()
except ImportError:  # pragma: no cover
    bcrypt = None

# Celery opsional. Tanpa Celery, pipeline dijalankan synchronous/eager.
try:  # pragma: no cover - tergantung environment
    from celery import Celery, Task

    celery = Celery("ceklabel")

    class FlaskTask(Task):
        """Task Celery yang berjalan di dalam application context Flask."""

        def __call__(self, *args, **kwargs):
            from flask import has_app_context

            if has_app_context():
                return self.run(*args, **kwargs)
            from app import create_app

            with create_app().app_context():
                return self.run(*args, **kwargs)

    def init_celery(app):
        # Flask config memakai prefix CELERY_; Celery CLI mengharapkan nama tanpa
        # prefix (broker_url, task_always_eager, ...).
        celery.conf.update(
            {
                key[len("CELERY_") :].lower(): value
                for key, value in app.config.items()
                if key.startswith("CELERY_")
            }
        )
        celery.autodiscover_tasks(["app.tasks"])
        celery.Task = FlaskTask
        app.extensions["celery"] = celery
        return celery

except ImportError:  # pragma: no cover
    celery = None
    FlaskTask = object

    def init_celery(app):  # noqa: ANN001
        app.extensions["celery"] = None
        return None

# Flask-Limiter opsional.
try:  # pragma: no cover - tergantung environment
    from flask_limiter import Limiter
    from flask_limiter.util import get_remote_address

    limiter = Limiter(
        key_func=get_remote_address,
        default_limits=[],
        storage_uri="memory://",
    )
except ImportError:  # pragma: no cover
    limiter = None

    def get_remote_address():  # noqa: ANN202
        return "127.0.0.1"


login_manager.login_view = "auth.login"
login_manager.login_message = "Silakan masuk terlebih dahulu untuk mengakses halaman ini."
login_manager.login_message_category = "warning"
login_manager.session_protection = "basic"


@login_manager.user_loader
def load_user(user_id: str):
    from app.models import User

    return db.session.get(User, int(user_id)) if user_id.isdigit() else None


@login_manager.unauthorized_handler
def unauthorized():
    from flask import flash, redirect, request, url_for

    if request.path.startswith("/api/"):
        from app.utils.responses import api_error

        return api_error("UNAUTHORIZED", "Autentikasi diperlukan", status=401)

    flash(login_manager.login_message, login_manager.login_message_category)
    return redirect(url_for(login_manager.login_view, next=request.full_path.rstrip("?")))


def configure_limiter(app):
    """Aktifkan rate limiting hanya bila paket dan konfigurasi mengizinkan."""
    if limiter is None:
        return
    if hasattr(limiter, "enabled"):
        limiter.enabled = app.config.get("RATELIMIT_ENABLED", False)
    try:
        limiter.init_app(app)
    except Exception:  # pragma: no cover - jangan gagalkan startup karena limiter
        app.logger.warning("Rate limiting tidak dapat diinisialisasi", exc_info=True)
