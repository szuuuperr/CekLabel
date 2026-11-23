"""Validator untuk unggahan gambar, angka gizi, dan input teks."""

from __future__ import annotations

import re
from typing import Any

from werkzeug.utils import secure_filename

from app.utils.responses import api_error

# Kategori yang dipakai aplikasi (PRD: minuman kemasan dan camilan)
VALID_CATEGORIES = {"minuman", "camilan", "lainnya"}

# Nilai kategori skor yang dipakai di database/tampilan
SCORE_CATEGORIES = ("Aman", "Hati-hati", "Sebaiknya dihindari")

# Alias kategori untuk filter/API (mis. "hindari" → "Sebaiknya dihindari")
CATEGORY_ALIASES = {
    "aman": "Aman",
    "safe": "Aman",
    "hati-hati": "Hati-hati",
    "hati hati": "Hati-hati",
    "caution": "Hati-hati",
    "hindari": "Sebaiknya dihindari",
    "sebaiknya dihindari": "Sebaiknya dihindari",
    "avoid": "Sebaiknya dihindari",
    "danger": "Sebaiknya dihindari",
}


def normalize_category(value: str | None) -> str | None:
    """Normalisasi kategori skor ke tiga nilai kanonik."""
    if not value:
        return None
    key = str(value).strip().lower()
    return CATEGORY_ALIASES.get(key, value if value in SCORE_CATEGORIES else None)


def allowed_file(filename: str, allowed: set[str] | None = None) -> bool:
    """Cek ekstensi file terhadap daftar yang diizinkan."""
    if not filename or "." not in filename:
        return False
    ext = "." + filename.rsplit(".", 1)[1].lower()
    if allowed is None:
        from flask import current_app

        allowed = current_app.config.get("ALLOWED_IMAGE_EXTENSIONS", set())
    return ext in allowed


def parse_number(value: Any) -> float | None:
    """Parse angka dari teks OCR (mendukung koma desimal dan satuan)."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    match = re.search(r"-?\d+(?:[.,]\d+)?", text.replace("\u2212", "-"))
    if not match:
        return None
    try:
        return float(match.group(0).replace(",", "."))
    except ValueError:
        return None


def normalize_ingredient_text(text: str | None) -> str:
    """Bersihkan teks bahan hasil OCR sebelum dicocokkan dengan kamus."""
    if not text:
        return ""
    text = text.lower()
    text = text.replace("\u2013", "-").replace("\u2014", "-")
    text = re.sub(r"[^\w\s,;/()-]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def sanitize_text(text: str | None, max_length: int = 5000) -> str:
    """Batasi panjang dan buang karakter kontrol dari input pengguna."""
    if not text:
        return ""
    cleaned = "".join(ch for ch in str(text) if ch == "\n" or ch == "\t" or ord(ch) >= 32)
    return cleaned[:max_length]


def validate_scan_category(value: str | None) -> str:
    """Kategori produk harus salah satu dari VALID_CATEGORIES."""
    value = (value or "").strip().lower()
    return value if value in VALID_CATEGORIES else "lainnya"


def validate_image_upload(storage, current_app=None) -> tuple[bool, str]:
    """Validasi file gambar: nama, ekstensi, MIME, dan ukuran.

    Returns ``(ok, error_message)``. Pemeriksaan konten (magic bytes)
    dilakukan di :func:`app.utils.image_utils.load_image_from_storage`.
    """
    if current_app is None:
        from flask import current_app as _current_app

        current_app = _current_app

    if storage is None or not getattr(storage, "filename", ""):
        return False, "Tidak ada file yang diunggah."

    filename = secure_filename(storage.filename)
    if not allowed_file(filename):
        return False, "Format gambar tidak didukung. Gunakan JPG, PNG, atau WEBP."

    mime = (getattr(storage, "mimetype", "") or "").lower()
    allowed_mime = current_app.config.get("ALLOWED_IMAGE_MIME_TYPES", set())
    if mime and mime not in allowed_mime:
        return False, "Tipe MIME gambar tidak didukung."

    storage.seek(0, 2)
    size = storage.tell()
    storage.seek(0)
    max_size = current_app.config.get("MAX_CONTENT_LENGTH", 8 * 1024 * 1024)
    if size > max_size:
        return False, f"Ukuran file melebihi batas {max_size // (1024 * 1024)} MB."

    if size == 0:
        return False, "File gambar kosong."

    return True, ""


def api_validation_error(message: str, details: dict | None = None):
    """Shortcut error 400 untuk endpoint API."""
    return api_error("VALIDATION_ERROR", message, status=400, details=details)
