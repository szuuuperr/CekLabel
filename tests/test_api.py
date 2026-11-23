"""Pengujian integrasi REST API dan pipeline scan."""

from __future__ import annotations

import io

from PIL import Image

from app.extensions import db
from app.models.scan import Scan


def test_health_endpoints(client):
    web = client.get("/health")
    assert web.status_code == 200
    assert web.get_json()["status"] == "ok"

    api = client.get("/api/v1/health")
    assert api.status_code == 200
    assert api.get_json()["database"] == "ok"


def test_register_login_and_profile(client, auth_headers):
    # Registrasi duplikat ditolak.
    duplicate = client.post(
        "/api/v1/auth/register",
        json={"email": "penguji@ceklabel.test", "password": "rahasia123"},
    )
    assert duplicate.status_code == 400
    assert duplicate.get_json()["error"]["code"] == "EMAIL_TAKEN"

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "penguji@ceklabel.test", "password": "rahasia123"},
    )
    assert login.status_code == 200
    assert login.get_json()["token"]

    response = client.put(
        "/api/v1/profile",
        headers=auth_headers,
        json={
            "allergens": ["susu"],
            "conditions": ["hipertensi"],
            "daily_sugar_limit_g": 40,
            "child_age_years": None,
        },
    )
    assert response.status_code == 200
    profile = response.get_json()["profile"]
    assert profile["allergens"] == ["susu"]
    assert profile["daily_sugar_limit_g"] == 40.0

    unauth = client.get("/api/v1/profile")
    assert unauth.status_code == 401


def test_scan_upload_status_result_and_correction(client, app, auth_headers, image_file):
    buffer, filename = image_file
    upload = client.post(
        "/api/v1/scans",
        headers=auth_headers,
        data={
            "composition_image": (buffer, filename),
            "category": "minuman",
            "product_name_hint": "Minuman Uji",
        },
        content_type="multipart/form-data",
    )
    assert upload.status_code == 201, upload.get_json()
    scan_id = upload.get_json()["scan_id"]

    status = client.get(f"/api/v1/scans/{scan_id}/status", headers=auth_headers)
    assert status.status_code == 200
    assert status.get_json()["status"] in {"done", "needs_review"}

    detail = client.get(f"/api/v1/scans/{scan_id}", headers=auth_headers)
    assert detail.status_code == 200
    payload = detail.get_json()
    assert payload["product"]["name"] == "Minuman Uji"
    assert payload["personal_score"]["value"] is not None
    assert any(item["name"] == "gula" for item in payload["ingredients"])
    assert any(flag["type"] in {"gula_tersembunyi", "pengawet"} for flag in payload["flags"])

    recommendations = client.get(
        f"/api/v1/scans/{scan_id}/alternatives", headers=auth_headers
    )
    assert recommendations.status_code == 200
    assert isinstance(recommendations.get_json()["alternatives"], list)

    correction = client.put(
        f"/api/v1/scans/{scan_id}/correction",
        headers=auth_headers,
        json={
            "ingredients_text": "air, gula, susu",
            "nutrition_text": "Gula 5 g\nNatrium 20 mg",
        },
    )
    assert correction.status_code == 200
    with app.app_context():
        scan = db.session.get(Scan, scan_id)
        assert scan.status == "done"
        assert "gula, susu" in (scan.result.ocr_text_corrected or "")


def test_api_chat_and_scoring(client, auth_headers):
    session = client.post(
        "/api/v1/chat/sessions", headers=auth_headers, json={"scan_id": None}
    )
    assert session.status_code == 201
    session_id = session.get_json()["id"]

    answer = client.post(
        f"/api/v1/chat/sessions/{session_id}/messages",
        headers=auth_headers,
        json={"question": "Apa itu gula tersembunyi?"},
    )
    assert answer.status_code == 200
    payload = answer.get_json()
    assert payload["refused"] is False
    assert payload["citations"]

    history = client.get(
        f"/api/v1/chat/sessions/{session_id}/messages", headers=auth_headers
    )
    assert history.status_code == 200
    assert len(history.get_json()["items"]) == 3  # welcome + user + assistant

    score = client.post(
        "/api/v1/scoring/score",
        json={
            "nutrition": {"sugar_g": 20},
            "ingredients": "air, gula",
            "profile": {"allergens": []},
        },
    )
    assert score.status_code == 200
    assert score.get_json()["score"] == 80


def test_api_requires_ownership(client, auth_headers):
    other = client.post(
        "/api/v1/auth/register",
        json={"email": "lain@ceklabel.test", "password": "rahasia123"},
    )
    other_headers = {"Authorization": f"Bearer {other.get_json()['token']}"}
    missing = client.get("/api/v1/scans/9999", headers=other_headers)
    assert missing.status_code == 404

    # Token tidak valid harus ditolak.
    invalid = client.get(
        "/api/v1/profile", headers={"Authorization": "Bearer token-salah"}
    )
    assert invalid.status_code == 401
