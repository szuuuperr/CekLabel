"""Celery tasks untuk pipeline pemrosesan scan asinkron.

Task dapat dijalankan oleh worker Redis/Celery maupun secara eager (mode test
atau ketika Celery tidak terpasang) lewat ``task.delay(...)``.
"""

from __future__ import annotations

import functools
import logging
from contextlib import nullcontext
from typing import Any

from flask import has_app_context

from app.extensions import celery, db

logger = logging.getLogger(__name__)


def _context():
    """Pastikan task berjalan di dalam application context Flask."""
    if has_app_context():
        return nullcontext()
    from app import create_app

    return create_app().app_context()


if celery is not None:

    def task(*args, **kwargs):
        return celery.task(*args, **kwargs)

else:  # pragma: no cover - fallback tanpa Celery

    class _TaskShim:
        def __init__(self, function):
            self._function = function
            functools.update_wrapper(self, function)

        def __call__(self, *args, **kwargs):
            with _context():
                return self._function(*args, **kwargs)

        def delay(self, *args, **kwargs):
            return self(*args, **kwargs)

        def apply_async(self, args=None, kwargs=None, **_options):
            return self(*(args or ()), **(kwargs or {}))

    def task(*_args, **_kwargs):
        bind = _kwargs.get("bind", False) or "bind" in _args

        def decorator(function):
            if bind:
                @functools.wraps(function)
                def bound(*args, **kwargs):
                    return function(None, *args, **kwargs)

                return _TaskShim(bound)
            return _TaskShim(function)

        return decorator


# ---------------------------------------------------------------------------
# Helper internal
# ---------------------------------------------------------------------------


def _set_progress(scan, progress: int, message: str) -> None:
    scan.progress = progress
    scan.progress_message = message
    db.session.commit()


def _ocr_text_for_scan(scan) -> tuple[str, float]:
    """Jalankan OCR pada semua gambar scan dan gabungkan hasilnya."""
    from app.services.ocr_service import run_ocr_from_path

    texts: list[str] = []
    confidences: list[float] = []
    for image in sorted(scan.images, key=lambda item: (item.type != "composition", item.id)):
        try:
            result = run_ocr_from_path(image.file_path)
            if result.text:
                texts.append(f"[{image.type}]\n{result.text}")
            if result.confidence:
                confidences.append(float(result.confidence))
        except Exception as exc:  # pragma: no cover
            logger.warning("OCR gagal untuk image_id=%s: %s", image.id, exc)

    confidence = sum(confidences) / len(confidences) if confidences else 0.0
    return "\n\n".join(texts), round(confidence, 3)


def _get_or_create_product(name: str | None, category: str | None):
    from app.models.product import Product

    name = (name or "Produk Tanpa Nama").strip()[:255]
    category = (category or "lainnya").strip()[:60]
    product = Product.query.filter_by(name=name, category=category).first()
    if product is None:
        product = Product(name=name, category=category, source="user")
        db.session.add(product)
        db.session.flush()
    return product


def _persist_extraction(product, extracted: dict[str, Any]) -> None:
    """Simpan bahan dan fakta gizi hasil ekstraksi ke database."""
    from app.ml.dictionaries.ingredient_dict import lookup_ingredient
    from app.models.product import Ingredient, NutritionFact, ProductIngredient

    nutrition = extracted.get("nutrition_per_serving") or {}
    serving = extracted.get("serving") or {}
    fact = product.nutrition_facts
    if fact is None:
        from app.models.product import NutritionFact as Fact

        fact = Fact(product_id=product.id)
        db.session.add(fact)

    for field in (
        "serving_size",
        "serving_unit",
        "servings_per_pack",
        "energy_kcal",
        "fat_g",
        "sat_fat_g",
        "protein_g",
        "carbs_g",
        "sugar_g",
        "sodium_mg",
        "fiber_g",
    ):
        if field in serving and field not in nutrition:
            setattr(fact, field, serving.get(field))
    for field in (
        "energy_kcal",
        "fat_g",
        "sat_fat_g",
        "protein_g",
        "carbs_g",
        "sugar_g",
        "sodium_mg",
        "fiber_g",
    ):
        if nutrition.get(field) is not None:
            setattr(fact, field, nutrition[field])
    if serving.get("size") is not None:
        fact.serving_size = serving["size"]
    if serving.get("unit"):
        fact.serving_unit = str(serving["unit"])[:20]
    if serving.get("servings_per_pack") is not None:
        fact.servings_per_pack = int(serving["servings_per_pack"])

    # Hapus bahan lama bila ada (untuk proses ulang setelah koreksi).
    ProductIngredient.query.filter_by(product_id=product.id).delete()
    for position, item in enumerate(extracted.get("ingredients") or []):
        if not isinstance(item, dict):
            continue
        raw = str(item.get("raw") or "")[:255]
        if not raw:
            continue
        canonical, group, allergen_type = lookup_ingredient(
            item.get("canonical") or raw
        )
        ingredient = Ingredient.query.filter_by(canonical_name=canonical).first()
        if ingredient is None:
            ingredient = Ingredient(
                canonical_name=canonical,
                group=group,
                aliases=[raw],
                allergen_type=allergen_type,
            )
            db.session.add(ingredient)
            db.session.flush()
        db.session.add(
            ProductIngredient(
                product_id=product.id,
                ingredient_id=ingredient.id,
                raw_text=raw,
                position=position,
                confidence=0.9 if item.get("verified", True) else 0.5,
                verified=bool(item.get("verified", True)),
            )
        )


