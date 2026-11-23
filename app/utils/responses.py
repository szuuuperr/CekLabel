"""Helper respons JSON API yang konsisten dengan konvensi PRD bab 14.3."""

from __future__ import annotations

from flask import jsonify


def api_error(code: str, message: str, status: int = 400, details: dict | None = None):
    """Buat respons error JSON: ``{"error": {"code", "message", "details"}}``."""
    return jsonify(
        {
            "error": {
                "code": code,
                "message": message,
                "details": details or {},
            }
        }
    ), status


def api_success(data: dict | None = None, status: int = 200, **extra):
    """Buat respons sukses JSON dengan payload ``data``."""
    payload = dict(data or {})
    payload.update(extra)
    return jsonify(payload), status
