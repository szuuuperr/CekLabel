"""Fixture bersama untuk pengujian CekLabel."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from app import create_app
from app.extensions import db

FAKE_OCR_TEXT = """KOMPOSISI: Air, gula, sirup fruktosa, maltodekstrin, natrium benzoat, susu, kasein.
INFORMASI NILAI GIZI
Ukuran sajian: 250 ml
Energi 90 kkal
Lemak 0 g
Lemak jenuh 0 g
Protein 0 g
Karbohidrat 22 g
Gula 20 g
Natrium 35 mg
Serat 0 g
"""


@pytest.fixture()
def app(monkeypatch):
    """Aplikasi test dengan database in-memory dan OCR tiruan (tanpa model download)."""
    application = create_app("test")

    # Hindari inisialisasi EasyOCR saat pipeline dijalankan eager.
    import app.tasks.pipeline_tasks as pipeline_tasks

    monkeypatch.setattr(
        pipeline_tasks,
        "_ocr_text_for_scan",
        lambda scan: (FAKE_OCR_TEXT, 0.95),
        raising=True,
    )

    with application.app_context():
        # Import model sebelum create_all agar seluruh tabel terdaftar.
        import app.models  # noqa: F401

        db.create_all()

    yield application

    with application.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def auth_headers(client):
    """Daftar pengguna uji dan kembalikan header bearer token."""
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "penguji@ceklabel.test",
            "password": "rahasia123",
            "display_name": "Penguji",
        },
    )
    assert response.status_code == 201, response.get_json()
    return {"Authorization": f"Bearer {response.get_json()['token']}"}


@pytest.fixture()
def image_file():
    """Berkas gambar PNG valid berukuran 640x480."""
    buffer = io.BytesIO()
    Image.new("RGB", (640, 480), color="white").save(buffer, format="PNG")
    buffer.seek(0)
    return (buffer, "label.png")
