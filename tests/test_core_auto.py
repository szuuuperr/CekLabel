from pathlib import Path

from core.parser import parse_ingredients
from core.report import build_daily_report
from core.scraper import ensure_db, get_database_stats, load_products, upsert_products
from core.models import Product


def test_parse_ingredients_detects_entities():
    """Parser harus mendeteksi entitas gula/pengawet/alergen dari teks komposisi."""
    parsed = parse_ingredients("Air, gula, sirup fruktosa, natrium benzoat, susu")
    assert "gula" in parsed.entities["hidden_sugars"]
    assert "sirup fruktosa" in parsed.entities["hidden_sugars"]
    assert "natrium benzoat" in parsed.entities["preservatives"]
    assert "susu" in parsed.entities["allergens"]


def test_scraper_sqlite_roundtrip(tmp_path: Path):
    """Produk yang di-upsert harus bisa dibaca kembali dari SQLite."""
    db = tmp_path / "auto.db"
    ensure_db(db)
    product = Product(source="openfoodfacts", barcode="123", name="Produk", ingredients_text="gula, garam")

    stats = upsert_products(db, [product])
    assert stats["inserted"] == 1

    loaded = load_products(db)
    assert len(loaded) == 1
    assert loaded[0].barcode == "123"


def test_daily_report(tmp_path: Path):
    """Laporan harian harus merangkum produk yang ada di database."""
    db = tmp_path / "auto.db"
    ensure_db(db)
    upsert_products(
        db,
        [
            Product(source="openfoodfacts", barcode="1", name="A", ingredients_text="gula, sirup fruktosa"),
            Product(source="openfoodfacts", barcode="2", name="B", ingredients_text="air, beras"),
        ],
    )

    summary = build_daily_report(str(db))
    assert summary["total_products"] == 2
    assert summary["headline"]
    assert len(summary["top_products"]) == 2


def test_database_stats(tmp_path: Path):
    """Statistik DB harus menampilkan total produk dan last_run."""
    db = tmp_path / "auto.db"
    ensure_db(db)
    upsert_products(db, [Product(source="openfoodfacts", barcode="1", name="A", ingredients_text="gula")])
    stats = get_database_stats(db)
    assert stats["total_products"] == 1
    assert "last_run" in stats
