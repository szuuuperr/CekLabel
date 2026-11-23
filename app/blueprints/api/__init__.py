"""
Blueprint API v1 - REST API untuk integrasi eksternal dan komunikasi AJAX internal.
Semua endpoint berada di bawah prefix /api/v1.
"""

from flask import Blueprint

# Buat blueprint API dengan prefix URL /api/v1
bp = Blueprint("api", __name__, url_prefix="/api/v1")

from app.blueprints.api import routes  # noqa: E402, F401
