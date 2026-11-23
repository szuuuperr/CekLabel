"""Pengujian mesin skor berbasis aturan."""

from __future__ import annotations

from app.services.scoring_service import calculate_score


def _impact(result, factor: str) -> int:
    for item in result.factors:
        if item["factor"] == factor:
            return int(item["impact"])
    raise AssertionError(f"Faktor {factor} tidak ditemukan: {result.factors}")


def test_baseline_score_is_100():
    result = calculate_score({}, "air", {})
    assert result.score == 100
    assert result.category == "Aman"
    assert result.allergen_match is False


def test_allergen_match_overrides_score():
    result = calculate_score(
        {"sugar_g": 2},
        "air, gula, susu, kasein",
        {"allergens": ["susu"]},
    )
    assert result.score == 0
    assert result.category == "Sebaiknya dihindari"
    assert result.allergen_match is True
    assert "susu" in result.matched_allergens
    assert result.flags["allergen_override"] is True


def test_sugar_tiered_penalty():
    result = calculate_score({"sugar_g": 20}, "air", {})
    assert _impact(result, "gula_per_sajian") == -20
    assert result.score == 80


def test_hidden_sugar_penalty_at_three_sources():
    result = calculate_score(
        {},
        "air, gula, sirup fruktosa, maltodekstrin",
        {},
    )
    assert len(result.flags["hidden_sugars"]) >= 3
    assert _impact(result, "gula_tersembunyi") == -15


def test_artificial_sweetener_child_penalty():
    adult = calculate_score({}, "air, aspartam", {})
    child = calculate_score({}, "air, aspartam", {"child_age_years": 5})
    assert _impact(adult, "pemanis_buatan") == -8
    assert _impact(child, "pemanis_buatan") == -20


def test_hypertension_sodium_penalty_is_capped_at_minus_25():
    result = calculate_score(
        {"sodium_mg": 1000},
        "air",
        {"conditions": ["hipertensi"]},
    )
    assert _impact(result, "natrium") == -25


def test_fiber_and_protein_bonuses():
    result = calculate_score({"fiber_g": 4, "protein_g": 6}, "air", {})
    assert _impact(result, "serat") == 5
    assert _impact(result, "protein") == 3
    assert result.raw_score_before_clamp == 108
    assert result.score == 100


def test_to_dict_contains_transparent_reasons():
    result = calculate_score({"sugar_g": 30}, "air", {})
    payload = result.to_dict()
    assert payload["score"] == result.score
    assert payload["category"] == result.category
    assert any(item["factor"] == "gula_per_sajian" for item in payload["reasons"])
