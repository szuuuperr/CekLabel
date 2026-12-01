"""CLI for CekLabel Auto (Scripting track).

Usage examples:
  python cli.py scrape --query snack --page-size 20
  python cli.py report --db instance/ceklabel_auto.sqlite3
  python cli.py check --text "gula, maltodekstrin, natrium benzoat"
  python cli.py rules
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from core.models import Product
from core.report import build_daily_report, format_daily_report_text
from core.rules import evaluate, registered_rules
from core.scraper import DEFAULT_DB, load_products, scrape_daily, scrape_open_food_facts


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def cmd_scrape(args: argparse.Namespace) -> int:
    if args.store_source:
        result = scrape_daily(args.db, query=args.query, page_size=args.page_size, page=args.page, store_source=args.store_source)
    else:
        result = scrape_open_food_facts(args.db, query=args.query, page_size=args.page_size, page=args.page)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    summary = build_daily_report(args.db, limit=args.limit)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(format_daily_report_text(summary))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    product = Product(
        source="cli",
        barcode=args.barcode or "manual",
        name=args.name or "Produk Manual",
        ingredients_text=args.text or "",
        nutriments={"sugars_100g": args.sugar, "salt_100g": args.salt},
    )
    context = {}
    if args.profile:
        context["conditions"] = [args.profile]
        if args.profile.lower() == "diabetes":
            context["profile_diabetes"] = True
    if args.allergen:
        context["user_allergens"] = args.allergen
    report = evaluate(product, context=context)
    if args.json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"Produk: {report.product.name}")
        print(f"Skor: {report.score}")
        for hit in report.hits:
            status = "MATCH" if hit.matched else "ok"
            print(f"- [{status}] {hit.rule_id}: {hit.message}")
    return 0


def cmd_rules(args: argparse.Namespace) -> int:
    for spec in registered_rules():
        print(f"{spec.rule_id}\t{spec.severity}\t{spec.label}\t{spec.description}")
    return 0


def cmd_scan_db(args: argparse.Namespace) -> int:
    products = load_products(args.db, limit=args.limit)
    context = {"conditions": [args.profile]} if args.profile else {}
    for p in products:
        r = evaluate(p, context=context)
        if args.only_flagged and not r.matched_hits:
            continue
        print(f"{r.score:3d}  {p.barcode:>14}  {p.name[:50]:50}  {[h.rule_id for h in r.matched_hits]}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="CekLabel Auto CLI")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scrape = sub.add_parser("scrape", help="Scrape Open Food Facts (and optional store source) to SQLite")
    p_scrape.add_argument("--db", default=str(DEFAULT_DB))
    p_scrape.add_argument("--query", default="snack")
    p_scrape.add_argument("--page-size", type=int, default=20)
    p_scrape.add_argument("--page", type=int, default=1)
    p_scrape.add_argument("--store-source", default=None, help="Optional local JSON/CSV file or robots-allowed URL")
    p_scrape.set_defaults(func=cmd_scrape)

    p_report = sub.add_parser("report", help="Build daily report from local DB")
    p_report.add_argument("--db", default=str(DEFAULT_DB))
    p_report.add_argument("--limit", type=int, default=50)
    p_report.add_argument("--json", action="store_true")
    p_report.set_defaults(func=cmd_report)

    p_check = sub.add_parser("check", help="Check ingredient text manually")
    p_check.add_argument("--text", required=True)
    p_check.add_argument("--name", default="Produk Manual")
    p_check.add_argument("--barcode", default="manual")
    p_check.add_argument("--sugar", type=float, default=None)
    p_check.add_argument("--salt", type=float, default=None)
    p_check.add_argument("--profile", default=None, help="e.g. diabetes")
    p_check.add_argument("--allergen", action="append", default=[])
    p_check.add_argument("--json", action="store_true")
    p_check.set_defaults(func=cmd_check)

    p_rules = sub.add_parser("rules", help="List registered rules")
    p_rules.set_defaults(func=cmd_rules)

    p_scan = sub.add_parser("scan-db", help="Evaluate products stored in SQLite")
    p_scan.add_argument("--db", default=str(DEFAULT_DB))
    p_scan.add_argument("--limit", type=int, default=50)
    p_scan.add_argument("--profile", default=None)
    p_scan.add_argument("--only-flagged", action="store_true")
    p_scan.set_defaults(func=cmd_scan_db)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _setup_logging(args.verbose)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())