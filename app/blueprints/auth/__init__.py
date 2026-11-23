# app/blueprints/auth/__init__.py
# Blueprint untuk autentikasi pengguna (register, login, logout)

from flask import Blueprint

# Buat blueprint 'auth' dengan prefix URL /auth
auth_bp = Blueprint(
    "auth",
    __name__,
    url_prefix="/auth",
    template_folder="../../templates/auth",
)

# Import routes agar terdaftar ke blueprint
from app.blueprints.auth import routes  # noqa: F401, E402
