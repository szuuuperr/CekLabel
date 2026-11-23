"""Mesin skor personal berbasis aturan (PRD bab 11).

Prinsip:
* transparan -- setiap penalti/bonus memiliki ``factor``, ``impact``, ``detail``;
* aman terlebih dahulu -- alergen yang cocok dengan profil meng-override skor;
* dapat dikonfigurasi -- ambang batas dibaca dari ``app.config``.

Contoh pemakaian::

    result = calculate_score(
        nutrition={"sugar_g": 18, "sodium_mg": 400},
        ingredients_text="air, gula, sirup fruktosa, natrium benzoat",
        health_profile={"allergens": ["susu"], "conditions": ["diabetes"]},
    )
    result.score, result.category, result.to_dict()
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from app.ml.dictionaries.ingredient_dict import (
    allergen_types_from_text,
    find_terms,
    normalize_term,
)

logger = logging.getLogger(__name__)

# Ambang batas pendukung (angka gizi per sajian)
SAT_FAT_HIGH_THRESHOLD = 5.0
FIBER_GOOD_THRESHOLD = 3.0
PROTEIN_GOOD_THRESHOLD = 5.0

# Label faktor yang dipakai di UI/API
FACTOR_LABELS = {
    "allergen_match": "Alergen cocok dengan profil",
    "allergen_trace": "Jejak alergen (dapat mengandung)",
    "gula_per_sajian": "Gula per sajian",
    "gula_tersembunyi": "Gula tersembunyi",
    "pemanis_buatan": "Pemanis buatan",
    "pengawet": "Pengawet",
    "natrium": "Natrium",
    "lemak_jenuh": "Lemak jenuh",
    "serat": "Serat",
    "protein": "Protein",
}


@dataclass
class ScoringResult:
    """Hasil lengkap penilaian sebuah produk."""

    score: int
    category: str
    color: str
    allergen_match: bool = False
    matched_allergens: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    factors: list[dict[str, Any]] = field(default_factory=list)
    flags: dict[str, Any] = field(default_factory=dict)
    penalties: dict[str, int] = field(default_factory=dict)
    bonuses: dict[str, int] = field(default_factory=dict)
    raw_score_before_clamp: int = 100

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.score,
            "score": self.score,
            "category": self.category,
            "color": self.color,
            "allergen_match": self.allergen_match,
            "matched_allergens": self.matched_allergens,
            "reasons": self.factors or self.reasons,
            "reason_texts": self.reasons,
            "flags": self.flags,
            "penalties": self.penalties,
            "bonuses": self.bonuses,
        }


def _rules() -> dict:
    """Ambil aturan skor dari konfigurasi aplikasi (atau default)."""
    try:
        from flask import current_app

        if current_app:
            return current_app.config.get("SCORING_RULES", {})
    except RuntimeError:
        pass
    from app.config import Config

    return Config.SCORING_RULES


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def _categorize(score: int) -> tuple[str, str]:
    """Kategori & warna berdasarkan skor 0-100."""
    try:
        from flask import current_app

        categories = current_app.config.get("SCORE_CATEGORIES")
    except RuntimeError:
        categories = None
    categories = categories or (
        (70, "Aman", "success"),
        (40, "Hati-hati", "warning"),
        (0, "Sebaiknya dihindari", "danger"),
    )
    for threshold, label, color in categories:
        if score >= threshold:
            return label, color
    return "Sebaiknya dihindari", "danger"


def _tiered_penalty(value: float, limit: float, tiers: list[tuple[float, int]]) -> int:
    """Pilih penalti bertingkat berdasarkan rasio value/limit."""
    if limit <= 0 or value <= 0:
        return 0
    ratio = value / limit
    for upper_bound, penalty in tiers:
        if ratio <= upper_bound:
            return int(penalty)
    return int(tiers[-1][1])


def _check_allergens(ingredients_text: str, user_allergens: list[str]) -> list[str]:
    """Cocokkan alergen profil dengan teks/kamus bahan."""
    normalized = normalize_term(ingredients_text)
    detected = set(allergen_types_from_text(normalized))
    matched: list[str] = []
    for allergen in user_allergens or []:
        key = normalize_term(str(allergen))
        if not key:
            continue
        if key in detected:
            matched.append(str(allergen))
            continue
        for term in [key, *find_terms(key, group="alergen")]:
            if len(term) >= 3 and normalize_term(term) in normalized:
                matched.append(str(allergen))
                break
    return sorted(set(matched))


def calculate_score(
    nutrition: dict[str, Any] | None,
    ingredients_text: str | list[str],
    health_profile: dict[str, Any] | None = None,
) -> ScoringResult:
    """Hitung skor personal 0-100 beserta alasan transparan."""
    rules = _rules()
    nutrition = nutrition or {}
    health_profile = health_profile or {}

    if isinstance(ingredients_text, (list, tuple, set)):
        ingredients_combined = ", ".join(str(x) for x in ingredients_text)
    else:
        ingredients_combined = str(ingredients_text or "")
    ingredients_normalized = normalize_term(ingredients_combined)

    allergens = [str(a) for a in (health_profile.get("allergens") or []) if a]
    conditions = {str(c).lower() for c in (health_profile.get("conditions") or []) if c}
    has_diabetes = bool({"diabetes", "prediabetes", "diabetes tipe 2"} & conditions)
    has_hypertension = "hipertensi" in conditions
    child_age = health_profile.get("child_age_years")
    has_child = child_age is not None and str(child_age) not in ("", "0")

    sugar_limit = _safe_float(
        health_profile.get("daily_sugar_limit_g"),
        _safe_float(rules.get("DEFAULT_DAILY_SUGAR_LIMIT_G", 50.0), 50.0),
    ) or 50.0
    sodium_limit = _safe_float(
        health_profile.get("daily_sodium_limit_mg"),
        _safe_float(rules.get("DEFAULT_DAILY_SODIUM_LIMIT_MG", 2000.0), 2000.0),
    ) or 2000.0

    score = 100
    factors: list[dict[str, Any]] = []
    reasons: list[str] = []
    flags: dict[str, Any] = {}
    penalties: dict[str, int] = {}
    bonuses: dict[str, int] = {}

    def add(factor: str, impact: int, detail: str, bucket: dict[str, int] | None = None) -> None:
        nonlocal score
        score += impact
        factors.append(
            {
                "factor": factor,
                "label": FACTOR_LABELS.get(factor, factor),
                "impact": impact,
                "detail": detail,
            }
        )
        reasons.append(detail)
        if bucket is not None:
            bucket[factor] = bucket.get(factor, 0) + impact

    # ------------------------------------------------------------------
    # Flag deteksi bahan (dipakai UI dan laporan)
    # ------------------------------------------------------------------
    hidden_sugar_terms = find_terms(ingredients_normalized, group="gula")
    sweetener_terms = find_terms(ingredients_normalized, group="pemanis")
    preservative_terms = find_terms(ingredients_normalized, group="pengawet")
    color_terms = find_terms(ingredients_normalized, group="pewarna")
    allergen_terms = allergen_types_from_text(ingredients_normalized)

    flags.update(
        {
            "hidden_sugars": hidden_sugar_terms,
            "artificial_sweeteners": sweetener_terms,
            "preservatives": preservative_terms,
            "colors": color_terms,
            "detected_allergens": allergen_terms,
        }
    )

    statement_text = normalize_term(
        str(nutrition.get("allergen_statements", ""))
        + " "
        + str(nutrition.get("allergen_warning", ""))
        + " "
        + ingredients_normalized
    )
    trace_hits = [
        allergen
        for allergen in allergens
        if "dapat mengandung" in statement_text and normalize_term(allergen) in statement_text
    ]
    matched = _check_allergens(ingredients_normalized, allergens)

    direct_allergen = bool(matched)
    trace_allergen = bool(trace_hits) and not direct_allergen

    # ------------------------------------------------------------------
    # 1. Alergen -> override (aturan paling kuat)
    # ------------------------------------------------------------------
    if direct_allergen:
        flags["allergen_override"] = True
        flags["matched_allergens"] = matched
        detail = (
            "Peringatan utama: mengandung alergen yang sesuai profil Anda ("
            + ", ".join(matched)
            + "). Hindari produk ini dan selalu cek label fisik."
        )
        add("allergen_match", -100, detail, penalties)
        final = 0
        category, color = "Sebaiknya dihindari", "danger"
        return ScoringResult(
            score=final,
            category=category,
            color=color,
            allergen_match=True,
            matched_allergens=matched,
            reasons=reasons,
            factors=factors,
            flags=flags,
            penalties=penalties,
            bonuses=bonuses,
            raw_score_before_clamp=score,
        )

    if trace_hits:
        flags["allergen_trace"] = trace_hits
        add(
            "allergen_trace",
            int(rules.get("allergen_trace_penalty", -25)),
            "Label menyebut 'dapat mengandung " + ", ".join(trace_hits) + "'.",
            penalties,
        )

    # ------------------------------------------------------------------
    # 2. Gula per sajian (penalti bertingkat terhadap batas profil)
    # ------------------------------------------------------------------
    sugar_g = _safe_float(nutrition.get("sugar_g"))
    if sugar_g > 0:
        sugar_penalty = _tiered_penalty(sugar_g, sugar_limit, rules.get("sugar", []))
        if sugar_penalty == 0:
            sugar_penalty = -5
        if sugar_penalty:
            add(
                "gula_per_sajian",
                sugar_penalty,
                f"Mengandung {sugar_g:g} g gula per sajian "
                f"({sugar_g / sugar_limit * 100:.0f}% dari batas harian Anda).",
                penalties,
            )
        flags["sugar_level"] = "very_high" if sugar_g >= sugar_limit * 0.4 else (
            "high" if sugar_g >= sugar_limit * 0.2 else "normal"
        )

    # ------------------------------------------------------------------
    # 3. Gula tersembunyi (≥3 bahan gula)
    # ------------------------------------------------------------------
    min_hidden = int(rules.get("hidden_sugar_min", 3))
    if len(hidden_sugar_terms) >= min_hidden:
        add(
            "gula_tersembunyi",
            int(rules.get("hidden_sugar_penalty", -15)),
            "Terdeteksi " + str(len(hidden_sugar_terms)) + " jenis gula tambahan: "
            + ", ".join(hidden_sugar_terms) + ".",
            penalties,
        )
    elif hidden_sugar_terms:
        reasons.append("Gula tambahan terdeteksi: " + ", ".join(hidden_sugar_terms) + ".")

    # ------------------------------------------------------------------
    # 4. Pemanis buatan
    # ------------------------------------------------------------------
    if sweetener_terms:
        impact = int(
            rules.get(
                "artificial_sweetener_child_penalty" if has_child else "artificial_sweetener_penalty",
                -20 if has_child else -8,
            )
        )
        add(
            "pemanis_buatan",
            impact,
            "Pemanis buatan terdeteksi: " + ", ".join(sweetener_terms) + ".",
            penalties,
        )

    # ------------------------------------------------------------------
    # 5. Pengawet & pewarna
    # ------------------------------------------------------------------
    if preservative_terms:
        add(
            "pengawet",
            int(rules.get("preservative_penalty", -10)),
            "Pengawet terdeteksi: " + ", ".join(preservative_terms) + ".",
            penalties,
        )
    if color_terms:
        reasons.append("Pewarna terdeteksi: " + ", ".join(color_terms) + ".")

    # ------------------------------------------------------------------
    # 6. Natrium
    # ------------------------------------------------------------------
    sodium_mg = _safe_float(nutrition.get("sodium_mg"))
    if sodium_mg > 0:
        sodium_penalty = _tiered_penalty(sodium_mg, sodium_limit, rules.get("sodium", []))
        if has_hypertension and sodium_penalty:
            multiplied = int(
                sodium_penalty * float(rules.get("sodium_hypertension_multiplier", 1.5))
            )
            # Hipertensi: minimal -15, maksimal -25.
            sodium_penalty = max(-25, min(sodium_penalty, -15, multiplied))
        if sodium_penalty:
            add(
                "natrium",
                sodium_penalty,
                f"Natrium {sodium_mg:g} mg per sajian "
                f"({sodium_mg / sodium_limit * 100:.0f}% dari batas harian"
                + (" Anda yang perlu dibatasi karena hipertensi)" if has_hypertension else ")")
                + ".",
                penalties,
            )
        flags["sodium_level"] = "very_high" if sodium_mg >= sodium_limit * 0.4 else (
            "high" if sodium_mg >= sodium_limit * 0.2 else "normal"
        )

    # ------------------------------------------------------------------
    # 7. Lemak jenuh
    # ------------------------------------------------------------------
    sat_fat = _safe_float(nutrition.get("sat_fat_g"))
    if sat_fat >= SAT_FAT_HIGH_THRESHOLD:
        add(
            "lemak_jenuh",
            int(rules.get("sat_fat_penalty", -10)),
            f"Lemak jenuh {sat_fat:g} g per sajian tergolong tinggi.",
            penalties,
        )
        flags["sat_fat_level"] = "high"

    # ------------------------------------------------------------------
    # 8. Bonus serat & protein
    # ------------------------------------------------------------------
    fiber = _safe_float(nutrition.get("fiber_g"))
    if fiber >= FIBER_GOOD_THRESHOLD:
        add("serat", int(rules.get("fiber_bonus", 5)), f"Serat {fiber:g} g per sajian (baik).", bonuses)
        flags["fiber_level"] = "good"

    protein = _safe_float(nutrition.get("protein_g"))
    if protein >= PROTEIN_GOOD_THRESHOLD:
        add(
            "protein",
            int(rules.get("protein_bonus", 3)),
            f"Protein {protein:g} g per sajian (baik).",
            bonuses,
        )
        flags["protein_level"] = "good"

    raw_score = score
    final = max(0, min(100, score))
    category, color = _categorize(final)

    if has_diabetes and sugar_g > 0:
        reasons.insert(0, "Profil diabetes: perhatikan total gula per sajian dan gula tersembunyi.")

    return ScoringResult(
        score=final,
        category=category,
        color=color,
        allergen_match=False,
        matched_allergens=[],
        reasons=reasons,
        factors=factors,
        flags=flags,
        penalties=penalties,
        bonuses=bonuses,
        raw_score_before_clamp=raw_score,
    )


def score_from_scan_result(scan_result_obj, health_profile_obj=None) -> ScoringResult:
    """Wrapper untuk objek SQLAlchemy ``ScanResult`` + ``HealthProfile``."""
    extracted = scan_result_obj.extracted_json or {}
    nutrition_data = extracted.get("nutrition") or extracted.get("nutrition_per_serving") or {}
    ingredients_raw = extracted.get("ingredients_raw", "")
    if not ingredients_raw:
        ingredients_raw = ", ".join(
            item.get("raw", "") for item in (extracted.get("ingredients") or []) if isinstance(item, dict)
        )

    profile_dict: dict[str, Any] = {}
    if health_profile_obj is not None:
        profile_dict = {
            "allergens": health_profile_obj.allergens or [],
            "conditions": health_profile_obj.conditions or [],
            "daily_sugar_limit_g": health_profile_obj.daily_sugar_limit_g,
            "daily_sodium_limit_mg": health_profile_obj.daily_sodium_limit_mg,
            "child_age_years": health_profile_obj.child_age_years,
        }

    return calculate_score(nutrition_data, ingredients_raw, profile_dict)


def compare_scores(result_a: ScoringResult, result_b: ScoringResult) -> dict[str, Any]:
    """Bandingkan dua hasil skor untuk fitur perbandingan."""
    diff = result_a.score - result_b.score
    winner = "a" if diff > 0 else ("b" if diff < 0 else "tie")
    points = []
    for key in ("sugar_level", "sodium_level", "sat_fat_level", "fiber_level", "protein_level"):
        a_val = result_a.flags.get(key, "normal")
        b_val = result_b.flags.get(key, "normal")
        if a_val != b_val:
            rank = {"good": 2, "normal": 1, "high": 0, "very_high": -1}
            points.append(
                {
                    "factor": key,
                    "a_value": a_val,
                    "b_value": b_val,
                    "better": "a" if rank.get(a_val, 1) > rank.get(b_val, 1) else "b",
                }
            )
    return {
        "winner": winner,
        "score_diff": abs(diff),
        "a": result_a.to_dict(),
        "b": result_b.to_dict(),
        "comparison_points": points,
    }
