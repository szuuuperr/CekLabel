"""Plugin-based rule engine for CekLabel Auto.

Rules are plain functions registered with ``@rule(...)``. Adding a rule means
adding a function; the evaluator discovers registered rules automatically.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .models import Product, RuleHit, ScanReport
from .parser import ParsedIngredients, parse_ingredients


RuleFunc = Callable[[Product, ParsedIngredients, dict[str, Any]], RuleHit | dict[str, Any] | None]


@dataclass(slots=True)
class RuleSpec:
    rule_id: str
    label: str
    severity: str
    description: str
    func: RuleFunc


_REGISTRY: dict[str, RuleSpec] = {}


def rule(rule_id: str, *, label: str, severity: str = "warning", description: str = "") -> Callable[[RuleFunc], RuleFunc]:
    """Decorator untuk mendaftarkan fungsi rule ke registry global."""

    def decorator(func: RuleFunc) -> RuleFunc:
        if rule_id in _REGISTRY:
            raise ValueError(f"Rule '{rule_id}' already registered")
        _REGISTRY[rule_id] = RuleSpec(
            rule_id=rule_id,
            label=label,
            severity=severity,
            description=description or (func.__doc__ or "").strip(),
            func=func,
        )
        return func

    return decorator


def registered_rules() -> list[RuleSpec]:
    """Ambil semua rule yang sudah terdaftar."""
    return list(_REGISTRY.values())


def clear_rules() -> None:
    """Hapus semua rule dari registry (dipakai saat testing)."""
    _REGISTRY.clear()


def _coerce_hit(rule_id: str, label: str, severity: str, result: RuleHit | dict[str, Any] | None) -> RuleHit:
    """Ubah hasil rule (dict/RuleHit/None) menjadi objek RuleHit yang seragam."""
    if result is None:
        return RuleHit(rule_id=rule_id, label=label, severity=severity, matched=False, message="Tidak terdeteksi")
    if isinstance(result, RuleHit):
        return result
    return RuleHit(
        rule_id=rule_id,
        label=label,
        severity=result.get("severity", severity),
        matched=bool(result.get("matched", False)),
        message=str(result.get("message", "")),
        evidence=list(result.get("evidence", []) or []),
        score_impact=int(result.get("score_impact", 0) or 0),
    )


def evaluate(product: Product, *, context: dict[str, Any] | None = None) -> ScanReport:
    """Jalankan semua rule terdaftar terhadap satu produk dan hitung skor."""
    ctx = context or {}
    parsed = parse_ingredients(product.ingredients_text)
    hits: list[RuleHit] = []
    score = 100

    for spec in registered_rules():
        try:
            result = spec.func(product, parsed, ctx)
            hit = _coerce_hit(spec.rule_id, spec.label, spec.severity, result)
        except Exception as exc:  # pragma: no cover - defensive
            hit = RuleHit(
                rule_id=spec.rule_id,
                label=spec.label,
                severity="info",
                matched=False,
                message=f"Rule error: {exc}",
            )
        hits.append(hit)
        if hit.matched:
            score += int(hit.score_impact)

    score = max(0, min(100, score))
    return ScanReport(product=product, hits=hits, score=score)


# ---------------------------------------------------------------------------
# Built-in rules
# ---------------------------------------------------------------------------


@rule(
    "gula_tersembunyi",
    label="Gula Tersembunyi",
    severity="warning",
    description="Mendeteksi banyak sumber gula/sinonim gula dalam komposisi.",
)
def _rule_hidden_sugar(product: Product, parsed: ParsedIngredients, ctx: dict[str, Any]) -> dict[str, Any]:
    """Deteksi gula tersembunyi dari sinonim gula atau kadar gula tinggi."""
    sugars = list(parsed.entities.get("hidden_sugars", []))
    threshold = int(ctx.get("hidden_sugar_min", 3))
    sugar_high = product.sugar_g is not None and product.sugar_g >= 15
    matched = len(sugars) >= threshold or sugar_high
    evidence = list(sugars)
    if product.sugar_g is not None:
        evidence.append(f"gula {product.sugar_g:g}g/100g")
    if len(sugars) >= threshold:
        impact = -15
    elif sugar_high:
        impact = -10
    elif sugars:
        impact = -5
    else:
        impact = 0
    matched = matched or bool(sugars)
    return {
        "matched": matched,
        "message": (
            f"Terdeteksi {len(sugars)} sumber gula: {', '.join(sugars)}"
            if sugars
            else "Tidak ada indikasi gula tersembunyi dari komposisi"
        ),
        "evidence": evidence,
        "score_impact": impact,
    }


@rule("alergen", label="Alergen", severity="danger", description="Mendeteksi alergen umum.")
def _rule_allergen(product: Product, parsed: ParsedIngredients, ctx: dict[str, Any]) -> dict[str, Any]:
    """Deteksi alergen umum dan beri penalti lebih besar jika cocok profil user."""
    allergens = parsed.entities.get("allergens", [])
    user_allergens = {str(a).lower().strip() for a in ctx.get("user_allergens", []) if str(a).strip()}
    matched_user = [a for a in allergens if a.lower() in user_allergens] if user_allergens else []
    matched = bool(allergens)
    severity = "danger" if matched_user or matched else "danger"
    impact = -40 if matched_user else (-20 if matched else 0)
    if matched_user:
        msg = f"Alergen cocok dengan profil: {', '.join(matched_user)}"
    elif matched:
        msg = f"Mengandung alergen potensial: {', '.join(allergens)}"
    else:
        msg = "Tidak ada alergen umum terdeteksi"
    return {
        "matched": matched,
        "severity": severity,
        "message": msg,
        "evidence": matched_user or allergens,
        "score_impact": impact,
    }


@rule("pengawet", label="Pengawet", severity="warning", description="Mendeteksi bahan pengawet.")
def _rule_preservative(product: Product, parsed: ParsedIngredients, ctx: dict[str, Any]) -> dict[str, Any]:
    """Deteksi bahan pengawet dalam komposisi."""
    items = parsed.entities.get("preservatives", [])
    return {
        "matched": bool(items),
        "message": f"Pengawet terdeteksi: {', '.join(items)}" if items else "Tidak ada pengawet terdeteksi",
        "evidence": items,
        "score_impact": -10 if items else 0,
    }


@rule("pemanis_buatan", label="Pemanis Buatan", severity="warning", description="Mendeteksi pemanis buatan.")
def _rule_sweetener(product: Product, parsed: ParsedIngredients, ctx: dict[str, Any]) -> dict[str, Any]:
    """Deteksi pemanis buatan; penalti lebih berat untuk mode anak."""
    items = parsed.entities.get("artificial_sweeteners", [])
    child = bool(ctx.get("child_mode"))
    impact = (-20 if child else -8) if items else 0
    return {
        "matched": bool(items),
        "message": f"Pemanis buatan terdeteksi: {', '.join(items)}" if items else "Tidak ada pemanis buatan terdeteksi",
        "evidence": items,
        "score_impact": impact,
    }


@rule("pewarna_buatan", label="Pewarna Buatan", severity="info", description="Mendeteksi pewarna buatan/pewarna tambahan.")
def _rule_color(product: Product, parsed: ParsedIngredients, ctx: dict[str, Any]) -> dict[str, Any]:
    """Deteksi pewarna buatan/tambahan."""
    items = parsed.entities.get("artificial_colors", [])
    return {
        "matched": bool(items),
        "message": f"Pewarna terdeteksi: {', '.join(items)}" if items else "Tidak ada pewarna tambahan terdeteksi",
        "evidence": items,
        "score_impact": -5 if items else 0,
    }


@rule("natrium_tinggi", label="Natrium/Garam Tinggi", severity="warning", description="Mendeteksi garam/natrium tinggi.")
def _rule_sodium(product: Product, parsed: ParsedIngredients, ctx: dict[str, Any]) -> dict[str, Any]:
    """Deteksi natrium/garam tinggi berdasarkan data nutrisi."""
    salt = product.salt_g
    sodium_mg = (salt * 400) if salt is not None else None  # approx sodium mg/100g
    matched = sodium_mg is not None and sodium_mg >= 600
    evidence = [f"garam {salt:g}g/100g", f"natrium ~{sodium_mg:.0f}mg/100g"] if salt is not None else []
    impact = -15 if sodium_mg is not None and sodium_mg >= 900 else (-8 if matched else 0)
    msg = f"Natrium tinggi (~{sodium_mg:.0f}mg/100g)" if matched else "Natrium/garam tidak terindikasi tinggi"
    return {"matched": matched, "message": msg, "evidence": evidence, "score_impact": impact}


@rule("msg_penguat_rasa", label="MSG/Penguat Rasa", severity="info", description="Mendeteksi MSG/penguat rasa.")
def _rule_msg(product: Product, parsed: ParsedIngredients, ctx: dict[str, Any]) -> dict[str, Any]:
    """Deteksi MSG/penguat rasa."""
    items = parsed.entities.get("flavor_enhancers", [])
    return {
        "matched": bool(items),
        "message": f"Penguat rasa terdeteksi: {', '.join(items)}" if items else "Tidak ada penguat rasa terdeteksi",
        "evidence": items,
        "score_impact": -5 if items else 0,
    }


@rule("profil_diabetes", label="Waspada Diabetes", severity="warning", description="Peringatan untuk profil diabetes/gula tinggi.")
def _rule_diabetes(product: Product, parsed: ParsedIngredients, ctx: dict[str, Any]) -> dict[str, Any]:
    """Beri peringatan gula tinggi jika konteks user adalah diabetes."""
    conditions = {str(c).lower() for c in ctx.get("conditions", [])}
    diabetes = "diabetes" in conditions or bool(ctx.get("profile_diabetes"))
    sugar = product.sugar_g
    matched = diabetes and sugar is not None and sugar >= 10
    return {
        "matched": matched,
        "message": (
            f"Profil diabetes: gula {sugar:g}g/100g tergolong tinggi"
            if matched
            else "Tidak ada peringatan diabetes spesifik"
        ),
        "evidence": [f"gula {sugar:g}g/100g"] if sugar is not None else [],
        "score_impact": -15 if matched else 0,
    }