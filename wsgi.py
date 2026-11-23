"""WSGI entrypoint untuk Gunicorn dan Celery CLI.

Contoh::

    flask --app wsgi run
    gunicorn -w 4 -b 0.0.0.0:5000 wsgi:app
    celery -A wsgi.celery worker --loglevel=info
"""

from __future__ import annotations

import os

from app import create_app
from app.extensions import celery

app = create_app(os.getenv("FLASK_ENV", "development"))

# Pastikan ``celery -A wsgi.celery`` memakai instance yang sama dengan Flask app.
if celery is not None:
    celery.set_default()
    celery.conf.update(
        {
            key[len("CELERY_") :].lower(): value
            for key, value in app.config.items()
            if key.startswith("CELERY_")
        }
    )
    celery.autodiscover_tasks(["app.tasks"])

__all__ = ["app", "celery"]
