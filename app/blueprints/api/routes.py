"""REST API v1 (PRD bab 14).

Semua endpoint berawalan ``/api/v1``. Autentikasi dapat memakai sesi
Flask-Login (web) maupun bearer token yang dikembalikan oleh ``/auth/login``.
Format error mengikuti konvensi ``{"error": {"code", "message", "details"}}``.
"""

from __future__ import annotations

import functools
import logging
import os
import re
from datetime import timedelta
from typing import Any

from flask import current_app, g, request
from flask_login import current_user
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import func, text

from app.blueprints.api import bp
from app.extensions import db
from app.models.chat import ChatMessage, ChatSession, Citation
from app.models.product import NutritionFact, Product
from app.models.scan import EvalRun, Recommendation, Scan, ScanImage, ScanResult
from app.models.user import HealthProfile, User
from app.utils.image_utils import save_uploaded_image
from app.utils.responses import api_error, api_success
from app.utils.validators import (
    normalize_category,
    sanitize_text,
    validate_scan_category,
)

logger = logging.getLogger(__name__)

TOKEN_SALT = "ceklabel-api-auth"
TOKEN_MAX_AGE = 7 * 24 * 60 * 60
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ---------------------------------------------------------------------------
# Autentikasi token
# ---------------------------------------------------------------------------


def _serializer() -> URLSafeTimedSerializer:
    from flask import current_app

    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=TOKEN_SALT)


def generate_api_token(user: User) -> str:
    """Buat bearer token untuk klien non-browser."""
    return _serializer().dumps({"uid": user.id})


def _user_from_token(token: str) -> User | None:
    try:
        payload = _serializer().loads(token, max_age=TOKEN_MAX_AGE)
    except (BadSignature, SignatureExpired, TypeError, ValueError):
        return None
    uid = payload.get("uid") if isinstance(payload, dict) else None
    return db.session.get(User, int(uid)) if uid else None


def api_auth_required(view):
    """Terima sesi Flask-Login atau header ``Authorization: Bearer <token>``."""

    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        user = None
        header = request.headers.get("Authorization", "")
        if header.lower().startswith("bearer "):
            user = _user_from_token(header.split(None, 1)[1].strip())
        elif current_user.is_authenticated:
            user = current_user
        if user is None:
            return api_error("UNAUTHORIZED", "Autentikasi diperlukan", status=401)
        g.api_user = user
        return view(*args, **kwargs)

    return wrapper


def _current_api_user() -> User:
    return getattr(g, "api_user", None) or current_user


def _get_scan_or_error(scan_id: int) -> tuple[Scan | None, tuple | None]:
    scan = db.session.get(Scan, int(scan_id))
    if scan is None:
        return None, api_error("NOT_FOUND", "Scan tidak ditemukan", status=404)
    if scan.user_id != _current_api_user().id:
        return None, api_error("FORBIDDEN", "Scan bukan milik Anda", status=403)
    return scan, None


def _json() -> dict:
    payload = request.get_json(silent=True)
    return payload if isinstance(payload, dict) else {}


# ---------------------------------------------------------------------------
# Serializer
# ---------------------------------------------------------------------------


def _profile_payload(profile: HealthProfile | None) -> dict:
    if profile is None:
        return {
            "allergens": [],
            "conditions": [],
            "daily_sugar_limit_g": 50.0,
            "daily_sodium_limit_mg": 2000.0,
            "child_age_years": None,
            "notes": None,
        }
    return profile.to_dict()


def _ingredients_payload(scan: Scan) -> list[dict]:
    rows: list[dict] = []
    product = scan.product
    if product is not None:
        for item in product.product_ingredients or []:
            rows.append(
                {
                    "name": item.raw_text,
                    "raw_text": item.raw_text,
                    "canonical": item.ingredient.canonical_name if item.ingredient else None,
                    "group": item.ingredient.group if item.ingredient else "lain",
                    "confidence": round(item.confidence, 3) if item.confidence is not None else None,
                    "verified": bool(item.verified),
                }
            )
        return rows

    extracted = (scan.result.extracted_json or {}) if scan.result else {}
    for item in extracted.get("ingredients") or []:
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "name": item.get("raw", ""),
                "raw_text": item.get("raw", ""),
                "canonical": item.get("canonical"),
                "group": item.get("group", "lain"),
                "confidence": None,
                "verified": bool(item.get("verified", False)),
            }
        )
    return rows


