"""Daily scraper for Open Food Facts and optional store product lists.

Sources:
- Open Food Facts API (public API, preferred/legal source).
- Optional store product list URLs/files, fetched only when robots.txt allows.

Data is normalized and stored in SQLite for reporting/clustering.
"""

from __future__ import annotations

import csv
import json
import logging
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests

from .models import Product

logger = logging.getLogger(__name__)

OFF_SEARCH_URL = "https://world.openfoodfacts.net/api/v2/search"
OFF_SEARCH_FALLBACK_URLS = [
    "https://world.openfoodfacts.net/api/v2/search",
    "https://world.openfoodfacts.org/api/v2/search",
]
DEFAULT_DB = Path("instance/ceklabel_auto.sqlite3")
USER_AGENT = "CekLabelAuto/1.0 (+educational project)"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_db(db_path: str | Path = DEFAULT_DB) -> Path:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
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


def _request_json(url: str, *, params: dict[str, Any] | None = None, timeout: int = 25, retries: int = 3) -> dict[str, Any]:
    last_exc: Exception | None = None
    headers = {"User-Agent": USER_AGENT}
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=timeout)
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:
            last_exc = exc
            logger.warning("Request failed (%s/%s): %s", attempt, retries, exc)
            if attempt < retries:
                time.sleep(min(2 ** attempt, 8))
    raise RuntimeError(f"Request failed after {retries} retries: {last_exc}")


def _request_text(url: str, *, timeout: int = 25, retries: int = 3) -> str:
    last_exc: Exception | None = None
    headers = {"User-Agent": USER_AGENT}
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(url, headers=headers, timeout=timeout)
            resp.raise_for_status()
            resp.encoding = resp.encoding or "utf-8"
            return resp.text
        except Exception as exc:
            last_exc = exc
            logger.warning("Text request failed (%s/%s): %s", attempt, retries, exc)
            if attempt < retries:
                time.sleep(min(2 ** attempt, 8))
    raise RuntimeError(f"Request failed after {retries} retries: {last_exc}")


