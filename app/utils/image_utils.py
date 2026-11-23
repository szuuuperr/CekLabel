"""Utilitas penyimpanan dan validasi konten gambar unggahan."""

from __future__ import annotations

import base64
import binascii
import io
import uuid
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from app.utils.validators import allowed_file


def save_uploaded_image(
    storage: FileStorage,
    upload_folder: str,
    subfolder: str = "",
) -> str:
    """Simpan FileStorage dengan nama acak dan kembalikan path absolut.

    Konten divalidasi sebagai gambar (bukan hanya ekstensi) dan resolusi
    minimum diperiksa sesuai konfigurasi aplikasi.
    """
    from flask import current_app

    if storage is None or not storage.filename:
        raise ValueError("File gambar tidak ditemukan.")

    if not allowed_file(storage.filename):
        raise ValueError("Format gambar tidak didukung.")

    storage.seek(0)
    try:
        image = Image.open(storage.stream)
        image.verify()
        storage.seek(0)
        image = Image.open(storage.stream)
        width, height = image.size
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("File bukan gambar yang valid.") from exc

    min_w = current_app.config.get("MIN_IMAGE_WIDTH", 480)
    min_h = current_app.config.get("MIN_IMAGE_HEIGHT", 320)
    if width < min_w or height < min_h:
        raise ValueError(
            f"Resolusi gambar terlalu kecil (minimal {min_w}x{min_h} piksel)."
        )

    target_dir = Path(upload_folder) / subfolder
    target_dir.mkdir(parents=True, exist_ok=True)
    ext = "." + secure_filename(storage.filename).rsplit(".", 1)[-1].lower()
    filename = f"{uuid.uuid4().hex}{ext}"
    path = target_dir / filename

    storage.seek(0)
    storage.save(str(path))
    return str(path)


def decode_camera_image(data_url: str, upload_folder: str) -> str:
    """Simpan gambar dari data URL kamera (``data:image/jpeg;base64,...``)."""
    from flask import current_app

    if not data_url or "," not in data_url:
        raise ValueError("Data kamera tidak valid.")

    header, encoded = data_url.split(",", 1)
    if "image/" not in header:
        raise ValueError("Data kamera bukan gambar.")

    try:
        raw = base64.b64decode(encoded, validate=False)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Data kamera rusak.") from exc

    max_size = current_app.config.get("MAX_CONTENT_LENGTH", 8 * 1024 * 1024)
    if len(raw) > max_size:
        raise ValueError("Ukuran foto kamera melebihi batas.")

    try:
        image = Image.open(io.BytesIO(raw))
        image.verify()
        width, height = image.size
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Data kamera bukan gambar yang valid.") from exc

    min_w = current_app.config.get("MIN_IMAGE_WIDTH", 480)
    min_h = current_app.config.get("MIN_IMAGE_HEIGHT", 320)
    if width < min_w or height < min_h:
        raise ValueError(
            f"Resolusi gambar terlalu kecil (minimal {min_w}x{min_h} piksel)."
        )

    mime = header.split(";")[0].replace("data:", "")
    ext = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
    }.get(mime, ".jpg")

    target_dir = Path(upload_folder)
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"{uuid.uuid4().hex}{ext}"
    path.write_bytes(raw)
    return str(path)


def relative_upload_path(path: str, upload_folder: str) -> str:
    """Ubah path absolut menjadi path relatif terhadap folder unggahan."""
    try:
        return str(Path(path).resolve().relative_to(Path(upload_folder).resolve()))
    except ValueError:
        return Path(path).name