def _nutrition_payload(scan: Scan) -> dict:
    if scan.product is not None and scan.product.nutrition_facts is not None:
        return scan.product.nutrition_facts.to_dict()
    extracted = (scan.result.extracted_json or {}) if scan.result else {}
    data = dict(extracted.get("nutrition_per_serving") or {})
    serving = dict(extracted.get("serving") or {})
    data["serving_size"] = (
        f"{serving['size']:g} {serving.get('unit') or ''}".strip()
        if serving.get("size") is not None
        else None
    )
    return data


FLAG_LABELS = {
    "hidden_sugars": "gula_tersembunyi",
    "artificial_sweeteners": "pemanis",
    "preservatives": "pengawet",
    "colors": "pewarna",
    "detected_allergens": "alergen",
    "allergen_trace": "alergen_dapat_mengandung",
}


def _flags_payload(flags: dict) -> list[dict]:
    rows: list[dict] = []
    for key, label in FLAG_LABELS.items():
        items = flags.get(key)
        if isinstance(items, (list, tuple, set)) and items:
            rows.append({"type": label, "items": list(items)})
    for key, value in (flags or {}).items():
        if key in FLAG_LABELS or key in {"allergen_override", "matched_allergens"}:
            continue
        if isinstance(value, (list, tuple, set)) and value:
            rows.append({"type": key, "items": list(value)})
    return rows


def _score_payload(result: ScanResult | None) -> dict | None:
    if result is None or result.score is None:
        return None
    reasons = result.reasons or []
    return {
        "value": result.score,
        "score": result.score,
        "category": result.category,
        "reasons": reasons if reasons else [],
        "allergen_override": bool((result.flags or {}).get("allergen_override")),
        "matched_allergens": (result.flags or {}).get("matched_allergens", []),
    }


def _scan_payload(scan: Scan) -> dict:
    result = scan.result
    product = scan.product
    return {
        "scan_id": scan.id,
        "id": scan.id,
        "status": scan.status,
        "progress": scan.progress or 0,
        "progress_message": scan.progress_message,
        "ocr_confidence": scan.ocr_confidence,
        "created_at": scan.created_at.isoformat() if scan.created_at else None,
        "completed_at": scan.completed_at.isoformat() if scan.completed_at else None,
        "product": {
            "id": product.id,
            "name": product.name,
            "brand": product.brand,
            "category": product.category,
        } if product else None,
        "ingredients": _ingredients_payload(scan),
        "nutrition_per_serving": _nutrition_payload(scan),
        "flags": _flags_payload(result.flags if result else {}),
        "personal_score": _score_payload(result),
        "warnings": (
            (result.extracted_json or {}).get("warnings", []) if result else []
        ),
        "disclaimer": current_app.config["DISCLAIMER"],
    }


def _alternatives_payload(scan: Scan, limit: int = 5) -> list[dict]:
    from app.services.recommend_service import get_recommendations

    stored = (
        db.session.query(Recommendation)
        .filter_by(scan_id=scan.id)
        .order_by(Recommendation.rank)
        .limit(limit)
        .all()
    )
    if stored:
        rows = []
        for item in stored:
            product = db.session.get(Product, item.alt_product_id)
            rows.append(
                {
                    "product_id": item.alt_product_id,
                    "product_name": product.name if product else "Produk alternatif",
                    "score": item.alt_score,
                    "reason": item.reason,
                }
            )
        return rows
    return get_recommendations(scan, limit=limit, persist=True)