def _profile_dict(scan) -> dict[str, Any]:
    profile = scan.user.health_profile if scan.user else None
    if profile is None:
        return {}
    return {
        "allergens": profile.allergens or [],
        "conditions": profile.conditions or [],
        "daily_sugar_limit_g": profile.daily_sugar_limit_g,
        "daily_sodium_limit_mg": profile.daily_sodium_limit_mg,
        "child_age_years": profile.child_age_years,
    }


# ---------------------------------------------------------------------------
# Task utama
# ---------------------------------------------------------------------------


@task(bind=True, name="app.tasks.process_scan_pipeline")
def process_scan_pipeline(self, scan_id: int, corrected_text: str | None = None):
    """Jalankan seluruh pipeline: OCR → NER → ekstraksi → skor → rekomendasi."""
    from app.models.scan import Scan, ScanResult

    with _context():
        scan = db.session.get(Scan, int(scan_id))
        if scan is None:
            logger.error("Scan %s tidak ditemukan", scan_id)
            return {"error": "scan_not_found"}

        try:
            scan.status = "processing"
            _set_progress(scan, 10, "Menyiapkan gambar")

            # 1. OCR (atau pakai teks hasil koreksi pengguna)
            if corrected_text:
                from app.utils.validators import sanitize_text

                ocr_text = sanitize_text(corrected_text, 20000)
                confidence = 1.0
            else:
                ocr_text, confidence = _ocr_text_for_scan(scan)
            scan.ocr_confidence = confidence
            _set_progress(scan, 35, "Mengenali bahan")

            if not ocr_text.strip():
                raise ValueError("Tidak ada teks yang dapat dibaca dari foto.")

            # 2. NER + 3. Ekstraksi terstruktur + validasi
            from app.services.ner_service import get_ner_service
            from app.services.extraction_service import get_extraction_service

            entities = [e.to_dict() for e in get_ner_service().recognize(ocr_text)]
            hint = None
            if scan.product and scan.product.name != "Produk Tanpa Nama":
                hint = scan.product.name
            extraction = get_extraction_service().extract(ocr_text, entities, hint)
            extracted = extraction.data
            extracted["ocr_confidence"] = confidence
            extracted["ner_entities"] = entities
            extracted["warnings"] = extraction.warnings
            _set_progress(scan, 60, "Mengekstrak informasi gizi")

            # 4. Simpan produk & hasil awal
            product = scan.product or _get_or_create_product(
                extracted.get("product_name"), extracted.get("category")
            )
            scan.product = product
            _persist_extraction(product, extracted)

            result = scan.result
            if result is None:
                result = ScanResult(scan_id=scan.id)
                db.session.add(result)
            result.ocr_text_raw = ocr_text
            result.ocr_text_corrected = corrected_text
            result.extracted_json = extracted
            result.model_versions = {
                "ocr": "easyocr-1.7.2",
                "ner": "dictionary-v1" if entities else "dictionary-v1",
                "extraction": extraction.source,
                "scoring": "rules-v1",
            }
            db.session.commit()
            _set_progress(scan, 75, "Menghitung skor personal")

            # 5. Skor personal
            from app.services.scoring_service import calculate_score

            ingredients_text = ", ".join(
                item.get("raw", "") for item in (extracted.get("ingredients") or [])
                if isinstance(item, dict)
            )
            scoring = calculate_score(
                extracted.get("nutrition_per_serving") or {},
                ingredients_text,
                _profile_dict(scan),
            )
            result.score = scoring.score
            result.category = scoring.category
            result.flags = scoring.flags
            result.reasons = scoring.factors
            db.session.commit()

            # 6. Clustering & rekomendasi (opsional; jangan gagalkan pipeline)
            try:
                from app.services.cluster_service import cluster_products
                from app.services.recommend_service import get_recommendations

                if corrected_text:
                    cluster_products()
                get_recommendations(scan)
            except Exception as exc:  # pragma: no cover
                logger.warning("Clustering/rekomendasi gagal: %s", exc)

            # 7. Selesai / butuh koreksi
            from flask import current_app

            min_confidence = current_app.config.get("OCR_MIN_CONFIDENCE", 0.45)
            if confidence < min_confidence and not corrected_text:
                scan.status = "needs_review"
                scan.progress = 85
                scan.progress_message = "OCR kurang yakin. Silakan koreksi teks sebelum penilaian akhir."
            else:
                scan.status = "done"
                scan.progress = 100
                scan.progress_message = "Selesai"
            from datetime import datetime

            scan.completed_at = datetime.utcnow()
            db.session.commit()

            logger.info("Pipeline scan %s selesai dengan status %s", scan.id, scan.status)
            return {"scan_id": scan.id, "status": scan.status, "score": result.score}

        except Exception as exc:
            db.session.rollback()
            logger.exception("Pipeline scan %s gagal: %s", scan_id, exc)
            scan = db.session.get(Scan, int(scan_id))
            if scan is not None:
                scan.status = "failed"
                scan.progress_message = f"Gagal memproses: {str(exc)[:150]}"
                db.session.commit()
            if getattr(self, "request", None) and getattr(self, "retry", None):
                try:
                    return self.retry(exc=exc, countdown=5, max_retries=2)
                except Exception:
                    pass
            return {"scan_id": scan_id, "status": "failed", "error": str(exc)}


