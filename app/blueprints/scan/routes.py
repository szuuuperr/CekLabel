"""Route untuk unggah foto, koreksi OCR, hasil, riwayat, dan feedback."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta

from flask import (
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user, login_required

from app.blueprints.scan import scan_bp
from app.blueprints.scan.forms import FeedbackForm, OCRCorrectionForm, ScanFilterForm, ScanUploadForm
from app.extensions import db
from app.models.product import Product
from app.models.scan import Feedback, Recommendation, Scan, ScanImage, ScanResult
from app.utils.image_utils import decode_camera_image, save_uploaded_image
from app.utils.validators import normalize_category, sanitize_text

logger = logging.getLogger(__name__)


def _get_scan_or_404(scan_id: int) -> Scan:
    scan = db.session.get(Scan, int(scan_id))
    if scan is None:
        abort(404)
    if scan.user_id != current_user.id:
        abort(403)
    return scan


def _ingredient_rows(scan: Scan) -> list[dict]:
    product = scan.product
    if product is None:
        extracted = (scan.result.extracted_json or {}) if scan.result else {}
        return [
            {
                "raw_text": item.get("raw", ""),
                "canonical": item.get("canonical"),
                "group": item.get("group"),
                "confidence": None,
                "verified": item.get("verified", True),
            }
            for item in (extracted.get("ingredients") or [])
            if isinstance(item, dict)
        ]

    rows = []
    for item in product.product_ingredients or []:
        rows.append(
            {
                "raw_text": item.raw_text,
                "canonical": item.ingredient.canonical_name if item.ingredient else None,
                "group": item.ingredient.group if item.ingredient else "lain",
                "allergen_type": item.ingredient.allergen_type if item.ingredient else None,
                "confidence": round(item.confidence, 2) if item.confidence is not None else None,
                "verified": item.verified,
            }
        )
    return rows


def _nutrition_dict(scan: Scan) -> dict:
    product = scan.product
    if product is not None and product.nutrition_facts is not None:
        return product.nutrition_facts.to_dict()

    extracted = (scan.result.extracted_json or {}) if scan.result else {}
    nutrition = dict(extracted.get("nutrition_per_serving") or {})
    serving = dict(extracted.get("serving") or {})
    nutrition["serving_size"] = serving.get("size")
    nutrition["serving_unit"] = serving.get("unit")
    nutrition["servings_per_pack"] = serving.get("servings_per_pack")
    return nutrition


def _alternatives_for_scan(scan: Scan, limit: int = 4) -> list[dict]:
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
                    "brand": product.brand if product else None,
                    "score": item.alt_score,
                    "reason": item.reason,
                    "category": product.category if product else None,
                }
            )
        return rows

    try:
        from app.services.recommend_service import get_recommendations

        return get_recommendations(scan, limit=limit, persist=True)
    except Exception as exc:  # pragma: no cover
        logger.warning("Gagal membuat rekomendasi: %s", exc)
        return []


# ---------------------------------------------------------------------------
# Unggah & pemrosesan
# ---------------------------------------------------------------------------


@scan_bp.route("/new", methods=["GET", "POST"])
@login_required
def new():
    """Form unggah foto label (1-3 foto)."""
    form = ScanUploadForm()

    if form.validate_on_submit():
        upload_folder = current_app.config["UPLOAD_FOLDER"]
        saved_paths: list[tuple[str, str]] = []

        try:
            files = [f for f in request.files.getlist("image") if f and f.filename]
            for storage in files[: current_app.config.get("MAX_IMAGES_PER_SCAN", 3)]:
                path = save_uploaded_image(storage, upload_folder, str(current_user.id))
                saved_paths.append((path, "composition"))

            camera_data = (form.camera_data.data or "").strip()
            if camera_data and len(saved_paths) < current_app.config.get("MAX_IMAGES_PER_SCAN", 3):
                saved_paths.append(
                    (decode_camera_image(camera_data, upload_folder), "composition")
                )

            if not saved_paths:
                raise ValueError("Pilih minimal satu foto label.")
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            return render_template("scan/new.html", form=form, title="Scan Label Baru")

        hint = sanitize_text(form.product_name_hint.data or "", 200)
        product = None
        if hint:
            product = Product(name=hint, category="lainnya", source="user")
            db.session.add(product)
            db.session.flush()

        scan = Scan(
            user_id=current_user.id,
            product_id=product.id if product else None,
            status="queued",
            progress=0,
            progress_message="Menunggu antrean",
        )
        db.session.add(scan)
        db.session.flush()

        for path, image_type in saved_paths:
            db.session.add(
                ScanImage(
                    scan_id=scan.id,
                    file_path=path,
                    original_name=os.path.basename(path),
                    type=image_type,
                )
            )
        db.session.commit()

        from app.tasks import process_scan_pipeline

        process_scan_pipeline.delay(scan.id)

        flash("Foto diterima. CekLabel sedang membaca label kamu...", "info")
        return redirect(url_for("scan.result", id=scan.id))

    return render_template("scan/new.html", form=form, title="Scan Label Baru")


@scan_bp.route("/images/<int:image_id>")
@login_required
def serve_image(image_id: int):
    """Sajikan foto privat hanya untuk pemilik scan."""
    image = db.session.get(ScanImage, int(image_id))
    if image is None:
        abort(404)
    scan = db.session.get(Scan, image.scan_id)
    if scan is None or scan.user_id != current_user.id:
        abort(403)
    if not os.path.exists(image.file_path):
        abort(404)
    return send_file(image.file_path)


# ---------------------------------------------------------------------------
# Hasil & status
# ---------------------------------------------------------------------------


@scan_bp.route("/<int:id>")
@login_required
def result(id: int):
    """Halaman hasil scan (bahan, gizi, flag, skor, alternatif)."""
    scan = _get_scan_or_404(id)
    result_obj = scan.result

    flags = dict(result_obj.flags or {}) if result_obj else {}
    reasons = list(result_obj.reasons or []) if result_obj else []
    score = result_obj.score if result_obj else None
    category = result_obj.category if result_obj else None

    return render_template(
        "scan/result.html",
        scan=scan,
        result=result_obj,
        product=scan.product,
        nutrition=_nutrition_dict(scan),
        ingredients=_ingredient_rows(scan),
        flags=flags,
        reasons=reasons,
        score=score,
        category=category,
        alternatives=_alternatives_for_scan(scan) if scan.status in {"done", "needs_review"} else [],
        feedback_form=FeedbackForm(),
        title="Hasil Scan",
    )


@scan_bp.route("/<int:id>/status")
@login_required
def status(id: int):
    """Endpoint polling progres pipeline."""
    scan = _get_scan_or_404(id)
    return jsonify(
        {
            "scan_id": scan.id,
            "status": scan.status,
            "progress": scan.progress or 0,
            "message": scan.progress_message,
            "score": scan.result.score if scan.result else None,
        }
    )


# ---------------------------------------------------------------------------
# Koreksi OCR
# ---------------------------------------------------------------------------


@scan_bp.route("/<int:id>/correct", methods=["GET", "POST"])
@login_required
def correct(id: int):
    """Edit teks hasil OCR sebelum penilaian ulang."""
    scan = _get_scan_or_404(id)
    result_obj = scan.result
    form = OCRCorrectionForm()

    if request.method == "GET":
        extracted = (result_obj.extracted_json or {}) if result_obj else {}
        ingredients = ", ".join(
            item.get("raw", "")
            for item in (extracted.get("ingredients") or [])
            if isinstance(item, dict)
        )
        form.ingredients_text.data = ingredients or (result_obj.ocr_text_raw if result_obj else "")
        form.nutrition_text.data = (
            "\n".join(
                f"{key.replace('_', ' ').title()}: {value}"
                for key, value in (extracted.get("nutrition_per_serving") or {}).items()
                if value is not None
            )
            if result_obj
            else ""
        )
        form.scan_id.data = str(scan.id)

    if form.validate_on_submit():
        corrected = (
            "KOMPOSISI:\n"
            + sanitize_text(form.ingredients_text.data or "", 10000)
            + "\n\nINFORMASI NILAI GIZI:\n"
            + sanitize_text(form.nutrition_text.data or "", 5000)
        )
        scan.status = "processing"
        scan.progress = 0
        scan.progress_message = "Memproses ulang dengan koreksi Anda"
        db.session.commit()

        from app.tasks import process_scan_pipeline

        process_scan_pipeline.delay(scan.id, corrected_text=corrected)

        flash("Koreksi disimpan. Produk sedang dinilai ulang.", "success")
        return redirect(url_for("scan.result", id=scan.id))

    return render_template(
        "scan/correct.html",
        form=form,
        scan=scan,
        images=scan.images,
        result=result_obj,
        title="Koreksi Teks OCR",
    )


# ---------------------------------------------------------------------------
# Riwayat, alternatif, feedback, hapus
# ---------------------------------------------------------------------------


@scan_bp.route("/history")
@login_required
def history():
    """Daftar scan milik pengguna dengan filter & pencarian."""
    form = ScanFilterForm()
    query = Scan.query.filter_by(user_id=current_user.id)
    q = (request.args.get("q") or "").strip()

    if q:
        like = f"%{q}%"
        query = query.filter(
            db.or_(
                Scan.id.cast(db.String).like(like),
                Scan.product.has(Product.name.like(like)),
            )
        )

    category = normalize_category(request.args.get("category"))
    if category:
        query = query.filter(Scan.result.has(ScanResult.category == category))

    date_range = request.args.get("date_range", "")
    if date_range in {"7d", "30d", "90d"}:
        days = {"7d": 7, "30d": 30, "90d": 90}[date_range]
        query = query.filter(Scan.created_at >= datetime.utcnow() - timedelta(days=days))

    page = request.args.get("page", 1, type=int)
    pagination = query.order_by(Scan.created_at.desc()).paginate(
        page=page, per_page=10, error_out=False
    )

    form.category.data = request.args.get("category", "")
    form.date_range.data = date_range

    return render_template(
        "scan/history.html",
        scans=pagination.items,
        pagination=pagination,
        form=form,
        title="Riwayat Scan",
    )


@scan_bp.route("/<int:id>/alternatives")
@login_required
def alternatives(id: int):
    """Halaman rekomendasi produk alternatif."""
    scan = _get_scan_or_404(id)
    return render_template(
        "scan/alternatives.html",
        scan=scan,
        product=scan.product,
        alternatives=_alternatives_for_scan(scan, limit=8),
        title="Alternatif Produk",
    )


@scan_bp.route("/<int:id>/feedback", methods=["POST"])
@login_required
def feedback(id: int):
    """Simpan umpan balik pengguna (Could priority)."""
    scan = _get_scan_or_404(id)
    form = FeedbackForm()
    if form.validate_on_submit():
        try:
            item = Feedback(
                scan_id=scan.id,
                user_id=current_user.id,
                rating=int(form.rating.data),
                comment=sanitize_text(form.comment.data or "", 500),
            )
            db.session.add(item)
            db.session.commit()
            flash("Terima kasih atas umpan baliknya!", "success")
        except Exception as exc:  # pragma: no cover
            db.session.rollback()
            logger.warning("Gagal menyimpan feedback: %s", exc)
            flash("Umpan balik gagal disimpan.", "danger")
    else:
        flash("Mohon pilih penilaian terlebih dahulu.", "warning")
    return redirect(url_for("scan.result", id=scan.id))


@scan_bp.route("/<int:id>/delete", methods=["POST"])
@login_required
def delete(id: int):
    """Hapus scan beserta foto privatnya."""
    scan = _get_scan_or_404(id)
    paths = [image.file_path for image in scan.images]

    db.session.delete(scan)
    db.session.commit()

    for path in paths:
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:  # pragma: no cover
            logger.warning("Gagal menghapus file %s", path)

    flash("Scan berhasil dihapus.", "info")
    return redirect(url_for("scan.history"))
