"""Daily report generation for CekLabel Auto."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Any

from .models import Product, ScanReport
from .rules import evaluate
from .scraper import load_products


def _utc_date() -> str:
    """Kembalikan tanggal UTC hari ini (YYYY-MM-DD) untuk label laporan."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def evaluate_products(products: list[Product], *, context: dict[str, Any] | None = None) -> list[ScanReport]:
    """Evaluasi sekumpulan produk dengan rule engine."""
    return [evaluate(p, context=context) for p in products]


def build_daily_report(db_path: str, *, limit: int = 50, context: dict[str, Any] | None = None, new_products: int | None = None) -> dict[str, Any]:
    """Buat ringkasan laporan harian dari produk di SQLite.

    Output berisi headline, jumlah produk terflag, hitungan rule, dan detail laporan.
    """
    products = load_products(db_path, limit=limit)
    reports = evaluate_products(products, context=context)
    rule_counter: Counter[str] = Counter()
    flagged = []
    for report in reports:
        matched = report.matched_hits
        for hit in matched:
            rule_counter[hit.rule_id] += 1
        if matched:
            flagged.append(
                {
                    "barcode": report.product.barcode,
                    "name": report.product.name,
                    "score": report.score,
                    "matched_rules": [h.rule_id for h in matched],
                }
            )

    summary = {
        "date": _utc_date(),
        "total_products": len(reports),
        "new_products": int(new_products) if new_products is not None else None,
        "flagged_products": len(flagged),
        "rule_counts": dict(rule_counter),
        "top_flagged": flagged[:10],
        "reports": [r.to_dict() for r in reports],
    }
    summary["headline"] = format_daily_report_headline(summary)
    return summary


def format_daily_report_headline(summary: dict[str, Any]) -> str:
    """Buat headline singkat laporan, mis. '5 produk baru hari ini, 2 mengandung gula tersembunyi'."""
    new_products = summary.get("new_products")
    total = summary.get("total_products", 0)
    base_count = new_products if isinstance(new_products, int) else total
    flagged = summary.get("flagged_products", 0)
    rule_counts = summary.get("rule_counts", {}) or {}
    # Prefer gula_tersembunyi for the requested headline style.
    sugar_count = rule_counts.get("gula_tersembunyi")
    if sugar_count is None and rule_counts:
        sugar_count = next(iter(rule_counts.values()))
        rule_name = next(iter(rule_counts.keys()))
        return f"{base_count} produk baru hari ini, {sugar_count} mengandung indikasi {rule_name.replace('_', ' ')}"
    if sugar_count is None:
        return f"{base_count} produk baru hari ini, {flagged} produk terflag aturan"
    return f"{base_count} produk baru hari ini, {sugar_count} mengandung gula tersembunyi"


def format_daily_report_text(summary: dict[str, Any]) -> str:
    """Format ringkasan laporan menjadi teks yang enak dibaca di CLI/Telegram."""
    lines = [
        f"Laporan Harian CekLabel Auto - {summary.get('date', _utc_date())}",
        format_daily_report_headline(summary),
        f"Total produk diperiksa: {summary.get('total_products', 0)}",
        f"Produk terflag: {summary.get('flagged_products', 0)}",
    ]
    rule_counts = summary.get("rule_counts", {}) or {}
    if rule_counts:
        lines.append("Temuan aturan:")
        for rule_id, count in sorted(rule_counts.items(), key=lambda x: (-x[1], x[0])):
            lines.append(f"- {rule_id}: {count}")
    else:
        lines.append("Tidak ada temuan aturan pada batch ini.")
    top = summary.get("top_flagged", []) or []
    if top:
        lines.append("Produk terflag teratas:")
        for item in top[:5]:
            lines.append(
                f"- {item.get('name','-')} ({item.get('barcode','-')}), skor {item.get('score', '-')}, aturan: {', '.join(item.get('matched_rules', []))}"
            )
    return "\n".join(lines)