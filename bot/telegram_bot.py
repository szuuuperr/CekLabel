"""Bot Telegram untuk CekLabel Auto.

Fokus bot ini sederhana:
- /start  : bantuan singkat
- /cari   : cari produk dari Open Food Facts dan simpan ke SQLite
- /laporan: kirim ringkasan produk terbaru dari SQLite

Rekomendasi penggunaan:
- Pakai bot ini untuk trigger cepat (cari data + lihat laporan).
- Untuk penjadwalan harian yang lebih andal, pakai Task Scheduler/Cron
  menjalankan `scripts/run_daily_pipeline.py`.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

from core.report import build_daily_report, format_daily_report_text
from core.scraper import DEFAULT_DB, scrape_open_food_facts

# Muat .env dari root project agar token terbaca saat `python -m bot.telegram_bot`.
ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

logger = logging.getLogger(__name__)


def _db_path() -> str:
    """Ambil path DB dari env, atau pakai default."""
    return os.getenv("CEKLABEL_AUTO_DB", str(DEFAULT_DB))


def _parse_arg(text: str) -> str:
    """Ambil argumen setelah command, mis. '/cari snack' -> 'snack'."""
    parts = (text or "").split(maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


async def start(update, context) -> None:
    """Kirim pesan bantuan daftar command bot."""
    msg = (
        "CekLabel Auto Bot\n\n"
        "Perintah:\n"
        "/cari <keyword> - cari produk di Open Food Facts dan simpan ke SQLite\n"
        "/laporan - lihat ringkasan produk terbaru\n\n"
        "Contoh:\n"
        "/cari snack\n"
        "/cari biscuit"
    )
    await update.message.reply_text(msg)


async def cari(update, context) -> None:
    """Cari produk berdasarkan keyword lalu simpan ke SQLite."""
    query = _parse_arg(update.message.text)
    if not query:
        await update.message.reply_text("Format: /cari <keyword>. Contoh: /cari snack")
        return

    await update.message.reply_text(f"Mencari produk '{query}' di Open Food Facts...")
    try:
        result = scrape_open_food_facts(_db_path(), query=query, page_size=10, page=1)
        await update.message.reply_text(
            f"Selesai. fetched={result.get('fetched', 0)}, "
            f"inserted={result.get('inserted', 0)}, updated={result.get('updated', 0)}"
        )
    except Exception as exc:
        logger.exception("Gagal scrape dari bot")
        await update.message.reply_text(f"Gagal mengambil data: {exc}")


async def laporan(update, context) -> None:
    """Kirim laporan harian ringkas dari database lokal."""
    try:
        summary = build_daily_report(_db_path(), limit=20)
        text = format_daily_report_text(summary)
    except Exception as exc:
        logger.exception("Gagal membuat laporan")
        text = f"Gagal membuat laporan: {exc}"
    await update.message.reply_text(text[:4000])


def build_application():
    """Buat dan konfigurasi Telegram Application.

    Butuh env TELEGRAM_BOT_TOKEN. Token dibaca dari env/.env.
    """
    try:
        from telegram.ext import ApplicationBuilder, CommandHandler
    except Exception as exc:  # pragma: no cover - dependency opsional
        raise RuntimeError(
            "python-telegram-bot belum terpasang. Install: pip install python-telegram-bot"
        ) from exc

    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN belum diset di environment/.env")

    app = ApplicationBuilder().token(token).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", start))
    app.add_handler(CommandHandler("cari", cari))
    app.add_handler(CommandHandler("laporan", laporan))
    return app


def main() -> None:
    """Jalankan bot Telegram dengan polling."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    app = build_application()
    logger.info("Bot Telegram CekLabel Auto mulai polling...")
    app.run_polling()


if __name__ == "__main__":
    main()
