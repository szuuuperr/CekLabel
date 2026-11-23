"""Pengujian halaman web dan alur autentikasi browser."""

from __future__ import annotations

from app.extensions import db
from app.models.user import HealthProfile, User


def test_public_pages(client):
    for path in ("/", "/about", "/privacy", "/disclaimer", "/auth/login", "/auth/register"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert b"CekLabel" in response.data


def test_protected_pages_redirect_to_login(client):
    for path in ("/profile/edit", "/scan/new", "/scan/history", "/dashboard/", "/chat/history"):
        response = client.get(path)
        assert response.status_code == 302, path
        assert "/auth/login" in response.headers["Location"]


def test_profile_page_and_scan_form_for_logged_in_user(client, app):
    with app.app_context():
        user = User.query.filter_by(email="web@ceklabel.test").first()
        if user is None:
            user = User(email="web@ceklabel.test", display_name="Web")
            user.set_password("rahasia123")
            db.session.add(user)
            db.session.add(HealthProfile(user=user))
            db.session.commit()
        user_id = user.id

    with client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True

    profile = client.get("/profile/edit")
    assert profile.status_code == 200
    assert b"Profil Kesehatan" in profile.data

    new_scan = client.get("/scan/new")
    assert new_scan.status_code == 200
    assert b"enctype=\"multipart/form-data\"" in new_scan.data

    dashboard = client.get("/dashboard/")
    assert dashboard.status_code == 200
    assert b"total_scans" not in dashboard.data  # variabel tidak bocor sebagai teks


def test_custom_404_page(client):
    response = client.get("/halaman-yang-tidak-ada")
    assert response.status_code == 404
    assert b"404" in response.data
