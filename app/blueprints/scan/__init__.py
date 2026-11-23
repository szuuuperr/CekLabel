# app/blueprints/scan/__init__.py
# Blueprint untuk fitur scan label makanan kemasan

from flask import Blueprint

# Buat blueprint 'scan' dengan prefix URL /scan
scan_bp = Blueprint(
    "scan",
    __name__,
    url_prefix="/scan",
    template_folder="../../templates/scan",
)

# Import routes agar terdaftar ke blueprint
from app.blueprints.scan import routes  # noqa: F401, E402