def _product_context(scan: Scan | None) -> dict:
    if scan is None:
        return {}
    context: dict[str, Any] = {
        "product_name": scan.product.name if scan.product else None,
        "category": scan.product.category if scan.product else None,
        "ingredients": _ingredients_payload(scan),
        "nutrition": _nutrition_payload(scan),
    }
    if scan.result:
        context["score"] = scan.result.score
        context["category"] = scan.result.category
        context["flags"] = scan.result.flags or {}
    return context


def _profile_dict(user: User) -> dict:
    profile = user.health_profile
    return profile.to_dict() if profile else {}


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------


@bp.post("/auth/register")
def register():
    """Daftar akun baru dan kembalikan bearer token."""
    data = _json()
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "")
    display_name = str(data.get("display_name") or data.get("name") or "").strip()

    if not EMAIL_RE.match(email) or len(password) < 8:
        return api_error(
            "VALIDATION_ERROR",
            "Email valid dan password minimal 8 karakter diperlukan.",
            status=400,
        )
    if User.query.filter_by(email=email, is_guest=False).first():
        return api_error("EMAIL_TAKEN", "Email sudah terdaftar.", status=400)

    user = User(email=email, display_name=display_name or email.split("@")[0])
    user.set_password(password)
    db.session.add(user)
    db.session.add(HealthProfile(user=user))
    try:
        db.session.commit()
    except Exception as exc:  # pragma: no cover
        db.session.rollback()
        logger.exception("Registrasi API gagal: %s", exc)
        return api_error("INTERNAL_ERROR", "Gagal membuat akun", status=500)

    return api_success(
        {"user": user.to_dict(), "token": generate_api_token(user)}, status=201
    )


@bp.post("/auth/login")
def login():
    """Login dengan email + password."""
    data = _json()
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "")
    user = User.query.filter_by(email=email, is_guest=False).first()
    if user is None or not user.check_password(password):
        return api_error("INVALID_CREDENTIALS", "Email atau password salah", status=401)
    return api_success({"user": user.to_dict(), "token": generate_api_token(user)})


@bp.post("/auth/logout")
@api_auth_required
def logout():
    """Invalidate sesi web (token tetap valid sampai kedaluwarsa)."""
    from flask_login import logout_user

    logout_user()
    return api_success({"message": "Berhasil keluar"})


# ---------------------------------------------------------------------------
# Profil
# ---------------------------------------------------------------------------


@bp.route("/profile", methods=["GET", "PUT", "POST"])
@api_auth_required
def profile():
    """Ambil atau ubah profil kesehatan pengguna."""
    user = _current_api_user()
    profile_obj = user.health_profile
    if profile_obj is None:
        profile_obj = HealthProfile(user=user)
        db.session.add(profile_obj)
        db.session.commit()

    if request.method == "GET":
        return api_success({"profile": _profile_payload(profile_obj), "user": user.to_dict()})

    data = _json()
    if not data:
        return api_error("VALIDATION_ERROR", "Body JSON diperlukan", status=400)

    for key in ("allergens", "conditions"):
        if key in data:
            value = data[key]
            if not isinstance(value, list):
                return api_error("VALIDATION_ERROR", f"{key} harus berupa array", status=400)
            setattr(profile_obj, key, [sanitize_text(str(item), 60) for item in value[:20]])

    for key, default in (
        ("daily_sugar_limit_g", 50.0),
        ("daily_sodium_limit_mg", 2000.0),
    ):
        if key in data:
            try:
                value = float(data[key])
            except (TypeError, ValueError):
                return api_error("VALIDATION_ERROR", f"{key} harus berupa angka", status=400)
            if value < 0:
                return api_error("VALIDATION_ERROR", f"{key} tidak boleh negatif", status=400)
            setattr(profile_obj, key, value)

    if "child_age_years" in data:
        raw_age = data["child_age_years"]
        try:
            age = int(raw_age) if raw_age not in (None, "") else None
        except (TypeError, ValueError):
            return api_error("VALIDATION_ERROR", "child_age_years harus berupa angka", status=400)
        if age is not None and not 0 <= age <= 18:
            return api_error("VALIDATION_ERROR", "Usia anak harus 0-18 tahun", status=400)
        profile_obj.child_age_years = age

    if "notes" in data:
        profile_obj.notes = sanitize_text(str(data.get("notes") or ""), 500)
    if data.get("display_name"):
        user.display_name = sanitize_text(str(data["display_name"]), 120)[:120]

    db.session.commit()
    return api_success({"profile": _profile_payload(profile_obj), "user": user.to_dict()})


