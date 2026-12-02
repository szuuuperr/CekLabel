"""Pembuatan laporan harian dari produk yang ada di SQLite."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .scraper import load_products


def _utc_date() -> str:
    """Kembalikan tanggal UTC hari ini (YYYY-MM-DD) untuk label laporan."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def build_daily_report(
    db_path: str,
    *,
    limit: int = 50,
    new_products: int | None = None,
) -> dict[str, Any]:
    """Buat ringkasan harian sederhana dari produk di SQLite.

    Karena rule engine dihapus, laporan fokus ke jumlah produk dan daftar terbaru.
    """
    products = load_products(db_path, limit=limit)
    total = len(products)

    top_products = [
        {
            "barcode": p.barcode,
            "name": p.name,
            "brands": p.brands,
            "ingredients_text": p.ingredients_text,
        }
        for p in products[:10]
    ]

    summary = {
        "date": _utc_date(),
        "total_products": total,
        "new_products": int(new_products) if new_products is not None else None,
        "top_products": top_products,
    }
    summary["headline"] = format_daily_report_headline(summary)
    return summary


def format_daily_report_headline(summary: dict[str, Any]) -> str:
    """Buat headline singkat laporan harian."""
    base_count = summary.get("new_products")
    if not isinstance(base_count, int):
        base_count = int(summary.get("total_products", 0) or 0)
    return f"{base_count} produk baru hari ini, {summary.get('total_products', 0)} produk tersedia di database"


def format_daily_report_text(summary: dict[str, Any]) -> str:
    """Format ringkasan laporan menjadi teks yang enak dibaca di CLI/Telegram."""
    lines = [
        f"Laporan Harian CekLabel Auto - {summary.get('date', _utc_date())}",
        format_daily_report_headline(summary),
        f"Total produk di database (sample): {summary.get('total_products', 0)}",
    ]

    top_products = summary.get("top_products", []) or []
    if top_products:
        lines.append("Produk terbaru:")
        for item in top_products[:5]:
            name = item.get("name", "-")
            barcode = item.get("barcode", "-")
            lines.append(f"- {name} ({barcode})")
    else:
        lines.append("Belum ada data produk di database.")

    return "\n".join(lines)
