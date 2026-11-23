"""Ekstraksi terstruktur: LLM → JSON + validasi terhadap teks OCR.

Bila ``LLM_API_KEY`` tidak tersedia, service memakai parser aturan (fallback)
yang tetap menghasilkan skema JSON sesuai Lampiran A PRD. Setiap field yang
tidak dapat diverifikasi terhadap teks OCR ditandai ``verified: false`` dan
masuk ke daftar ``warnings`` agar pengguna dapat mengoreksinya.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

import requests

from app.ml.dictionaries.ingredient_dict import lookup_ingredient, normalize_term
from app.ml.prompts.llm_prompts import (
    EXTRACTION_SYSTEM_PROMPT,
    build_extraction_prompt,
)
from app.services.ner_service import entities_to_ingredients

logger = logging.getLogger(__name__)

NUTRITION_FIELDS = (
    "energy_kcal",
    "fat_g",
    "sat_fat_g",
    "protein_g",
    "carbs_g",
    "sugar_g",
    "sodium_mg",
    "fiber_g",
)

FIELD_PATTERNS: dict[str, tuple[str, ...]] = {
    "energy_kcal": (r"energi\s*(?:total)?", r"energy", r"kalori", r"kkal"),
    "fat_g": (r"lemak\s*(?:total)?(?!\s*jenuh)", r"fat\b"),
    "sat_fat_g": (r"lemak\s*jenuh", r"sat(?:urated)?\s*fat"),
    "protein_g": (r"protein",),
    "carbs_g": (r"karbohidrat", r"carbohydrate", r"karbo"),
    "sugar_g": (r"gula\b(?!\s*tersembunyi)", r"sugar"),
    "sodium_mg": (r"natrium", r"sodium", r"garam"),
    "fiber_g": (r"serat\s*pangan", r"serat", r"fiber"),
}

ALLERGEN_STATEMENT_RE = re.compile(
    r"(mengandung|dapat mengandung|mungkin mengandung)\s*([^,;.\n]+)",
    re.IGNORECASE,
)


@dataclass
class ExtractionResult:
    """Hasil ekstraksi beserta status verifikasi."""

    data: dict[str, Any]
    warnings: list[str] = field(default_factory=list)
    verified_fields: dict[str, bool] = field(default_factory=dict)
    source: str = "rules"

    def to_dict(self) -> dict[str, Any]:
        payload = dict(self.data)
        payload["warnings"] = list(dict.fromkeys([*payload.get("warnings", []), *self.warnings]))
        payload["_verification"] = self.verified_fields
        payload["_source"] = self.source
        return payload


def _value_in_text(value: Any, ocr_text: str) -> bool:
    """Cek apakah nilai numerik muncul di teks OCR."""
    try:
        number = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return False
    lowered = str(ocr_text or "").lower()
    candidates = {
        f"{number:g}",
        f"{number:.0f}",
        str(number).replace(".", ","),
    }
    return any(candidate in lowered for candidate in candidates)


def _strip_json_fences(text: str) -> str:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start >= 0 and end > start:
        cleaned = cleaned[start : end + 1]
    return cleaned


def _parse_amount(line: str) -> tuple[float | None, str | None]:
    """Ambil angka dan satuan dari satu baris nilai gizi."""
    match = re.search(r"(\d+(?:[.,]\d+)?)\s*(kkal|kcal|kj|mg|mcg|g|ml)\b", line, re.IGNORECASE)
    if not match:
        match = re.search(r"(\d+(?:[.,]\d+)?)", line)
    if not match:
        return None, None
    try:
        amount = float(match.group(1).replace(",", "."))
    except ValueError:
        return None, None
    unit = match.group(2).lower() if match.lastindex and match.lastindex >= 2 else None
    return amount, unit


def _empty_data() -> dict[str, Any]:
    return {
        "product_name": None,
        "category": "lainnya",
        "serving": {"size": None, "unit": None, "servings_per_pack": None},
        "ingredients": [],
        "allergen_statements": [],
        "nutrition_per_serving": {key: None for key in NUTRITION_FIELDS},
        "ocr_confidence": None,
        "warnings": [],
    }


def parse_nutrition_text(text: str) -> dict[str, float | None]:
    """Parser fallback: ekstrak nilai gizi per sajian dari teks OCR."""
    result: dict[str, float | None] = {key: None for key in NUTRITION_FIELDS}
    lowered = str(text or "").lower()

    for line in lowered.splitlines():
        line = line.strip()
        if not line:
            continue
        value, unit = _parse_amount(line)
        if value is None:
            continue
        for field_name, patterns in FIELD_PATTERNS.items():
            if not any(re.search(pattern, line) for pattern in patterns):
                continue
            if field_name == "energy_kcal" and unit in {"mg", "g", "ml"}:
                continue
            if field_name in {"sugar_g", "fat_g", "sat_fat_g", "protein_g", "carbs_g", "fiber_g"} and unit == "mg":
                continue
            if field_name == "sodium_mg" and unit in {"g", "ml", "kkal"}:
                continue
            if result[field_name] is None:
                result[field_name] = value
            break

    # Format umum: "Gula 20g, Natrium 35mg" dalam satu baris.
    for field_name, patterns in FIELD_PATTERNS.items():
        if result[field_name] is not None:
            continue
        for pattern in patterns:
            match = re.search(
                pattern + r"[^\d]{0,12}(\d+(?:[.,]\d+)?)\s*(mg|g|kkal|kcal)?",
                lowered,
                re.IGNORECASE,
            )
            if match:
                try:
                    result[field_name] = float(match.group(1).replace(",", "."))
                except ValueError:
                    pass
                break
    return result


def parse_serving(text: str) -> dict[str, Any]:
    """Ekstrak ukuran sajian dan jumlah sajian per kemasan."""
    serving: dict[str, Any] = {"size": None, "unit": None, "servings_per_pack": None}
    lowered = str(text or "").lower()

    match = re.search(
        r"(?:ukuran\s*sajian|sajian\s*per\s*kemasan|serving\s*size|per\s*sajian)[^\d]{0,15}"
        r"(\d+(?:[.,]\d+)?)\s*(ml|g|gram|liter|l)\b",
        lowered,
    )
    if match:
        serving["size"] = float(match.group(1).replace(",", "."))
        unit = match.group(2)
        serving["unit"] = "g" if unit in {"g", "gram"} else unit

    match = re.search(r"(\d+)\s*(?:sajian|servings?)\s*(?:per|/)\s*(?:kemasan|pack|bungkus)", lowered)
    if match:
        serving["servings_per_pack"] = int(match.group(1))
    return serving


def parse_ingredients_text(text: str) -> list[dict[str, Any]]:
    """Parser fallback untuk daftar bahan."""
    lowered = str(text or "")
    marker = re.search(r"informasi\s+(?:nilai\s+)?gizi|nutrition\s+facts", lowered, re.IGNORECASE)
    if marker:
        lowered = lowered[: marker.start()]
    lowered = re.sub(r"^.*?komposisi\s*:?", "", lowered, flags=re.IGNORECASE | re.DOTALL)
    parts = re.split(r"[,;/\n]+|\s+-\s+", lowered)
    ingredients: list[dict[str, Any]] = []
    for part in (part.strip() for part in parts):
        if not part or len(part) < 2:
            continue
        part = re.sub(r"^(?:bahan|ingredients?)\s*:", "", part, flags=re.IGNORECASE).strip()
        if not part:
            continue
        canonical, group, allergen_type = lookup_ingredient(part)
        ingredients.append(
            {
                "raw": part,
                "canonical": canonical or part,
                "group": group or "lain",
                "allergen": allergen_type,
                "verified": True,
            }
        )
    return ingredients


def _extract_allergen_statements(text: str) -> list[dict[str, Any]]:
    rows = []
    for match in ALLERGEN_STATEMENT_RE.finditer(text):
        value = match.group(2).strip(" :-")
        if not value:
            continue
        _, _, allergen_type = lookup_ingredient(value)
        rows.append(
            {
                "statement": match.group(0).strip(),
                "allergen": allergen_type or value,
                "may_contain": "dapat" in match.group(1).lower() or "may" in match.group(1).lower(),
            }
        )
    return rows


def _rules_extract(ocr_text: str) -> dict[str, Any]:
    data = _empty_data()
    data["serving"] = parse_serving(ocr_text)
    data["nutrition_per_serving"].update(parse_nutrition_text(ocr_text))

    ingredients = parse_ingredients_text(ocr_text)
    if not ingredients:
        from app.services.ner_service import NERService

        ingredients = entities_to_ingredients(NERService().recognize(ocr_text))
    data["ingredients"] = ingredients
    data["allergen_statements"] = _extract_allergen_statements(ocr_text)
    return data


def _normalize_extracted(payload: dict[str, Any], ocr_text: str) -> dict[str, Any]:
    """Rapikan payload LLM/parser agar sesuai skema tetap."""
    data = _empty_data()
    data["product_name"] = payload.get("product_name") or None
    data["category"] = payload.get("category") or "lainnya"

    serving = payload.get("serving") or {}
    if isinstance(serving, dict):
        data["serving"] = {
            "size": serving.get("size"),
            "unit": serving.get("unit"),
            "servings_per_pack": serving.get("servings_per_pack"),
        }

    raw_ingredients = payload.get("ingredients") or []
    if isinstance(raw_ingredients, str):
        raw_ingredients = parse_ingredients_text(raw_ingredients)
    for item in raw_ingredients:
        if isinstance(item, str):
            raw, canonical, group = item, None, None
        elif isinstance(item, dict):
            raw = item.get("raw") or item.get("name") or ""
            canonical = item.get("canonical")
            group = item.get("group")
        else:
            continue
        if not raw:
            continue
        fallback_canonical, fallback_group, allergen_type = lookup_ingredient(str(raw))
        data["ingredients"].append(
            {
                "raw": str(raw),
                "canonical": canonical or fallback_canonical or str(raw),
                "group": group or fallback_group or "lain",
                "allergen": allergen_type,
                "verified": bool(item.get("verified", True)) if isinstance(item, dict) else True,
            }
        )

    data["allergen_statements"] = payload.get("allergen_statements") or []
    nutrition = payload.get("nutrition_per_serving") or {}
    if isinstance(nutrition, dict):
        for key in NUTRITION_FIELDS:
            value = nutrition.get(key)
            if value in (None, ""):
                data["nutrition_per_serving"][key] = None
                continue
            try:
                data["nutrition_per_serving"][key] = float(str(value).replace(",", "."))
            except (TypeError, ValueError):
                data["nutrition_per_serving"][key] = None
    data["ocr_confidence"] = payload.get("ocr_confidence")
    data["warnings"] = payload.get("warnings") or []
    return data


class ExtractionService:
    """Facade ekstraksi dengan validasi OCR."""

    def __init__(self, use_llm: bool | None = None) -> None:
        if use_llm is None:
            try:
                import os

                use_llm = bool(os.getenv("LLM_API_KEY"))
            except Exception:
                use_llm = False
        self.use_llm = use_llm

    def _call_llm(self, ocr_text: str, hint: str | None = None) -> dict[str, Any] | None:
        from flask import current_app

        api_key = current_app.config.get("LLM_API_KEY")
        if not api_key:
            return None
        model = current_app.config.get("LLM_MODEL", "gemini-1.5-flash")
        url = current_app.config.get("LLM_API_URL", "")
        timeout = current_app.config.get("LLM_TIMEOUT", 25)
        prompt = build_extraction_prompt(ocr_text)
        try:
            if not url:
                endpoint = (
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}"
                    f":generateContent?key={api_key}"
                )
                response = requests.post(
                    endpoint,
                    json={
                        "systemInstruction": {"parts": [{"text": EXTRACTION_SYSTEM_PROMPT}]},
                        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": 0.0},
                    },
                    timeout=timeout,
                )
            else:
                response = requests.post(
                    url,
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={
                        "model": model,
                        "temperature": 0.0,
                        "messages": [
                            {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
                            {"role": "user", "content": prompt},
                        ],
                    },
                    timeout=timeout,
                )
            response.raise_for_status()
            payload = response.json()
            if "candidates" in payload:
                text = payload["candidates"][0]["content"]["parts"][0]["text"]
            else:
                text = payload["choices"][0]["message"]["content"]
            parsed = json.loads(_strip_json_fences(text))
            return parsed if isinstance(parsed, dict) else None
        except Exception as exc:
            logger.warning("LLM ekstraksi gagal, pakai parser aturan: %s", exc)
            return None

    def extract(self, ocr_text: str, entities: list | None = None, hint: str | None = None) -> ExtractionResult:
        """Ekstrak data dari teks OCR, lalu validasi terhadap teks tersebut.

        ``entities`` dan ``hint`` diterima untuk kompatibilitas dengan pipeline
        lama; keduanya opsional dan tidak mengubah hasil parser aturan.
        """
        ocr_text = str(ocr_text or "")
        payload = self._call_llm(ocr_text, hint=hint) if self.use_llm else None
        source = "llm" if payload else "rules"
        data = _normalize_extracted(payload or _rules_extract(ocr_text), ocr_text)
        if hint and not data.get("product_name"):
            data["product_name"] = hint
        cleaned, warnings, verification = self.validate(data, ocr_text)
        return ExtractionResult(
            data=cleaned,
            warnings=warnings,
            verified_fields=verification,
            source=source,
        )

    def validate(
        self,
        data: dict[str, Any],
        ocr_text: str,
        ocr_tokens: list[dict] | None = None,
    ) -> tuple[dict[str, Any], list[str], dict[str, bool]]:
        """Tandai field yang tidak dapat diverifikasi terhadap teks OCR."""
        warnings: list[str] = []
        verification: dict[str, bool] = {}

        for key, value in (data.get("nutrition_per_serving") or {}).items():
            if value is None:
                verification[key] = False
                continue
            in_text = _value_in_text(value, ocr_text)
            if ocr_tokens:
                in_text = in_text or any(
                    _value_in_text(value, str(token.get("text", ""))) for token in ocr_tokens
                )
            verification[key] = in_text
            if not in_text:
                warnings.append(
                    f"Nilai {key} ({value}) tidak ditemukan di teks OCR; mohon dicek kembali."
                )

        serving = data.get("serving") or {}
        if serving.get("size") is not None:
            verification["serving_size"] = _value_in_text(serving["size"], ocr_text)
            if not verification["serving_size"]:
                warnings.append("Ukuran sajian tidak cocok dengan teks OCR.")

        for item in data.get("ingredients") or []:
            if not isinstance(item, dict):
                continue
            raw = str(item.get("raw", ""))
            verification[f"ingredient:{raw}"] = normalize_term(raw) in normalize_term(ocr_text)

        return data, list(dict.fromkeys(warnings)), verification


_extraction_service: ExtractionService | None = None


def get_extraction_service() -> ExtractionService:
    """Return process-wide extraction service."""
    global _extraction_service
    if _extraction_service is None:
        _extraction_service = ExtractionService()
    return _extraction_service


__all__ = [
    "ExtractionResult",
    "ExtractionService",
    "NUTRITION_FIELDS",
    "parse_ingredients_text",
    "parse_nutrition_text",
    "parse_serving",
    "get_extraction_service",
]