@task(name="app.tasks.run_ocr_step")
def run_ocr_step(scan_id: int) -> dict[str, Any]:
    """Jalankan hanya tahap OCR (dipakai untuk debugging/evaluasi)."""
    from app.models.scan import Scan

    with _context():
        scan = db.session.get(Scan, int(scan_id))
        if scan is None:
            return {"error": "scan_not_found"}
        text, confidence = _ocr_text_for_scan(scan)
        return {"text": text, "confidence": confidence}


@task(name="app.tasks.run_ner_step")
def run_ner_step(text: str) -> list[dict[str, Any]]:
    """Jalankan hanya NER."""
    with _context():
        from app.services.ner_service import get_ner_service

        return [entity.to_dict() for entity in get_ner_service().recognize(text)]


@task(name="app.tasks.run_extraction_step")
def run_extraction_step(text: str) -> dict[str, Any]:
    """Jalankan hanya ekstraksi + validasi."""
    with _context():
        from app.services.extraction_service import get_extraction_service

        return get_extraction_service().extract(text).to_dict()


@task(name="app.tasks.run_scoring_step")
def run_scoring_step(nutrition: dict, ingredients: str, profile: dict | None = None) -> dict:
    """Jalankan hanya mesin skor."""
    with _context():
        from app.services.scoring_service import calculate_score

        return calculate_score(nutrition, ingredients, profile).to_dict()


@task(name="app.tasks.run_cluster_step")
def run_cluster_step() -> dict[str, Any]:
    """Jalankan clustering seluruh produk."""
    with _context():
        from app.services.cluster_service import cluster_products

        return cluster_products()


@task(name="app.tasks.run_recommendation_step")
def run_recommendation_step(scan_id: int) -> list[dict[str, Any]]:
    """Jalankan hanya rekomendasi."""
    from app.models.scan import Scan

    with _context():
        from app.services.recommend_service import get_recommendations

        scan = db.session.get(Scan, int(scan_id))
        return [] if scan is None else get_recommendations(scan)


@task(name="app.tasks.cleanup_failed_scan")
def cleanup_failed_scan(scan_id: int) -> dict[str, Any]:
    """Hapus file gambar scan yang gagal untuk menghemat penyimpanan."""
    import os

    from app.models.scan import Scan

    with _context():
        scan = db.session.get(Scan, int(scan_id))
        if scan is None:
            return {"deleted": False}
        for image in scan.images:
            try:
                if os.path.exists(image.file_path):
                    os.remove(image.file_path)
            except OSError:  # pragma: no cover
                logger.warning("Gagal menghapus %s", image.file_path)
        return {"deleted": True, "scan_id": scan_id}
