"""Scraper Open Food Facts untuk CekLabel Auto.

Modul ini fokus ke satu sumber data: API publik Open Food Facts.
Alurnya sederhana:
1. Panggil endpoint search Open Food Facts.
2. Bersihkan/normalisasi data produk.
3. Simpan ke SQLite agar bisa dipakai ulang.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import requests

from .models import Product

logger = logging.getLogger(__name__)

# Endpoint API yang dipakai untuk mencari produk makanan/minuman.
OFF_SEARCH_URL = "https://world.openfoodfacts.net/api/v2/search"

# Lokasi default database SQLite lokal.
DEFAULT_DB = Path("instance/ceklabel_auto.sqlite3")

# User-Agent agar server dapat mengidentifikasi asal request.
USER_AGENT = "CekLabelAuto/1.0 (+educational project)"


def _utc_now_iso() -> str:
    """Mengembalikan waktu UTC sekarang dalam format ISO string."""
    return datetime.now(timezone.utc).isoformat()


def ensure_db(db_path: str | Path = DEFAULT_DB) -> Path:
    """Membuat database SQLite dan tabel yang dibutuhkan jika belum ada."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(path) as conn:
        # Tabel products: menyimpan data produk yang sudah dinormalisasi.
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,
                barcode TEXT NOT NULL,
                name TEXT,
                brands TEXT,
                ingredients_text TEXT,
                nutriments_json TEXT,
                categories TEXT,
                url TEXT,
                fetched_at TEXT NOT NULL,
                raw_json TEXT,
                UNIQUE(source, barcode)
            )
            """
        )
        # Tabel scrape_runs: log setiap proses scrape (untuk audit/debug).
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS scrape_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                source TEXT NOT NULL,
                query TEXT,
                fetched INTEGER DEFAULT 0,
                inserted INTEGER DEFAULT 0,
                updated INTEGER DEFAULT 0,
                status TEXT DEFAULT 'running',
                error TEXT
            )
            """
        )
        conn.commit()

    return path


def _request_json(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    timeout: int = 25,
    retries: int = 3,
) -> dict[str, Any]:
    """Ambil JSON dari URL dengan retry/backoff sederhana saat gagal."""
    last_exc: Exception | None = None
    headers = {"User-Agent": USER_AGENT}

    for attempt in range(1, retries + 1):
        try:
            response = requests.get(url, params=params, headers=headers, timeout=timeout)
            response.raise_for_status()
            return response.json()
        except Exception as exc:
            last_exc = exc
            logger.warning("Request gagal (%s/%s): %s", attempt, retries, exc)
            if attempt < retries:
                # Tunggu sebentar sebelum coba lagi: 2s, 4s, ...
                time.sleep(min(2 ** attempt, 8))

    raise RuntimeError(f"Request gagal setelah {retries} percobaan: {last_exc}")


