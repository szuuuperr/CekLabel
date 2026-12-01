"""Daily automation pipeline for CekLabel Auto.

Run manually or via scheduler/cron/task scheduler:
  python scripts/run_daily_pipeline.py --query snack --page-size 20

Windows Task Scheduler example (daily 08:00):
  schtasks /Create /SC DAILY /TN "CekLabelAutoDaily" /TR "C:\\path\\to\\venv\\Scripts\\python.exe C:\\project\\cobalabel\\scripts\\run_daily_pipeline.py --send-telegram" /ST 08:00
"""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.report import build_daily_report, format_daily_report_text  # noqa: E402
from core.scraper import DEFAULT_DB, scrape_daily  # noqa: E402


def send_telegram_report(text: str) -> bool:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return False
    try:
        import requests

        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text[:4000]},
            timeout=20,
        )
        resp.raise_for_status()
        return True
    except Exception:
        logging.exception("Failed sending Telegram report")
        return False


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Run CekLabel Auto daily pipeline")
    p.add_argument("--db", default=str(DEFAULT_DB))
    p.add_argument("--query", default="snack")
    p.add_argument("--page-size", type=int, default=20)
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--store-source", default=None, help="Optional local JSON/CSV or robots-allowed URL")
    p.add_argument("--send-telegram", action="store_true")
    p.add_argument("--json", action="store_true")
    return p


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    args = build_parser().parse_args()

    scrape = scrape_daily(args.db, query=args.query, page_size=args.page_size, page=args.page, store_source=args.store_source)
    summary = build_daily_report(args.db, limit=args.limit, new_products=scrape.get("inserted"))
    summary["scrape"] = scrape
    text = format_daily_report_text(summary)

    sent = False
    if args.send_telegram:
        sent = send_telegram_report(text)
        summary["telegram_sent"] = sent

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(text)
        if args.send_telegram:
            print(f"Telegram sent: {sent}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())