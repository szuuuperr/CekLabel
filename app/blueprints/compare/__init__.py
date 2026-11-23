"""
Blueprint Compare - Perbandingan dua produk makanan secara berdampingan dengan radar chart.
"""

from flask import Blueprint

# Buat blueprint compare dengan prefix URL /compare
bp = Blueprint("compare", __name__, url_prefix="/compare")

from app.blueprints.compare import routes  # noqa: E402, F401
