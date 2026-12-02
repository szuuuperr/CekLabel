"""Bot Telegram untuk CekLabel Auto.

Fungsi utama bot ini: trigger scraping manual dari Open Food Facts.
Command:
/start   - bantuan
/scrape  - scrape keyword lalu simpan ke SQLite
/status  - cek statistik DB dan hasil scrape terakhir
/terbaru - lihat produk terbaru dari SQLite
"""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

from dotenv import load_dotenv

from core.scraper import DEFAULT_DB, get_database_stats, load_products, scrape_open_food_facts

# Muat .env dari root project agar token terbaca saat menjalankan module langsung.
ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

logger = logging.getLogger(__name__)

# Batas aman agar command Telegram tidak membebani API/DB.
MAX_PAGE_SIZE = 20
DEFAULT_PAGE_SIZE = 10


def _db_path() -> str:
    """Ambil path database SQLite dari env, atau pakai default."""
    return os.getenv("CEKLABEL_AUTO_DB", str(DEFAULT_DB))


def _parse_args(text: str) -> list[str]:
    """Pecah argumen command: '/scrape snack 5' -> ['snack', '5']."""
    parts = (text or "").strip().split()
    return parts[1:] if len(parts) > 1 else []


def _is_authorized_chat(update) -> bool:
    """Batasi akses bot jika TELEGRAM_CHAT_ID diset.

    Jika env tidak diset, bot tetap bisa dipakai (mode lokal/pribadi).
    """
    allowed_chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not allowed_chat_id:
        return True
    chat = getattr(update, "effective_chat", None)
    return str(getattr(chat, "id", "")) == allowed_chat_id


async def _reject_if_unauthorized(update) -> bool:
    """Kirim pesan tolak jika chat tidak diizinkan. Return True jika ditolak."""
    if _is_authorized_chat(update):
        return False
    await update.message.reply_text("Chat ini tidak diizinkan menggunakan bot ini.")
    return True


async def start(update, context) -> None:
    """Tampilkan bantuan penggunaan bot."""
    if await _reject_if_unauthorized(update):
        return

    msg = (
        "CekLabel Auto Bot (Scraping Manual)\n\n"
        "Perintah:\n"
        "/scrape <keyword> [page_size] - ambil produk dari Open Food Facts dan simpan ke SQLite\n"
        "/status - lihat total produk dan hasil scrape terakhir\n"
        "/terbaru [n] - lihat n produk terbaru dari SQLite\n\n"
        "Contoh:\n"
        "/scrape snack\n"
        "/scrape biscuit 15\n"
        "/terbaru 5"
    )
    await update.message.reply_text(msg)


async def scrape(update, context) -> None:
    """Jalankan scraping manual berdasarkan keyword dari user."""
    if await _reject_if_unauthorized(update):
        return

    args = _parse_args(update.message.text)
    query = args[0].strip() if args else "snack"

    page_size = DEFAULT_PAGE_SIZE
    if len(args) > 1:
        try:
            page_size = int(args[1])
        except ValueError:
            await update.message.reply_text("page_size harus angka. Contoh: /scrape snack 10")
            return
    page_size = max(1, min(page_size, MAX_PAGE_SIZE))

    await update.message.reply_text(
        f"Mulai scraping '{query}' (page_size={page_size})...\n"
        "Mohon tunggu, saya ambil data dari Open Food Facts."
    )

    try:
        # Jalankan fungsi sync di thread agar event loop bot tidak terblokir.
        result = await asyncio.to_thread(
            scrape_open_food_facts,
            _db_path(),
            query=query,
            page_size=page_size,
            page=1,
        )
        await update.message.reply_text(
            "Scraping selesai.\n"
            f"Keyword: {result.get('query')}\n"
            f"Fetched: {result.get('fetched', 0)}\n"
            f"Inserted: {result.get('inserted', 0)}\n"
            f"Updated: {result.get('updated', 0)}"
        )
    except Exception as exc:
        logger.exception("Gagal scraping dari bot Telegram")
        await update.message.reply_text(
            "Gagal scraping. Coba lagi beberapa menit lagi.\n"
            f"Detail: {exc}"
        )


async def status(update, context) -> None:
    """Tampilkan statistik database dan hasil scrape run terakhir."""
    if await _reject_if_unauthorized(update):
        return

    try:
        stats = await asyncio.to_thread(get_database_stats, _db_path())
    except Exception as exc:
        logger.exception("Gagal ambil status DB")
        await update.message.reply_text(f"Gagal membaca status database: {exc}")
        return

    lines = ["Status CekLabel Auto", f"Total produk di DB: {stats.get('total_products', 0)}"]
    last_run = stats.get("last_run")
    if last_run:
        lines.extend(
            [
                "",
                "Scrape terakhir:",
                f"- Waktu: {last_run.get('started_at', '-')}",
                f"- Query: {last_run.get('query', '-')}",
                f"- Status: {last_run.get('status', '-')}",
                f"- Fetched: {last_run.get('fetched', 0)}",
                f"- Inserted: {last_run.get('inserted', 0)}",
                f"- Updated: {last_run.get('updated', 0)}",
            ]
        )
        if last_run.get("error"):
            lines.append(f"- Error: {last_run.get('error')}")
    else:
        lines.append("\nBelum ada riwayat scrape.")

    await update.message.reply_text("\n".join(lines)[:4000])


async def terbaru(update, context) -> None:
    """Tampilkan produk terbaru dari SQLite."""
    if await _reject_if_unauthorized(update):
        return

    args = _parse_args(update.message.text)
    limit = 5
    if args:
        try:
            limit = int(args[0])
        except ValueError:
            await update.message.reply_text("Format: /terbaru [n]. Contoh: /terbaru 5")
            return
    limit = max(1, min(limit, 20))

    try:
        products = await asyncio.to_thread(load_products, _db_path(), limit)
    except Exception as exc:
        logger.exception("Gagal ambil produk terbaru")
        await update.message.reply_text(f"Gagal membaca produk: {exc}")
        return

    if not products:
        await update.message.reply_text("Belum ada produk di database. Coba /scrape snack")
        return

    lines = [f"{len(products)} produk terbaru:"]
    for product in products:
        name = (product.name or "-")[:60]
        lines.append(f"- {name} ({product.barcode})")
    await update.message.reply_text("\n".join(lines)[:4000])


def build_application():
    """Buat Telegram Application dan daftarkan command handler.

    Membutuhkan TELEGRAM_BOT_TOKEN di env/.env.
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
    app.add_handler(CommandHandler("scrape", scrape))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("terbaru", terbaru))
    return app


def main() -> None:
    """Jalankan bot Telegram polling."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    app = build_application()
    logger.info("Bot Telegram CekLabel Auto (manual scraping) mulai polling...")
    app.run_polling()


if __name__ == "__main__":
    main()
