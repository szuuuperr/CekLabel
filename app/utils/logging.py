"""Konfigurasi logging terstruktur sederhana."""

from __future__ import annotations

import logging
import sys
from logging import Formatter


class RequestFormatter(Formatter):
    """Formatter yang menyertakan waktu, level, dan nama logger."""

    def format(self, record: logging.LogRecord) -> str:
        return (
            f"{self.formatTime(record, '%Y-%m-%d %H:%M:%S')} "
            f"[{record.levelname:<7}] {record.name}: {record.getMessage()}"
        )


def configure_logging(app) -> None:
    """Pasang handler stdout sekali untuk aplikasi (Flask akan menangkap error)."""
    if app.config.get("TESTING") or getattr(app.logger, "_ceklabel_configured", False):
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(RequestFormatter())
    app.logger.addHandler(handler)
    app.logger.setLevel(logging.DEBUG if app.config.get("DEBUG") else logging.INFO)
    app.logger._ceklabel_configured = True  # type: ignore[attr-defined]