def _robots_allows(url: str, timeout: int = 15) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = RobotFileParser()
    rp.set_url(robots_url)
    try:
        resp = requests.get(robots_url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        if resp.status_code >= 400:
            # If robots is unavailable, be conservative and disallow.
            logger.warning("robots.txt unavailable (%s): %s", resp.status_code, robots_url)
            return False
        rp.parse(resp.text.splitlines())
        allowed = rp.can_fetch(USER_AGENT, url)
        if not allowed:
            logger.info("Blocked by robots.txt: %s", url)
        return allowed
    except Exception as exc:
        logger.warning("robots.txt check failed for %s: %s", url, exc)
        return False


def _clean_text(value: Any) -> str:
    text = str(value or "").replace("\xa0", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _normalize_product_row(row: dict[str, Any], *, source: str, default_url: str = "") -> Product | None:
    barcode = _clean_text(row.get("barcode") or row.get("code") or row.get("id"))
    name = _clean_text(row.get("name") or row.get("product_name") or row.get("title"))
    if not name:
        return None
    if not barcode:
        barcode = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "unknown"
    nutriments = row.get("nutriments") if isinstance(row.get("nutriments"), dict) else {}
    for key in ("sugars_100g", "salt_100g", "fat_100g", "proteins_100g"):
        if key in row and row.get(key) not in (None, ""):
            try:
                nutriments[key] = float(row[key])
            except Exception:
                pass
    return Product(
        source=source,
        barcode=barcode,
        name=name,
        brands=_clean_text(row.get("brands") or row.get("brand")),
        ingredients_text=_clean_text(row.get("ingredients_text") or row.get("ingredients")),
        nutriments=nutriments,
        categories=_clean_text(row.get("categories") or row.get("category")),
        url=_clean_text(row.get("url") or row.get("link") or default_url),
        raw=row,
    )


def fetch_open_food_facts(query: str = "", page_size: int = 20, page: int = 1) -> list[Product]:
    """Fetch products from Open Food Facts search API (.net primary, .org fallback)."""
    params = {
        "search_terms": query,
        "page_size": max(1, min(page_size, 100)),
        "page": max(1, page),
        "fields": "code,product_name,brands,ingredients_text,nutriments,categories,url",
        "json": 1,
    }
    last_exc: Exception | None = None
    for base_url in OFF_SEARCH_FALLBACK_URLS:
        try:
            payload = _request_json(base_url, params=params)
            products: list[Product] = []
            for row in payload.get("products", []) or []:
                product = _normalize_product_row(row, source="openfoodfacts")
                if product and product.barcode and product.name:
                    products.append(product)
            if base_url != OFF_SEARCH_URL:
                logger.warning("Using Open Food Facts fallback endpoint: %s", base_url)
            return products
        except Exception as exc:
            last_exc = exc
            logger.warning("OFF endpoint failed (%s): %s", base_url, exc)
    raise RuntimeError(f"All Open Food Facts endpoints failed: {last_exc}")


def _parse_store_json(payload: Any, *, source_url: str) -> list[Product]:
    if isinstance(payload, dict):
        for key in ("products", "items", "data", "results"):
            if isinstance(payload.get(key), list):
                payload = payload[key]
                break
        else:
            payload = [payload]
    if not isinstance(payload, list):
        return []
    out: list[Product] = []
    for row in payload:
        if isinstance(row, dict):
            p = _normalize_product_row(row, source=f"store:{urlparse(source_url).netloc}", default_url=source_url)
            if p:
                out.append(p)
    return out


def _parse_store_csv(text: str, *, source_url: str) -> list[Product]:
    reader = csv.DictReader(text.splitlines())
    out: list[Product] = []
    for row in reader:
        p = _normalize_product_row(dict(row), source=f"store:{urlparse(source_url).netloc}", default_url=source_url)
        if p:
            out.append(p)
    return out


def fetch_store_products(source: str, *, timeout: int = 25) -> list[Product]:
    """Fetch optional store product list from local file or robots-allowed URL.

    Supported formats: JSON list/object, CSV with headers like
    barcode,name,brands,ingredients_text,sugars_100g,salt_100g.
    """
    raw_path = Path(source)
    if raw_path.exists():
        text = raw_path.read_text(encoding="utf-8")
        if raw_path.suffix.lower() == ".csv":
            return _parse_store_csv(text, source_url=str(raw_path))
        return _parse_store_json(json.loads(text), source_url=str(raw_path))

    parsed = urlparse(source)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported store source: {source}")
    if not _robots_allows(source, timeout=min(timeout, 15)):
        raise PermissionError(f"robots.txt disallows fetching: {source}")

    headers = {"User-Agent": USER_AGENT}
    resp = requests.get(source, headers=headers, timeout=timeout)
    resp.raise_for_status()
    content_type = (resp.headers.get("Content-Type") or "").lower()
    if "json" in content_type or source.lower().endswith(".json"):
        return _parse_store_json(resp.json(), source_url=source)
    if "csv" in content_type or source.lower().endswith(".csv"):
        resp.encoding = resp.encoding or "utf-8"
        return _parse_store_csv(resp.text, source_url=source)
    # Try JSON, then CSV.
    try:
        return _parse_store_json(resp.json(), source_url=source)
    except Exception:
        resp.encoding = resp.encoding or "utf-8"
        return _parse_store_csv(resp.text, source_url=source)


def upsert_products(db_path: str | Path, products: Iterable[Product]) -> dict[str, int]:
    ensure_db(db_path)
    inserted = updated = 0
    now = _utc_now_iso()
    with sqlite3.connect(db_path) as conn:
        for p in products:
            cur = conn.execute(
                "SELECT id FROM products WHERE source=? AND barcode=?",
                (p.source, p.barcode),
            )
            row = cur.fetchone()
            payload = (
                p.source,
                p.barcode,
                p.name,
                p.brands,
                p.ingredients_text,
                json.dumps(p.nutriments, ensure_ascii=False),
                p.categories,
                p.url,
                p.fetched_at or now,
                json.dumps(p.raw, ensure_ascii=False),
            )
            if row:
                conn.execute(
                    """
                    UPDATE products
                    SET name=?, brands=?, ingredients_text=?, nutriments_json=?,
                        categories=?, url=?, fetched_at=?, raw_json=?
                    WHERE source=? AND barcode=?
                    """,
                    (
                        p.name,
                        p.brands,
                        p.ingredients_text,
                        json.dumps(p.nutriments, ensure_ascii=False),
                        p.categories,
                        p.url,
                        p.fetched_at or now,
                        json.dumps(p.raw, ensure_ascii=False),
                        p.source,
                        p.barcode,
                    ),
                )
                updated += 1
            else:
                conn.execute(
                    """
                    INSERT INTO products
                    (source, barcode, name, brands, ingredients_text, nutriments_json, categories, url, fetched_at, raw_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    payload,
                )
                inserted += 1
        conn.commit()
    return {"inserted": inserted, "updated": updated, "total": inserted + updated}


def record_scrape_run(db_path: str | Path, *, source: str, query: str, fetched: int, inserted: int, updated: int, status: str, error: str | None = None) -> None:
    ensure_db(db_path)
    started = _utc_now_iso()
    finished = _utc_now_iso()
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO scrape_runs (started_at, finished_at, source, query, fetched, inserted, updated, status, error)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (started, finished, source, query, fetched, inserted, updated, status, error),
        )
        conn.commit()


def scrape_open_food_facts(db_path: str | Path = DEFAULT_DB, query: str = "snack", page_size: int = 20, page: int = 1) -> dict[str, Any]:
    ensure_db(db_path)
    try:
        products = fetch_open_food_facts(query=query, page_size=page_size, page=page)
        stats = upsert_products(db_path, products)
        record_scrape_run(db_path, source="openfoodfacts", query=query, fetched=len(products), inserted=stats["inserted"], updated=stats["updated"], status="ok")
        return {"status": "ok", "source": "openfoodfacts", "query": query, "fetched": len(products), **stats}
    except Exception as exc:
        record_scrape_run(db_path, source="openfoodfacts", query=query, fetched=0, inserted=0, updated=0, status="error", error=str(exc))
        raise


def scrape_store_source(db_path: str | Path = DEFAULT_DB, source: str = "") -> dict[str, Any]:
    ensure_db(db_path)
    src = _clean_text(source)
    if not src:
        return {"status": "skipped", "source": "store", "query": source, "fetched": 0, "inserted": 0, "updated": 0, "total": 0}
    try:
        products = fetch_store_products(src)
        stats = upsert_products(db_path, products)
        record_scrape_run(db_path, source="store", query=src, fetched=len(products), inserted=stats["inserted"], updated=stats["updated"], status="ok")
        return {"status": "ok", "source": "store", "query": src, "fetched": len(products), **stats}
    except Exception as exc:
        record_scrape_run(db_path, source="store", query=src, fetched=0, inserted=0, updated=0, status="error", error=str(exc))
        return {"status": "error", "source": "store", "query": src, "fetched": 0, "inserted": 0, "updated": 0, "total": 0, "error": str(exc)}


def scrape_daily(db_path: str | Path = DEFAULT_DB, *, query: str = "snack", page_size: int = 20, page: int = 1, store_source: str | None = None) -> dict[str, Any]:
    """Run daily scrape: OFF + optional robots-allowed store source."""
    results = [scrape_open_food_facts(db_path=db_path, query=query, page_size=page_size, page=page)]
    if store_source:
        results.append(scrape_store_source(db_path=db_path, source=store_source))
    return {
        "status": "ok" if all(r.get("status") in {"ok", "skipped"} for r in results) else "partial",
        "results": results,
        "fetched": sum(int(r.get("fetched", 0) or 0) for r in results),
        "inserted": sum(int(r.get("inserted", 0) or 0) for r in results),
        "updated": sum(int(r.get("updated", 0) or 0) for r in results),
        "total": sum(int(r.get("total", 0) or 0) for r in results),
    }


def load_products(db_path: str | Path = DEFAULT_DB, limit: int = 50) -> list[Product]:
    ensure_db(db_path)
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT source, barcode, name, brands, ingredients_text, nutriments_json, categories, url, fetched_at, raw_json
            FROM products ORDER BY fetched_at DESC LIMIT ?
            """,
            (max(1, limit),),
        ).fetchall()
    products: list[Product] = []
    for r in rows:
        products.append(
            Product(
                source=r[0], barcode=r[1], name=r[2] or "", brands=r[3] or "", ingredients_text=r[4] or "",
                nutriments=json.loads(r[5] or "{}"), categories=r[6] or "", url=r[7] or "", fetched_at=r[8] or "", raw=json.loads(r[9] or "{}"),
            )
        )
    return products