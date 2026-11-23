"""Pengujian alur web tambahan: chat, dashboard, compare, seed, CLI."""

from __future__ import annotations

from app.extensions import db
from app.models.user import HealthProfile, User
from app.utils.seed import seed_demo_data


def _register_and_login(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "flows@ceklabel.test", "password": "rahasia123"},
    )
    token = response.get_json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    with client.application.app_context():
        user_id = User.query.filter_by(email="flows@ceklabel.test").first().id
    with client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True
    return headers


def _create_scan(client, headers, image_file):
    buffer, filename = image_file
    upload = client.post(
        "/api/v1/scans",
        headers=headers,
        data={
            "composition_image": (buffer, filename),
            "category": "minuman",
            "product_name_hint": "Minuman Alur",
        },
        content_type="multipart/form-data",
    )
    assert upload.status_code == 201, upload.get_json()
    return upload.get_json()["scan_id"]


def test_web_chat_flow(client, image_file):
    headers = _register_and_login(client)
    scan_id = _create_scan(client, headers, image_file)

    created = client.get(f"/chat/scan/{scan_id}")
    assert created.status_code == 302
    location = created.headers["Location"]
    assert "/chat/session/" in location

    page = client.get(location)
    assert page.status_code == 200
    assert b"CekLabel" in page.data

    sent = client.post(
        f"/chat/session/{scan_id}/send".replace(str(scan_id), location.rsplit("/", 1)[-1]),
        json={"message": "Apa itu gula tersembunyi?"},
    )
    assert sent.status_code == 200, sent.get_json()
    payload = sent.get_json()
    assert payload["refused"] is False
    assert payload["citations"]

    history = client.get(f"/chat/session/{location.rsplit('/', 1)[-1]}/history")
    assert history.status_code == 200
    assert len(history.get_json()["messages"]) == 3


def test_dashboard_and_compare_json(client, app, image_file):
    auth_headers = _register_and_login(client)
    with app.app_context():
        seed_demo_data()
        from app.services.cluster_service import cluster_products

        cluster_products()

    scan_id = _create_scan(client, auth_headers, image_file)

    for path in (
        "/dashboard/",
        "/dashboard/evaluation",
        "/dashboard/data/umap",
        "/dashboard/data/sugar-distribution",
        "/dashboard/data/radar",
        "/dashboard/data/scan-trend",
        f"/compare?a={scan_id}&b={scan_id}",
        f"/compare/data?a={scan_id}&b={scan_id}",
        "/compare/quick",
    ):
        response = client.get(path, headers=auth_headers, follow_redirects=True)
        assert response.status_code == 200, f"{path}: {response.status_code}"

    umap = client.get("/dashboard/data/umap", headers=auth_headers).get_json()
    assert isinstance(umap.get("traces"), list)

    sugar = client.get("/dashboard/data/sugar-distribution", headers=auth_headers).get_json()
    assert "traces" in sugar or "labels" in sugar

    api_umap = client.get("/api/v1/dashboard/umap", headers=auth_headers).get_json()
    assert api_umap["traces"]

    evaluations = client.get("/api/v1/evaluation", headers=auth_headers).get_json()
    assert "ocr" in evaluations["evaluations"]


def test_cli_init_db_and_seed(app):
    runner = app.test_cli_runner()
    result = runner.invoke(args=["init-db"])
    assert result.exit_code == 0, result.output
    result = runner.invoke(args=["seed-demo"])
    assert result.exit_code == 0, result.output
    with app.app_context():
        assert User.query.filter_by(email="demo@ceklabel.test").first() is not None