def _clean_text(value: Any) -> str:
    """Bersihkan teks: ubah None jadi string kosong, rapikan spasi."""
    text = str(value or "").replace("\xa0", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _normalize_product_row(row: dict[str, Any]) -> Product | None:
    """Ubah satu baris data mentah API menjadi objek Product yang rapi.

    Return None jika data tidak punya nama produk (tidak berguna).
    """
    barcode = _clean_text(row.get("barcode") or row.get("code") or row.get("id"))
    name = _clean_text(row.get("name") or row.get("product_name") or row.get("title"))
    if not name:
        return None

    # Kalau barcode kosong, buat id sederhana dari nama agar tetap bisa disimpan.
    if not barcode:
        barcode = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "unknown"

    # Ambil nutrisi yang kita butuhkan; pastikan nilainya angka.
    nutriments: dict[str, Any] = row.get("nutriments") if isinstance(row.get("nutriments"), dict) else {}
    clean_nutriments: dict[str, Any] = dict(nutriments)
    for key in ("sugars_100g", "salt_100g", "fat_100g", "proteins_100g"):
        if key in row and row.get(key) not in (None, ""):
            try:
                clean_nutriments[key] = float(row[key])
            except Exception:
                pass

    return Product(
        source="openfoodfacts",
        barcode=barcode,
        name=name,
        brands=_clean_text(row.get("brands") or row.get("brand")),
        ingredients_text=_clean_text(row.get("ingredients_text") or row.get("ingredients")),
        nutriments=clean_nutriments,
        categories=_clean_text(row.get("categories") or row.get("category")),
        url=_clean_text(row.get("url") or row.get("link")),
        raw=row,
    )


def fetch_open_food_facts(query: str = "snack", page_size: int = 20, page: int = 1) -> list[Product]:
    """Ambil daftar produk dari API search Open Food Facts.

    Args:
        query: kata kunci pencarian, mis. "snack", "biscuit".
        page_size: jumlah produk per halaman (maks 100).
        page: nomor halaman.

    Returns:
        List Product yang sudah dinormalisasi.
    """
    params = {
        "search_terms": query,
        "page_size": max(1, min(page_size, 100)),
        "page": max(1, page),
        "fields": "code,product_name,brands,ingredients_text,nutriments,categories,url",
        "json": 1,
    }

    payload = _request_json(OFF_SEARCH_URL, params=params)

    products: list[Product] = []
    for row in payload.get("products", []) or []:
        product = _normalize_product_row(row)
        if product:
            products.append(product)
    return products


def upsert_products(db_path: str | Path, products: Iterable[Product]) -> dict[str, int]:
    """Simpan produk ke SQLite.

    - Jika (source, barcode) sudah ada: update datanya.
    - Jika belum ada: insert baris baru.
    """
    ensure_db(db_path)
    inserted = 0
    updated = 0
    now = _utc_now_iso()

    with sqlite3.connect(db_path) as conn:
        for product in products:
            existing = conn.execute(
                "SELECT id FROM products WHERE source=? AND barcode=?",
                (product.source, product.barcode),
            ).fetchone()

            values = (
                product.name,
                product.brands,
                product.ingredients_text,
                json.dumps(product.nutriments, ensure_ascii=False),
                product.categories,
                product.url,
                product.fetched_at or now,
                json.dumps(product.raw, ensure_ascii=False),
            )

            if existing:
                conn.execute(
                    """
                    UPDATE products
                    SET name=?, brands=?, ingredients_text=?, nutriments_json=?,
                        categories=?, url=?, fetched_at=?, raw_json=?
                    WHERE source=? AND barcode=?
                    """,
                    (*values, product.source, product.barcode),
                )
                updated += 1
            else:
                conn.execute(
                    """
                    INSERT INTO products
                    (source, barcode, name, brands, ingredients_text, nutriments_json, categories, url, fetched_at, raw_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        product.source,
                        product.barcode,
                        *values,
                    ),
                )
                inserted += 1

        conn.commit()

    return {"inserted": inserted, "updated": updated, "total": inserted + updated}


def record_scrape_run(
    db_path: str | Path,
    *,
    source: str,
    query: str,
    fetched: int,
    inserted: int,
    updated: int,
    status: str,
    error: str | None = None,
) -> None:
    """Catat hasil satu kali proses scrape ke tabel scrape_runs."""
    ensure_db(db_path)
    timestamp = _utc_now_iso()
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO scrape_runs (started_at, finished_at, source, query, fetched, inserted, updated, status, error)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (timestamp, timestamp, source, query, fetched, inserted, updated, status, error),
        )
        conn.commit()


def scrape_open_food_facts(
    db_path: str | Path = DEFAULT_DB,
    query: str = "snack",
    page_size: int = 20,
    page: int = 1,
) -> dict[str, Any]:
    """Fungsi utama scraper: ambil dari OFF, simpan ke SQLite, catat log run.

    Ini yang dipanggil oleh CLI / pipeline harian.
    """
    ensure_db(db_path)
    try:
        products = fetch_open_food_facts(query=query, page_size=page_size, page=page)
        stats = upsert_products(db_path, products)
        record_scrape_run(
            db_path,
            source="openfoodfacts",
            query=query,
            fetched=len(products),
            inserted=stats["inserted"],
            updated=stats["updated"],
            status="ok",
        )
        return {
            "status": "ok",
            "source": "openfoodfacts",
            "query": query,
            "fetched": len(products),
            **stats,
        }
    except Exception as exc:
        record_scrape_run(
            db_path,
            source="openfoodfacts",
            query=query,
            fetched=0,
            inserted=0,
            updated=0,
            status="error",
            error=str(exc),
        )
        raise


def load_products(db_path: str | Path = DEFAULT_DB, limit: int = 50) -> list[Product]:
    """Ambil produk terbaru dari SQLite."""
    ensure_db(db_path)
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT source, barcode, name, brands, ingredients_text, nutriments_json, categories, url, fetched_at, raw_json
            FROM products
            ORDER BY fetched_at DESC
            LIMIT ?
            """,
            (max(1, limit),),
        ).fetchall()

    products: list[Product] = []
    for row in rows:
        products.append(
            Product(
                source=row[0],
                barcode=row[1],
                name=row[2] or "",
                brands=row[3] or "",
                ingredients_text=row[4] or "",
                nutriments=json.loads(row[5] or "{}"),
                categories=row[6] or "",
                url=row[7] or "",
                fetched_at=row[8] or "",
                raw=json.loads(row[9] or "{}"),
            )
        )
    return products


def get_database_stats(db_path: str | Path = DEFAULT_DB) -> dict[str, Any]:
    """Ambil statistik database untuk ditampilkan di bot/CLI.

    Mengembalikan total produk dan info scrape run terakhir.
    """
    ensure_db(db_path)
    with sqlite3.connect(db_path) as conn:
        total_products = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]

        last_run_row = conn.execute(
            """
            SELECT started_at, source, query, fetched, inserted, updated, status, error
            FROM scrape_runs
            ORDER BY id DESC
            LIMIT 1
            """
        ).fetchone()

    last_run = None
    if last_run_row:
        last_run = {
            "started_at": last_run_row[0],
            "source": last_run_row[1],
            "query": last_run_row[2],
            "fetched": last_run_row[3],
            "inserted": last_run_row[4],
            "updated": last_run_row[5],
            "status": last_run_row[6],
            "error": last_run_row[7],
        }

    return {
        "total_products": int(total_products or 0),
        "last_run": last_run,
    }
