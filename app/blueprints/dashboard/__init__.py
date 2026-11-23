"""
Blueprint Dashboard - Visualisasi data: UMAP cluster, distribusi gula, radar chart,
dan evaluasi model.
"""

from flask import Blueprint

# Buat blueprint dashboard dengan prefix URL /dashboard
bp = Blueprint("dashboard", __name__, url_prefix="/dashboard")

from app.blueprints.dashboard import routes  # noqa: E402, F401
