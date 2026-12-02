"""Dataclass model untuk data produk CekLabel Auto."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def _utc_now_iso() -> str:
    """Kembalikan waktu UTC sekarang dalam format ISO string."""
    return datetime.now(timezone.utc).isoformat()


@dataclass(slots=True)
class Product:
    """Data produk yang sudah dinormalisasi dari Open Food Facts."""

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
        """Ambil kadar gula per 100g jika tersedia."""
        value = self.nutriments.get("sugars_100g")
        try:
            return float(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    @property
    def salt_g(self) -> float | None:
        """Ambil kadar garam per 100g jika tersedia."""
        value = self.nutriments.get("salt_100g")
        try:
            return float(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    def to_dict(self) -> dict[str, Any]:
        """Ubah Product ke dict (tanpa field raw agar ringkas)."""
        data = asdict(self)
        data.pop("raw", None)
        return data
