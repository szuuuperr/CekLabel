"""Dataclass models used by the CekLabel Auto pipeline."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(slots=True)
class Product:
    """Normalized product record from Open Food Facts or other sources."""

    source: str
    barcode: str
    name: str
    brands: str = ""
    ingredients_text: str = ""
    nutriments: dict[str, Any] = field(default_factory=dict)
    categories: str = ""
    url: str = ""
    fetched_at: str = field(default_factory=_utc_now_iso)
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def sugar_g(self) -> float | None:
        value = self.nutriments.get("sugars_100g")
        try:
            return float(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    @property
    def salt_g(self) -> float | None:
        value = self.nutriments.get("salt_100g")
        try:
            return float(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("raw", None)
        return data


@dataclass(slots=True)
class RuleHit:
    """Result of a single rule evaluation."""

    rule_id: str
    label: str
    severity: str  # info | warning | danger
    matched: bool
    message: str
    evidence: list[str] = field(default_factory=list)
    score_impact: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ScanReport:
    """Aggregated report for a product or daily batch."""

    product: Product
    hits: list[RuleHit] = field(default_factory=list)
    score: int = 100
    created_at: str = field(default_factory=_utc_now_iso)

    @property
    def matched_hits(self) -> list[RuleHit]:
        return [hit for hit in self.hits if hit.matched]

    def to_dict(self) -> dict[str, Any]:
        return {
            "product": self.product.to_dict(),
            "hits": [hit.to_dict() for hit in self.hits],
            "matched_hits": [hit.to_dict() for hit in self.matched_hits],
            "score": self.score,
            "created_at": self.created_at,
        }