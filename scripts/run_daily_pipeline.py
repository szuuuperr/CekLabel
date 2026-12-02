"""Pipeline harian CekLabel Auto.

Tugas script ini:
1. Scrape produk dari Open Food Facts API.
2. Simpan hasilnya ke SQLite.
3. Buat ringkasan laporan harian.
4. (Opsional) kirim laporan ke Telegram.

Contoh:
  python scripts/run_daily_pipeline.py --query snack --page-size 20 --json
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

# Pastikan root project ada di sys.path saat script dijalankan langsung.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.report import build_daily_report, format_daily_report_text  # noqa: E402
from core.scraper import DEFAULT_DB, scrape_open_food_facts  # noqa: E402


def send_telegram_report(text: str) -> bool:
    """Kirim teks laporan ke Telegram lewat Bot API.

    Mengembalikan True jika berhasil, False jika token/chat belum diset atau gagal.
    """
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return False

    try:
        import requests

        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text[:4000]},
            timeout=20,
        )
        response.raise_for_status()
        return True
    except Exception:
        logging.exception("Gagal mengirim laporan ke Telegram")
        return False


def build_parser() -> argparse.ArgumentParser:
    """Definisikan argumen CLI untuk pipeline harian."""
    parser = argparse.ArgumentParser(description="Jalankan pipeline harian CekLabel Auto")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="Path database SQLite")
    parser.add_argument("--query", default="snack", help="Kata kunci pencarian produk")
    parser.add_argument("--page-size", type=int, default=20, help="Jumlah produk per halaman")
    parser.add_argument("--page", type=int, default=1, help="Nomor halaman")
    parser.add_argument("--limit", type=int, default=50, help="Jumlah produk yang diringkas di laporan")
    parser.add_argument("--send-telegram", action="store_true", help="Kirim laporan ke Telegram")
    parser.add_argument("--json", action="store_true", help="Cetak output sebagai JSON")
    return parser


def main() -> int:
    """Jalankan pipeline: scrape -> laporan -> opsional kirim Telegram."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    args = build_parser().parse_args()

    # 1) Ambil data terbaru dari Open Food Facts.
    scrape_result = scrape_open_food_facts(
        args.db,
        query=args.query,
        page_size=args.page_size,
        page=args.page,
    )

    # 2) Buat ringkasan laporan dari data yang ada di SQLite.
    summary = build_daily_report(args.db, limit=args.limit, new_products=scrape_result.get("inserted"))
    summary["scrape"] = scrape_result

    # 3) Format teks laporan (dipakai untuk terminal/Telegram).
    report_text = format_daily_report_text(summary)

    # 4) Opsional: kirim laporan ke Telegram.
    if args.send_telegram:
        summary["telegram_sent"] = send_telegram_report(report_text)

    # 5) Cetak output sesuai format yang diminta.
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(report_text)
        if args.send_telegram:
            print(f"Telegram sent: {summary.get('telegram_sent', False)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
