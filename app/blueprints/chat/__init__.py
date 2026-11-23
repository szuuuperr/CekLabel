"""
Blueprint Chat - Antarmuka chatbot berbasis RAG untuk tanya jawab tentang label makanan.
"""

from flask import Blueprint

# Buat blueprint chat dengan prefix URL /chat
bp = Blueprint("chat", __name__, url_prefix="/chat")

from app.blueprints.chat import routes  # noqa: E402, F401