# ---------------------------------------------------------------------------
# Scan
# ---------------------------------------------------------------------------


def _dispatch_scan(scan: Scan, corrected_text: str | None = None) -> None:
    from app.tasks import process_scan_pipeline

    try:
        if corrected_text:
            process_scan_pipeline.delay(scan.id, corrected_text=corrected_text)
        else:
            process_scan_pipeline.delay(scan.id)
    except Exception as exc:  # pragma: no cover
        logger.warning("Gagal mengirim task scan %s: %s", scan.id, exc)
        scan.status = "failed"
        scan.progress_message = "Gagal menjadwalkan pemrosesan"
        db.session.commit()


@bp.route("/scans", methods=["GET", "POST"])
@api_auth_required
def scans():
    """Unggah foto baru (POST) atau lihat riwayat scan (GET)."""
    user = _current_api_user()

    if request.method == "POST":
        from flask import current_app

        files = [
            storage
            for field in ("composition_image", "nutrition_image", "image")
            for storage in request.files.getlist(field)
            if storage and storage.filename
        ]
        files = files[: current_app.config.get("MAX_IMAGES_PER_SCAN", 3)]
        if not files:
            return api_error("VALIDATION_ERROR", "Minimal satu foto label diperlukan", status=400)

        saved: list[str] = []
        try:
            for index, storage in enumerate(files):
                saved.append(
                    save_uploaded_image(
                        storage,
                        current_app.config["UPLOAD_FOLDER"],
                        str(user.id),
                    )
                )
        except ValueError as exc:
            return api_error("INVALID_IMAGE", str(exc), status=400)

        hint = sanitize_text(str(request.form.get("product_name_hint") or ""), 200)
        category = validate_scan_category(request.form.get("category"))
        product = None
        if hint:
            product = Product(name=hint, category=category, source="user")
            db.session.add(product)
            db.session.flush()

        scan = Scan(
            user_id=user.id,
            product_id=product.id if product else None,
            status="queued",
            progress=0,
            progress_message="Menunggu antrean",
        )
        db.session.add(scan)
        db.session.flush()
        for path in saved:
            db.session.add(
                ScanImage(
                    scan_id=scan.id,
                    file_path=path,
                    original_name=os.path.basename(path),
                    type="composition",
                )
            )
        db.session.commit()
        _dispatch_scan(scan)
        return api_success({"scan_id": scan.id, "status": scan.status}, status=201)

    query = Scan.query.filter_by(user_id=user.id)
    category = normalize_category(request.args.get("category"))
    if category:
        query = query.filter(Scan.result.has(ScanResult.category == category))
    status = request.args.get("status")
    if status in Scan.STATUSES:
        query = query.filter(Scan.status == status)
    q = (request.args.get("q") or "").strip()
    if q:
        query = query.filter(Scan.product.has(Product.name.like(f"%{q}%")))

    page = max(1, request.args.get("page", 1, type=int) or 1)
    per_page = min(50, max(1, request.args.get("per_page", 10, type=int) or 10))
    pagination = query.order_by(Scan.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    return api_success(
        {
            "items": [_scan_payload(item) for item in pagination.items],
            "total": pagination.total,
            "page": pagination.page,
            "per_page": per_page,
            "pages": pagination.pages,
        }
    )


@bp.get("/scans/<int:scan_id>")
@api_auth_required
def scan_detail(scan_id: int):
    """Detail hasil scan."""
    scan, error = _get_scan_or_error(scan_id)
    if error:
        return error
    return api_success(_scan_payload(scan))


@bp.get("/scans/<int:scan_id>/status")
@api_auth_required
def scan_status(scan_id: int):
    """Status dan progres pipeline."""
    scan, error = _get_scan_or_error(scan_id)
    if error:
        return error
    return api_success(
        {
            "scan_id": scan.id,
            "status": scan.status,
            "progress": scan.progress or 0,
            "message": scan.progress_message,
            "score": scan.result.score if scan.result else None,
            "is_finished": scan.is_finished,
        }
    )


@bp.route("/scans/<int:scan_id>/correction", methods=["PUT", "POST"])
@api_auth_required
def scan_correction(scan_id: int):
    """Kirim koreksi teks OCR dan micu penilaian ulang."""
    scan, error = _get_scan_or_error(scan_id)
    if error:
        return error
    data = _json()
    ingredients = sanitize_text(str(data.get("ingredients_text") or ""), 10000)
    nutrition = sanitize_text(str(data.get("nutrition_text") or ""), 5000)
    corrected = sanitize_text(
        str(data.get("corrected_text") or ""), 20000
    ) or (
        "KOMPOSISI:\n" + ingredients + "\n\nINFORMASI NILAI GIZI:\n" + nutrition
    )
    if not corrected.strip() or corrected.strip().endswith("INFORMASI NILAI GIZI:"):
        return api_error("VALIDATION_ERROR", "Teks koreksi tidak boleh kosong", status=400)

    scan.status = "processing"
    scan.progress = 0
    scan.progress_message = "Memproses ulang dengan koreksi"
    db.session.commit()
    _dispatch_scan(scan, corrected_text=corrected)
    return api_success({"scan_id": scan.id, "status": scan.status})


@bp.delete("/scans/<int:scan_id>")
@api_auth_required
def scan_delete(scan_id: int):
    """Hapus scan beserta foto privatnya."""
    scan, error = _get_scan_or_error(scan_id)
    if error:
        return error
    paths = [image.file_path for image in scan.images]
    db.session.delete(scan)
    db.session.commit()
    for path in paths:
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:  # pragma: no cover
            logger.warning("Gagal menghapus %s", path)
    return api_success({"deleted": True, "scan_id": scan_id})


@bp.get("/scans/<int:scan_id>/alternatives")
@api_auth_required
def scan_alternatives(scan_id: int):
    """Rekomendasi produk alternatif."""
    scan, error = _get_scan_or_error(scan_id)
    if error:
        return error
    limit = min(10, max(1, request.args.get("limit", 5, type=int) or 5))
    return api_success({"alternatives": _alternatives_payload(scan, limit)})


# ---------------------------------------------------------------------------
# Perbandingan
# ---------------------------------------------------------------------------


RADAR_DIMS = (
    ("Energi (kkal)", "energy_kcal", 500),
    ("Lemak (g)", "fat_g", 30),
    ("Lemak Jenuh (g)", "sat_fat_g", 10),
    ("Gula (g)", "sugar_g", 30),
    ("Natrium (mg)", "sodium_mg", 1000),
    ("Protein (g)", "protein_g", 30),
    ("Serat (g)", "fiber_g", 10),
)


def _radar_trace(scan: Scan, name: str, color: str) -> dict:
    fact = scan.product.nutrition_facts if scan.product else None
    values = [float(getattr(fact, field, 0) or 0) for _, field, _ in RADAR_DIMS]
    normalized = [round(min(value / maximum * 100, 100), 1) for value, (_, _, maximum) in zip(values, RADAR_DIMS)]
    theta = [label for label, _, _ in RADAR_DIMS]
    return {
        "type": "scatterpolar",
        "r": normalized + [normalized[0]],
        "theta": theta + [theta[0]],
        "fill": "toself",
        "name": name,
        "opacity": 0.7,
        "line": {"color": color},
    }


@bp.get("/compare")
@api_auth_required
def compare():
    """Data perbandingan dua scan milik pengguna."""
    a = request.args.get("a", type=int)
    b = request.args.get("b", type=int)
    if not a or not b:
        return api_error("VALIDATION_ERROR", "Parameter a dan b diperlukan", status=400)
    scan_a, error = _get_scan_or_error(a)
    if error:
        return error
    scan_b, error = _get_scan_or_error(b)
    if error:
        return error

    score_a = scan_a.result.score if scan_a.result else None
    score_b = scan_b.result.score if scan_b.result else None
    winner = "tie"
    if score_a is not None and score_b is not None:
        winner = "a" if score_a > score_b else ("b" if score_b > score_a else "tie")

    name_a = scan_a.product.name if scan_a.product else f"Scan #{a}"
    name_b = scan_b.product.name if scan_b.product else f"Scan #{b}"
    return api_success(
        {
            "a": _scan_payload(scan_a),
            "b": _scan_payload(scan_b),
            "winner": winner,
            "score_diff": (
                abs(score_a - score_b)
                if score_a is not None and score_b is not None
                else None
            ),
            "radar": {
                "traces": [
                    _radar_trace(scan_a, name_a, "#0d6efd"),
                    _radar_trace(scan_b, name_b, "#dc3545"),
                ],
                "layout": {"title": "Perbandingan Profil Nutrisi"},
            },
        }
    )


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------


@bp.route("/chat/sessions", methods=["GET", "POST"])
@api_auth_required
def chat_sessions():
    """Buat atau daftarkan sesi chat."""
    user = _current_api_user()
    if request.method == "GET":
        sessions = (
            ChatSession.query.filter_by(user_id=user.id)
            .order_by(ChatSession.created_at.desc())
            .limit(50)
            .all()
        )
        return api_success(
            {
                "items": [
                    {
                        "id": item.id,
                        "scan_id": item.scan_id,
                        "title": item.title,
                        "created_at": item.created_at.isoformat() if item.created_at else None,
                    }
                    for item in sessions
                ]
            }
        )

    data = _json()
    scan_id = data.get("scan_id")
    scan = None
    if scan_id not in (None, ""):
        try:
            scan, error = _get_scan_or_error(int(scan_id))
        except (TypeError, ValueError):
            return api_error("VALIDATION_ERROR", "scan_id tidak valid", status=400)
        if error:
            return error

    session = ChatSession(
        user_id=user.id,
        scan_id=scan.id if scan else None,
        title=f"Chat Scan #{scan.id}" if scan else "Konsultasi Label",
    )
    db.session.add(session)
    db.session.add(
        ChatMessage(
            session=session,
            role="assistant",
            content=(
                "Halo! Tanyakan apa saja tentang gizi atau label produk. "
                "Jawaban saya selalu disertai sumber dan tidak menggantikan saran tenaga kesehatan."
            ),
            refused=False,
        )
    )
    db.session.commit()
    return api_success(
        {
            "id": session.id,
            "scan_id": session.scan_id,
            "title": session.title,
            "created_at": session.created_at.isoformat(),
        },
        status=201,
    )


@bp.post("/chat/sessions/<int:session_id>/messages")
@api_auth_required
def chat_message(session_id: int):
    """Kirim pertanyaan dan terima jawaban RAG + kutipan."""
    from app.services.rag_service import RAGService

    session = db.session.get(ChatSession, session_id)
    if session is None:
        return api_error("NOT_FOUND", "Sesi chat tidak ditemukan", status=404)
    if session.user_id != _current_api_user().id:
        return api_error("FORBIDDEN", "Sesi chat bukan milik Anda", status=403)

    data = _json()
    question = sanitize_text(str(data.get("question") or data.get("message") or ""), 1000)
    if not question:
        return api_error("VALIDATION_ERROR", "Pertanyaan tidak boleh kosong", status=400)

    db.session.add(ChatMessage(session_id=session.id, role="user", content=question))
    db.session.flush()

    history_rows = (
        ChatMessage.query.filter_by(session_id=session.id)
        .order_by(ChatMessage.created_at.desc())
        .limit(10)
        .all()
    )
    history = [
        {"role": row.role, "content": row.content}
        for row in reversed(history_rows)
        if row.content != question or row.role == "assistant"
    ]
    scan = db.session.get(Scan, session.scan_id) if session.scan_id else None
    try:
        response = RAGService().generate_response(
            query=question,
            product_context=_product_context(scan),
            history=history,
            user_profile=_profile_dict(_current_api_user()),
        )
    except Exception as exc:  # pragma: no cover
        logger.exception("RAG API gagal: %s", exc)
        response = {
            "answer": "Maaf, terjadi kesalahan saat memproses pertanyaan. Silakan coba lagi.",
            "refused": True,
            "citations": [],
        }

    answer = ChatMessage(
        session_id=session.id,
        role="assistant",
        content=response.get("answer", ""),
        refused=bool(response.get("refused")),
    )
    db.session.add(answer)
    db.session.flush()

    citations = []
    for position, item in enumerate(response.get("citations") or [], start=1):
        citation = Citation(
            message_id=answer.id,
            document_title=str(item.get("document") or item.get("document_title") or ""),
            section=item.get("section"),
            page=item.get("page"),
            url=item.get("url"),
            chunk_id=item.get("chunk_id"),
            score=float(item.get("score") or 0.0),
        )
        db.session.add(citation)
        citations.append(
            {
                "n": position,
                "document": citation.document_title,
                "document_title": citation.document_title,
                "section": citation.section,
                "page": citation.page,
                "url": citation.url,
            }
        )
    db.session.commit()

    return api_success(
        {
            "answer": answer.content,
            "refused": answer.refused,
            "citations": citations,
            "message_id": answer.id,
        }
    )


@bp.get("/chat/sessions/<int:session_id>/messages")
@api_auth_required
def chat_messages(session_id: int):
    """Riwayat pesan satu sesi chat."""
    session = db.session.get(ChatSession, session_id)
    if session is None:
        return api_error("NOT_FOUND", "Sesi chat tidak ditemukan", status=404)
    if session.user_id != _current_api_user().id:
        return api_error("FORBIDDEN", "Sesi chat bukan milik Anda", status=403)
    rows = (
        ChatMessage.query.filter_by(session_id=session_id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )
    return api_success(
        {
            "items": [
                {
                    "id": row.id,
                    "role": row.role,
                    "content": row.content,
                    "refused": row.refused,
                    "created_at": row.created_at.isoformat() if row.created_at else None,
                    "citations": [citation.to_dict() for citation in row.citations],
                }
                for row in rows
            ]
        }
    )


# ---------------------------------------------------------------------------
# Dashboard & evaluasi
# ---------------------------------------------------------------------------


@bp.get("/dashboard/umap")
@api_auth_required
def dashboard_umap():
    """Koordinat 2D produk hasil clustering."""
    products = (
        Product.query.filter(Product.umap_x.isnot(None), Product.umap_y.isnot(None))
        .limit(500)
        .all()
    )
    traces = []
    clusters: dict[int, list[Product]] = {}
    for product in products:
        clusters.setdefault(product.cluster_id or 0, []).append(product)
    for cluster_id, items in sorted(clusters.items()):
        traces.append(
            {
                "type": "scatter",
                "mode": "markers",
                "name": f"Cluster {cluster_id}",
                "x": [item.umap_x for item in items],
                "y": [item.umap_y for item in items],
                "text": [item.name for item in items],
            }
        )
    return api_success({"traces": traces, "message": None if traces else "Belum ada data UMAP."})


@bp.get("/dashboard/sugar-distribution")
@api_auth_required
def dashboard_sugar():
    """Distribusi gula per kategori produk."""
    rows = (
        db.session.query(Product.category, NutritionFact.sugar_g)
        .join(Product, Product.id == NutritionFact.product_id)
        .filter(NutritionFact.sugar_g.isnot(None))
        .all()
    )
    categories: dict[str, list[float]] = {}
    for category, sugar in rows:
        categories.setdefault(category or "lainnya", []).append(float(sugar))
    return api_success(
        {
            "labels": sorted(categories),
            "values": [round(sum(values) / len(values), 2) for values in categories.values()],
            "counts": {key: len(value) for key, value in categories.items()},
            "message": None if rows else "Belum ada data gula.",
        }
    )


@bp.get("/dashboard/radar")
@api_auth_required
def dashboard_radar():
    """Profil gizi rata-rata produk yang diminta (ids=1,2,3)."""
    raw_ids = request.args.get("ids", "")
    try:
        ids = [int(value) for value in raw_ids.split(",") if value.strip()][:20]
    except ValueError:
        return api_error("VALIDATION_ERROR", "ids harus berupa daftar angka", status=400)
    query = db.session.query(Product).join(NutritionFact, NutritionFact.product_id == Product.id)
    if ids:
        query = query.filter(Product.id.in_(ids))
    else:
        query = query.filter(Product.source == "demo")
    products = query.limit(20).all()

    traces = []
    for product in products:
        fact = product.nutrition_facts
        values = [float(getattr(fact, field, 0) or 0) for _, field, _ in RADAR_DIMS]
        normalized = [
            round(min(value / maximum * 100, 100), 1)
            for value, (_, _, maximum) in zip(values, RADAR_DIMS)
        ]
        theta = [label for label, _, _ in RADAR_DIMS]
        traces.append(
            {
                "type": "scatterpolar",
                "r": normalized + [normalized[0]],
                "theta": theta + [theta[0]],
                "fill": "toself",
                "name": product.name,
            }
        )
    return api_success({"traces": traces, "message": None if traces else "Belum ada data radar."})


@bp.get("/dashboard/scan-trend")
@api_auth_required
def dashboard_trend():
    """Tren jumlah scan 30 hari terakhir."""
    from sqlalchemy import String, cast

    day = cast(func.date(Scan.created_at), String)
    rows = (
        db.session.query(day.label("day"), func.count(Scan.id))
        .filter(Scan.user_id == _current_api_user().id)
        .group_by(day)
        .order_by(day)
        .all()
    )
    return api_success(
        {"labels": [str(row[0]) for row in rows], "values": [row[1] for row in rows]}
    )


@bp.get("/evaluation")
@api_auth_required
def evaluation():
    """Ringkasan metrik evaluasi komponen terbaru."""
    rows = EvalRun.query.order_by(EvalRun.created_at.desc()).all()
    result: dict[str, dict] = {}
    for row in rows:
        result.setdefault(
            row.component,
            {
                "component": row.component,
                "metrics": row.metrics or {},
                "dataset_version": row.dataset_version,
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "notes": row.notes,
            },
        )
    return api_success({"evaluations": result})


@bp.get("/health")
def health():
    """Health check untuk load balancer/docker."""
    db_status = "ok"
    try:
        db.session.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover
        db_status = "error"
        logger.warning("Database health check gagal: %s", exc)
    return api_success(
        {
            "status": "ok" if db_status == "ok" else "degraded",
            "app": "CekLabel",
            "version": "1.0.0",
            "database": db_status,
        }
    )


@bp.post("/scoring/score")
def scoring_score():
    """Hitung skor personal tanpa menyimpan scan (endpoint utilitas)."""
    data = _json()
    nutrition = data.get("nutrition") or {}
    ingredients = data.get("ingredients") or ""
    profile = data.get("profile") or {}
    if not isinstance(nutrition, dict) or not isinstance(profile, dict):
        return api_error("VALIDATION_ERROR", "nutrition dan profile harus berupa objek", status=400)
    from app.services.scoring_service import calculate_score

    return api_success(calculate_score(nutrition, ingredients, profile).to_dict())
