"""
Blueprint Profile - Manajemen profil pengguna dan pengaturan kesehatan personal.
"""

from flask import Blueprint

# Buat blueprint profile dengan prefix URL /profile
bp = Blueprint("profile", __name__, url_prefix="/profile")

from app.blueprints.profile import routes  # noqa: E402, F401
