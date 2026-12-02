"""Telegram bot for CekLabel Auto.

Commands:
  /start - help
  /cek <teks bahan> - evaluate ingredient text
  /profil <kondisi> <teks bahan> - evaluate with profile context
  /laporan - daily report from local SQLite DB
  /kirim_laporan - send daily report to configured chat (manual trigger)

Environment variables:
  TELEGRAM_BOT_TOKEN - required
  CEKLABEL_AUTO_DB - optional SQLite path (default instance/ceklabel_auto.sqlite3)
  TELEGRAM_CHAT_ID - optional, for scheduled auto report
  CEKLABEL_AUTO_REPORT_HOUR - optional, default 8
  CEKLABEL_AUTO_REPORT_MINUTE - optional, default 0
"""

from __future__ import annotations

import logging
import os
from datetime import time as dt_time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from core.models import Product
from core.report import build_daily_report, format_daily_report_headline, format_daily_report_text
from core.rules import evaluate
from core.scraper import DEFAULT_DB

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

logger = logging.getLogger(__name__)


def _db_path() -> str:
    return os.getenv("CEKLABEL_AUTO_DB", str(DEFAULT_DB))


def _parse_cek_args(text: str) -> str:
    parts = (text or "").split(maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


def _format_eval(product: Product, context: dict[str, Any]) -> str:
    report = evaluate(product, context=context)
    lines = [f"*{report.product.name}*", f"Skor: {report.score}/100"]
    matched = report.matched_hits
    if not matched:
        lines.append("Tidak ada aturan yang terpicu.")
    else:
        lines.append("Temuan:")
        for hit in matched:
            lines.append(f"- {hit.label}: {hit.message}")
    return "\n".join(lines)


async def start(update, context) -> None:
    msg = (
        "CekLabel Auto Bot\n\n"
        "Perintah:\n"
        "/cek <daftar bahan>\n"
        "/profil <diabetes|alergi_susu|anak> <daftar bahan>\n"
        "/laporan - ringkasan harian dari database lokal\n"
        "/kirim_laporan - kirim laporan harian sekarang\n"
    )
    await update.message.reply_text(msg)


async def cek(update, context) -> None:
    text = _parse_cek_args(update.message.text)
    if not text:
        await update.message.reply_text("Format: /cek gula, maltodekstrin, natrium benzoat")
        return
    product = Product(source="telegram", barcode="manual", name="Cek Bahan Manual", ingredients_text=text)
    await update.message.reply_text(_format_eval(product, {}))


async def profil(update, context) -> None:
    raw = _parse_cek_args(update.message.text)
    if not raw:
        await update.message.reply_text("Format: /profil diabetes air, gula, sirup fruktosa")
        return
    parts = raw.split(maxsplit=1)
    if len(parts) < 2:
        await update.message.reply_text("Format: /profil diabetes air, gula, sirup fruktosa")
        return
    profile, ingredients = parts[0].strip().lower(), parts[1].strip()
    ctx: dict[str, Any] = {}
    if profile == "diabetes":
        ctx["conditions"] = ["diabetes"]
        ctx["profile_diabetes"] = True
    elif profile in {"alergi_susu", "susu"}:
        ctx["user_allergens"] = ["susu"]
    elif profile == "anak":
        ctx["child_mode"] = True
    else:
        ctx["conditions"] = [profile]
    product = Product(source="telegram", barcode="manual", name=f"Cek Profil: {profile}", ingredients_text=ingredients)
    await update.message.reply_text(_format_eval(product, ctx))


async def laporan(update, context) -> None:
    try:
        summary = build_daily_report(_db_path(), limit=50)
        text = format_daily_report_text(summary)
    except Exception as exc:
        logger.exception("Gagal membuat laporan")
        text = f"Gagal membuat laporan: {exc}"
    await update.message.reply_text(text[:4000])


async def kirim_laporan(update, context) -> None:
    try:
        summary = build_daily_report(_db_path(), limit=50)
        text = format_daily_report_text(summary)
    except Exception as exc:
        logger.exception("Gagal membuat laporan")
        await update.message.reply_text(f"Gagal membuat laporan: {exc}")
        return
    await update.message.reply_text(text[:4000])


async def scheduled_daily_report(context) -> None:
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not chat_id:
        logger.warning("TELEGRAM_CHAT_ID belum diset; scheduled report dilewati")
        return
    try:
        summary = build_daily_report(_db_path(), limit=50)
        text = format_daily_report_text(summary)
    except Exception:
        logger.exception("Gagal membuat laporan terjadwal")
        return
    await context.bot.send_message(chat_id=chat_id, text=text[:4000])


def _report_time() -> dt_time:
    hour = int(os.getenv("CEKLABEL_AUTO_REPORT_HOUR", "8"))
    minute = int(os.getenv("CEKLABEL_AUTO_REPORT_MINUTE", "0"))
    hour = max(0, min(23, hour))
    minute = max(0, min(59, minute))
    return dt_time(hour=hour, minute=minute)


def build_application():
    """Build telegram application. Requires python-telegram-bot package."""
    try:
        from telegram.ext import ApplicationBuilder, CommandHandler
    except Exception as exc:  # pragma: no cover - optional dependency
        raise RuntimeError(
            "python-telegram-bot belum terpasang. Install dengan: pip install python-telegram-bot"
        ) from exc

    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN belum diset")

    app = ApplicationBuilder().token(token).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", start))
    app.add_handler(CommandHandler("cek", cek))
    app.add_handler(CommandHandler("profil", profil))
    app.add_handler(CommandHandler("laporan", laporan))
    app.add_handler(CommandHandler("kirim_laporan", kirim_laporan))

    # Optional daily auto report. Requires job-queue extra in python-telegram-bot.
    if os.getenv("TELEGRAM_CHAT_ID"):
        job_queue = getattr(app, "job_queue", None)
        if job_queue is not None:
            job_queue.run_daily(scheduled_daily_report, time=_report_time(), name="ceklabel-daily-report")
            logger.info("Scheduled daily report at %s", _report_time().strftime("%H:%M"))
        else:
            logger.warning("JobQueue tidak tersedia; install python-telegram-bot[job-queue] untuk laporan otomatis")
    return app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    app = build_application()
    logger.info("Starting Telegram bot polling...")
    app.run_polling()


if __name__ == "__main__":
    main()