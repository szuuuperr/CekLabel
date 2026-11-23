# app/blueprints/main/routes.py
# Route untuk halaman statis: beranda, tentang, disclaimer

import logging

from flask import render_template, redirect, url_for
from flask_login import current_user

from app.blueprints.main import main_bp

logger = logging.getLogger(__name__)


@main_bp.route("/")
def index():
    """
    Halaman beranda CekLabel.
    Jika pengguna sudah login, tampilkan shortcut ke scan baru.
    """
    return render_template(
        "index.html",
        title="CekLabel – Cek Label Makanan Kemasan",
    )


@main_bp.route("/about")
def about():
    """Halaman tentang CekLabel: misi, cara kerja, tim."""
    return render_template(
        "about.html",
        title="Tentang CekLabel",
    )


@main_bp.route("/disclaimer")
def disclaimer():
    """
    Halaman disclaimer dan syarat penggunaan.
    Penting: CekLabel bukan pengganti saran medis profesional.
    """
    return render_template(
        "disclaimer.html",
        title="Disclaimer & Syarat Penggunaan",
    )


@main_bp.route("/privacy")
def privacy():
    """Halaman kebijakan privasi."""
    return render_template(
        "privacy.html",
        title="Kebijakan Privasi",
    )


@main_bp.route("/health")
def health_check():
    """
    Endpoint health check sederhana untuk load balancer / uptime monitoring.
    Mengembalikan 200 OK jika aplikasi berjalan.
    """
    from flask import jsonify
    return jsonify({"status": "ok", "app": "CekLabel"}), 200
