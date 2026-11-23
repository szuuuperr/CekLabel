"""Rekomendasi produk alternatif dengan skor personal lebih baik."""

from __future__ import annotations

import logging
from typing import Any

from app.extensions import db
from app.models.product import NutritionFact, Product, ProductIngredient
from app.models.scan import Scan, ScanResult
from app.services.scoring_service import ScoringResult, calculate_score

logger = logging.getLogger(__name__)


def _profile_dict(user) -> dict[str, Any]:
    if user is None:
        return {}
    profile = user.health_profile
    if profile is None:
        return {}
    return {
        "allergens": profile.allergens or [],
        "conditions": profile.conditions or [],
        "daily_sugar_limit_g": profile.daily_sugar_limit_g,
        "daily_sodium_limit_mg": profile.daily_sodium_limit_mg,
        "child_age_years": profile.child_age_years,
    }


def _ingredient_text(product: Product) -> str:
    return ", ".join(
        item.raw_text for item in (product.product_ingredients or []) if item.raw_text
    )


def _nutrition_dict(product: Product) -> dict[str, Any]:
    fact = product.nutrition_facts
    return {key: getattr(fact, key, None) for key in (
        "energy_kcal", "fat_g", "sat_fat_g", "protein_g", "carbs_g",
        "sugar_g", "sodium_mg", "fiber_g",
    )} if fact else {}


def _reason(current: ScoringResult, alternative: ScoringResult, product: Product) -> str:
    diff = alternative.score - current.score
    parts = []
    if diff > 0:
        parts.append(f"Skor {diff} poin lebih tinggi")
    if (alternative.flags.get("sugar_level") in (None, "normal")) and current.flags.get("sugar_level") in ("high", "very_high"):
        parts.append("gula per sajian lebih rendah")
    if (alternative.flags.get("sodium_level") in (None, "normal")) and current.flags.get("sodium_level") in ("high", "very_high"):
        parts.append("natrium lebih rendah")
    if alternative.flags.get("fiber_level") == "good":
        parts.append("serat lebih baik")
    if not parts:
        parts.append("profil gizi lebih sesuai dengan profil Anda")
    return "; ".join(parts).capitalize() + "."


def get_recommendations(scan: Scan | int, limit: int = 4, persist: bool = True) -> list[dict[str, Any]]:
    """Cari 3-5 alternatif dari klaster sama/terdekat dengan skor lebih baik."""
    if isinstance(scan, int):
        scan = db.session.get(Scan, scan)
    if scan is None:
        return []

    current_product = scan.product
    current_result = scan.result
    profile = _profile_dict(scan.user)

    current_score_value = current_result.score if current_result and current_result.score is not None else None
    if current_score_value is None:
        extracted = (current_result.extracted_json or {}) if current_result else {}
        current_scoring = calculate_score(
            extracted.get("nutrition") or {},
            extracted.get("ingredients_raw", ""),
            profile,
        )
    else:
        current_scoring = ScoringResult(
            score=current_score_value,
            category=current_result.category or "Hati-hati",
            color="warning",
            flags=current_result.flags or {},
        )

    query = db.session.query(Product).join(NutritionFact, NutritionFact.product_id == Product.id)
    if current_product:
        query = query.filter(Product.id != current_product.id)
        if current_product.category:
            query = query.filter(Product.category == current_product.category)

    candidates = query.limit(200).all()
    scored: list[tuple[int, float, dict[str, Any]]] = []
    cluster_id = current_product.cluster_id if current_product else None

    for product in candidates:
        result = calculate_score(_nutrition_dict(product), _ingredient_text(product), profile)
        if result.allergen_match:
            continue
        if current_score_value is not None and result.score <= current_score_value:
            continue
        closeness = 0.0
        if cluster_id is not None and product.cluster_id == cluster_id:
            closeness = 1.0
        elif cluster_id is not None and product.umap_x is not None and current_product.umap_x is not None:
            closeness = -abs(product.umap_x - current_product.umap_x)
        scored.append(
            (
                result.score,
                closeness,
                {
                    "product_id": product.id,
                    "product_name": product.name,
                    "brand": product.brand,
                    "category": product.category,
                    "score": result.score,
                    "category_score": result.category,
                    "reason": _reason(current_scoring, result, product),
                    "cluster_id": product.cluster_id,
                    "sugar_g": product.nutrition_facts.sugar_g if product.nutrition_facts else None,
                },
            )
        )

    scored.sort(key=lambda item: (-item[1], -item[0]))
    recommendations = [item[2] for item in scored[:limit]]

    if persist and scan.result is not None:
        from app.models.scan import Recommendation

        Recommendation.query.filter_by(scan_id=scan.id).delete()
        for rank, item in enumerate(recommendations, start=1):
            db.session.add(
                Recommendation(
                    scan_id=scan.id,
                    alt_product_id=item["product_id"],
                    alt_score=item["score"],
                    rank=rank,
                    reason=item["reason"],
                )
            )
        db.session.commit()

    return recommendations


def get_recommendations_for_product(product: Product, profile: dict | None = None, limit: int = 4) -> list[dict]:
    """Versi tanpa Scan (dipakai endpoint perbandingan produk)."""
    profile = profile or {}
    current = calculate_score(_nutrition_dict(product), _ingredient_text(product), profile)
    candidates = (
        db.session.query(Product)
        .filter(Product.id != product.id)
        .join(NutritionFact, NutritionFact.product_id == Product.id)
        .limit(200)
        .all()
    )
    result = []
    for candidate in candidates:
        scoring = calculate_score(_nutrition_dict(candidate), _ingredient_text(candidate), profile)
        if scoring.allergen_match or scoring.score <= current.score:
            continue
        result.append(
            {
                "product_id": candidate.id,
                "product_name": candidate.name,
                "brand": candidate.brand,
                "category": candidate.category,
                "score": scoring.score,
                "reason": _reason(current, scoring, candidate),
            }
        )
    result.sort(key=lambda x: -x["score"])
    return result[:limit]
