# app/blueprints/main/__init__.py
# Blueprint untuk halaman statis utama (beranda, tentang, disclaimer)

from flask import Blueprint

# Buat blueprint 'main' tanpa prefix URL
main_bp = Blueprint(
    "main",
    __name__,
    template_folder="../../templates",
)

# Import routes agar terdaftar ke blueprint
from app.blueprints.main import routes  # noqa: F401, E402
