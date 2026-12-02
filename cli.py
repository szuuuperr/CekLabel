"""CLI untuk CekLabel Auto.

Contoh pemakaian:
  python cli.py scrape --query snack --page-size 20
  python cli.py report --db instance/ceklabel_auto.sqlite3
"""

from __future__ import annotations

import argparse
import json
import logging

from core.report import build_daily_report, format_daily_report_text
from core.scraper import DEFAULT_DB, load_products, scrape_open_food_facts


def _setup_logging(verbose: bool) -> None:
    """Atur format logging CLI."""
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def cmd_scrape(args: argparse.Namespace) -> int:
    """Jalankan scraping Open Food Facts dan simpan hasilnya ke SQLite."""
    result = scrape_open_food_facts(
        args.db,
        query=args.query,
        page_size=args.page_size,
        page=args.page,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    """Tampilkan laporan harian dari database lokal."""
    summary = build_daily_report(args.db, limit=args.limit)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(format_daily_report_text(summary))
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    """Tampilkan daftar produk terbaru dari SQLite."""
    products = load_products(args.db, limit=args.limit)
    for product in products:
        print(f"{product.barcode:>14}  {product.name[:60]}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Bangun parser argumen CLI."""
    parser = argparse.ArgumentParser(description="CekLabel Auto CLI")
    parser.add_argument("--verbose", action="store_true", help="Aktifkan debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scrape = sub.add_parser("scrape", help="Ambil produk dari Open Food Facts API lalu simpan ke SQLite")
    p_scrape.add_argument("--db", default=str(DEFAULT_DB), help="Path database SQLite")
    p_scrape.add_argument("--query", default="snack", help="Kata kunci pencarian produk")
    p_scrape.add_argument("--page-size", type=int, default=20, help="Jumlah produk per halaman (1-100)")
    p_scrape.add_argument("--page", type=int, default=1, help="Nomor halaman")
    p_scrape.set_defaults(func=cmd_scrape)

    p_report = sub.add_parser("report", help="Buat laporan harian dari SQLite")
    p_report.add_argument("--db", default=str(DEFAULT_DB), help="Path database SQLite")
    p_report.add_argument("--limit", type=int, default=50, help="Jumlah produk yang dibaca")
    p_report.add_argument("--json", action="store_true", help="Output JSON")
    p_report.set_defaults(func=cmd_report)

    p_list = sub.add_parser("list", help="Lihat produk terbaru di SQLite")
    p_list.add_argument("--db", default=str(DEFAULT_DB), help="Path database SQLite")
    p_list.add_argument("--limit", type=int, default=20, help="Jumlah produk ditampilkan")
    p_list.set_defaults(func=cmd_list)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)
    _setup_logging(args.verbose)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
