"""Ingredient parser for label composition text.

The parser normalizes raw ingredient strings, splits them into tokens, and
detects known entities (sugars, sweeteners, preservatives, allergens, etc.).
It is intentionally lightweight so it can run in CLI, bot, scheduler, and web.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from typing import Any

def _load_dictionaries() -> dict:
    """Muat kamus bahan dari app/ml/dictionaries; pakai fallback jika gagal.

    Tujuannya: parser bisa dipakai mandiri (CLI/bot) tanpa harus import app penuh.
    """
    import importlib.util
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

    # Load dictionary module directly by path to avoid importing app/__init__.py.
    dict_path = root / "app" / "ml" / "dictionaries" / "ingredient_dict.py"
    if dict_path.exists():
        try:
            spec = importlib.util.spec_from_file_location("ceklabel_ingredient_dict", dict_path)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return {
                    "HIDDEN_SUGARS": getattr(mod, "HIDDEN_SUGARS", {}),
                    "ARTIFICIAL_SWEETENERS": getattr(mod, "ARTIFICIAL_SWEETENERS", {}),
                    "PRESERVATIVES": getattr(mod, "PRESERVATIVES", {}),
                    "ARTIFICIAL_COLORS": getattr(mod, "ARTIFICIAL_COLORS", {}),
                    "THICKENERS": getattr(mod, "THICKENERS", {}),
                    "FLAVOR_ENHANCERS": getattr(mod, "FLAVOR_ENHANCERS", {}),
                    "ALLERGENS": getattr(mod, "ALLERGENS", {}),
                }
        except Exception:
            pass

    # Fallback: try package import
    try:
        from app.ml.dictionaries.ingredient_dict import (  # type: ignore
            ALLERGENS, ARTIFICIAL_COLORS, ARTIFICIAL_SWEETENERS, FLAVOR_ENHANCERS,
            HIDDEN_SUGARS, PRESERVATIVES, THICKENERS,
        )
        return {
            "HIDDEN_SUGARS": HIDDEN_SUGARS, "ARTIFICIAL_SWEETENERS": ARTIFICIAL_SWEETENERS,
            "PRESERVATIVES": PRESERVATIVES, "ARTIFICIAL_COLORS": ARTIFICIAL_COLORS,
            "THICKENERS": THICKENERS, "FLAVOR_ENHANCERS": FLAVOR_ENHANCERS, "ALLERGENS": ALLERGENS,
        }
    except Exception:
        return {}


_DICTS = _load_dictionaries()
HIDDEN_SUGARS = _DICTS.get("HIDDEN_SUGARS") or {"gula": ["gula", "sukrosa", "glukosa", "fruktosa", "maltodekstrin"]}
ARTIFICIAL_SWEETENERS = _DICTS.get("ARTIFICIAL_SWEETENERS") or {"aspartam": ["aspartam"], "sukralosa": ["sukralosa"]}
PRESERVATIVES = _DICTS.get("PRESERVATIVES") or {"natrium benzoat": ["natrium benzoat"], "kalium sorbat": ["kalium sorbat"]}
ARTIFICIAL_COLORS = _DICTS.get("ARTIFICIAL_COLORS") or {"tartrazin": ["tartrazin"]}
THICKENERS = _DICTS.get("THICKENERS") or {"karagenan": ["karagenan"]}
FLAVOR_ENHANCERS = _DICTS.get("FLAVOR_ENHANCERS") or {"msg": ["msg", "monosodium glutamate"]}
ALLERGENS = _DICTS.get("ALLERGENS") or {"susu": ["susu", "milk"], "kacang": ["kacang", "peanut"]}


_SPLIT_RE = re.compile(r"[,;\n\r•·]+|\s\-\s")
_PERCENT_RE = re.compile(r"\(?\d+(?:[.,]\d+)?\s*%\)?")
_WS_RE = re.compile(r"\s+")


@dataclass(slots=True)
class ParsedIngredients:
    raw: str
    normalized: str
    items: list[str]
    entities: dict[str, list[str]]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def normalize_text(text: str) -> str:
    """Normalisasi teks komposisi: lowercase, hapus persen/kurung, rapikan spasi."""
    text = (text or "").replace("\u00a0", " ")
    text = text.lower().strip()
    text = _PERCENT_RE.sub(" ", text)
    text = re.sub(r"[()\[\]{}]", " ", text)
    text = _WS_RE.sub(" ", text)
    return text.strip(" .:;-")


def split_ingredients(text: str) -> list[str]:
    """Pecah teks komposisi menjadi daftar bahan yang sudah dibersihkan."""
    normalized = normalize_text(text)
    if not normalized:
        return []
    parts = _SPLIT_RE.split(normalized)
    items: list[str] = []
    for part in parts:
        item = normalize_text(part)
        if not item:
            continue
        # Skip obvious non-ingredient fragments.
        if len(item) < 2 or item.isdigit():
            continue
        if item not in items:
            items.append(item)
    return items


def _find_group(items: list[str], groups: dict[str, list[str]]) -> list[str]:
    """Cari bahan yang cocok dengan kamus grup (gula, alergen, dll)."""
    found: list[str] = []
    haystack = " ; ".join(items)
    for canonical, aliases in groups.items():
        candidates = [canonical, *aliases]
        for alias in candidates:
            needle = normalize_text(alias)
            if not needle:
                continue
            if re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", haystack):
                found.append(canonical)
                break
    return found


def parse_ingredients(text: str) -> ParsedIngredients:
    """Parse composition text into normalized items and detected entities."""
    normalized = normalize_text(text)
    items = split_ingredients(text)
    entities = {
        "hidden_sugars": _find_group(items, HIDDEN_SUGARS),
        "artificial_sweeteners": _find_group(items, ARTIFICIAL_SWEETENERS),
        "preservatives": _find_group(items, PRESERVATIVES),
        "artificial_colors": _find_group(items, ARTIFICIAL_COLORS),
        "thickeners": _find_group(items, THICKENERS),
        "flavor_enhancers": _find_group(items, FLAVOR_ENHANCERS),
        "allergens": _find_group(items, ALLERGENS),
    }
    return ParsedIngredients(raw=text or "", normalized=normalized, items=items, entities=entities)