"""NER bahan makanan: IndoBERT (opsional) + fallback kamus & fuzzy matching.

Model fine-tuned tidak dibundling dalam fondasi 70% (butuh data anotasi & GPU),
jadi secara default service memakai kamus bahan dengan pencocokan sinonim dan
fuzzy untuk kesalahan OCR umum. Set ``USE_FINE_TUNED_NER=true`` dan sediakan
bobot lokal untuk mengaktifkan token-classification IndoBERT.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from app.ml.dictionaries.ingredient_dict import (
    get_all_terms_flat,
    lookup_ingredient,
    normalize_term,
)

logger = logging.getLogger(__name__)

LABEL_BY_GROUP = {
    "gula": "GULA",
    "pemanis": "PEMANIS",
    "pengawet": "PENGAWET",
    "pewarna": "PEWARNA",
    "pengental": "PENGENTAL",
    "perisa": "PERISA",
    "alergen": "ALERGEN",
    "bahan_utama": "BAHAN_UTAMA",
    "lain": "O",
}

ALLERGEN_STATEMENT_RE = re.compile(
    r"(?P<statement>(?:dapat\s+)?mengandung|mungkin\s+mengandung|may\s+contain)\s*"
    r"(?P<allergen>[^,;.!]+)",
    re.IGNORECASE,
)


@dataclass
class Entity:
    """Satu entitas bahan hasil NER."""

    text: str
    label: str
    confidence: float = 1.0
    start: int = 0
    end: int = 0
    canonical: str | None = None
    group: str | None = None

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "label": self.label,
            "confidence": round(self.confidence, 3),
            "start": self.start,
            "end": self.end,
            "canonical": self.canonical,
            "group": self.group,
        }


def _normalize_with_map(text: str) -> tuple[str, list[int]]:
    """Normalisasi teks sambil memetakan tiap karakter ke indeks aslinya."""
    chars: list[str] = []
    index_map: list[int] = []
    previous_space = False
    for position, char in enumerate(text.lower()):
        if char.isalnum() or char in "-":
            normalized_char = "o" if char == "0" else ("l" if char == "1" else char)
            chars.append(normalized_char)
            index_map.append(position)
            previous_space = False
        elif not previous_space:
            chars.append(" ")
            index_map.append(position)
            previous_space = True
    normalized = "".join(chars)
    leading = len(normalized) - len(normalized.lstrip())
    return normalized[leading:], index_map[leading:]


class NERService:
    """Pengenal entitas bahan dengan kamus + fuzzy fallback."""

    def __init__(self, model_name: str | None = None) -> None:
        model_name = model_name or "indobenchmark/indobert-base-p1"
        try:
            from flask import current_app

            model_name = model_name or current_app.config.get(
                "NER_MODEL_NAME", "indobenchmark/indobert-base-p1"
            )
            self.use_model = bool(current_app.config.get("USE_FINE_TUNED_NER", False))
        except RuntimeError:
            self.use_model = False
        self.model_name = model_name
        self._pipeline = None
        self._terms = sorted(get_all_terms_flat(), key=len, reverse=True)

    # ------------------------------------------------------------------
    # Model opsional
    # ------------------------------------------------------------------
    def _get_pipeline(self):
        if not self.use_model or self._pipeline is not None:
            return self._pipeline
        try:
            from transformers import pipeline

            self._pipeline = pipeline(
                "token-classification",
                model=self.model_name,
                tokenizer=self.model_name,
                aggregation_strategy="simple",
            )
        except Exception as exc:  # pragma: no cover - model tidak tersedia
            logger.warning("NER IndoBERT tidak dapat dimuat: %s", exc)
            self._pipeline = None
        return self._pipeline

    # ------------------------------------------------------------------
    # fallback kamus
    # ------------------------------------------------------------------
    def _dictionary_entities(self, text: str) -> list[Entity]:
        normalized, index_map = _normalize_with_map(text)
        if not normalized:
            return []

        found: dict[tuple[int, int], Entity] = {}
        for term in self._terms:
            key = normalize_term(term)
            if len(key) < 3:
                continue
            pattern = re.compile(r"(?<![a-z0-9])" + re.escape(key) + r"(?![a-z0-9])")
            for match in pattern.finditer(normalized):
                start = index_map[match.start()]
                end = index_map[match.end() - 1] + 1
                canonical, group, _ = lookup_ingredient(term)
                found[(start, end)] = Entity(
                    text=text[start:end],
                    label=LABEL_BY_GROUP.get(group, "O"),
                    confidence=0.96,
                    start=start,
                    end=end,
                    canonical=canonical,
                    group=group,
                )

        # Fuzzy fallback untuk satu token yang mirip sinonim (OCR salah baca).
        tokens = {
            match.group(0): match.start()
            for match in re.finditer(r"[a-z]{5,}", normalized)
        }
        for token, position in tokens.items():
            spans = [(s, e) for (s, e) in found if s <= index_map[position] <= e]
            if spans:
                continue
            best_term, best_score = None, 0.0
            for term in self._terms:
                key = normalize_term(term)
                if abs(len(key) - len(token)) > 2:
                    continue
                score = SequenceMatcher(None, token, key).ratio()
                if score > best_score:
                    best_term, best_score = term, score
            if best_term and best_score >= 0.86:
                canonical, group, _ = lookup_ingredient(best_term)
                start = index_map[position]
                end = index_map[position + len(token) - 1] + 1
                found[(start, end)] = Entity(
                    text=text[start:end],
                    label=LABEL_BY_GROUP.get(group, "O"),
                    confidence=round(best_score, 3),
                    start=start,
                    end=end,
                    canonical=canonical,
                    group=group,
                )

        # Hilangkan entitas yang tertutup entitas lebih panjang.
        result = sorted(found.values(), key=lambda e: (e.start, -(e.end - e.start)))
        filtered: list[Entity] = []
        for entity in result:
            if any(
                other.start <= entity.start < other.end
                and (other.end - other.start) > (entity.end - entity.start)
                for other in result
                if other is not entity
            ):
                continue
            filtered.append(entity)
        return filtered

    def _statement_entities(self, text: str) -> list[Entity]:
        entities = []
        for match in ALLERGEN_STATEMENT_RE.finditer(text):
            allergen = match.group("allergen").strip()
            if not allergen:
                continue
            canonical, group, _ = lookup_ingredient(allergen)
            entities.append(
                Entity(
                    text=match.group(0).strip(),
                    label="ALERGEN",
                    confidence=0.95,
                    start=match.start(),
                    end=match.end(),
                    canonical=canonical or allergen,
                    group="alergen" if group == "alergen" else group,
                )
            )
        return entities

    def recognize(self, text: str) -> list[Entity]:
        """Kembalikan entitas bahan yang dikenali (tanpa app context pun aman)."""
        text = str(text or "")
        if not text.strip():
            return []

        entities = self._dictionary_entities(text)
        entities.extend(self._statement_entities(text))

        pipeline = self._get_pipeline()
        if pipeline is not None:  # pragma: no cover
            try:
                for item in pipeline(text[:2000]):
                    label = str(item.get("entity_group") or item.get("entity") or "").upper()
                    if not label:
                        continue
                    entities.append(
                        Entity(
                            text=str(item.get("word", "")),
                            label=label,
                            confidence=float(item.get("score", 0.0)),
                            start=int(item.get("start", 0)),
                            end=int(item.get("end", 0)),
                        )
                    )
            except Exception as exc:
                logger.warning("Inferensi NER gagal: %s", exc)

        # Prioritaskan label spesifik bila satu rentang memiliki beberapa label.
        best: dict[tuple[int, int], Entity] = {}
        priority = {"ALERGEN": 6, "PEMANIS": 5, "PENGAWET": 5, "GULA": 4}
        for entity in entities:
            key = (entity.start, entity.end)
            current = best.get(key)
            if current is None or priority.get(entity.label, 3) > priority.get(current.label, 3):
                best[key] = entity
        return sorted(best.values(), key=lambda entity: (entity.start, entity.end))

    def recognize_batch(self, texts: list[str]) -> list[list[Entity]]:
        return [self.recognize(text) for text in texts]


def entities_to_ingredients(entities: list[Entity]) -> list[dict]:
    """Konversi entitas NER ke format daftar bahan standar."""
    rows = []
    for entity in entities:
        if entity.label == "ALERGEN" and entity.group != "alergen":
            continue
        rows.append(
            {
                "raw": entity.text,
                "canonical": entity.canonical or entity.text,
                "group": entity.group or "lain",
                "confidence": round(entity.confidence, 3),
                "verified": entity.confidence >= 0.9,
            }
        )
    return rows


_ner_service: NERService | None = None


def get_ner_service() -> NERService:
    """Return process-wide NER service (dictionary is cached after first use)."""
    global _ner_service
    if _ner_service is None:
        _ner_service = NERService()
    return _ner_service


__all__ = ["Entity", "NERService", "entities_to_ingredients", "get_ner_service"]
