from pathlib import Path

from core.models import Product
from core.parser import parse_ingredients
from core.rules import evaluate, rule, registered_rules, clear_rules
from core.scraper import ensure_db, upsert_products, load_products
from core.report import build_daily_report


def test_parse_ingredients_detects_entities():
    parsed = parse_ingredients("Air, gula, sirup fruktosa, natrium benzoat, susu")
    assert "gula" in parsed.entities["hidden_sugars"]
    assert "sirup fruktosa" in parsed.entities["hidden_sugars"]
    assert "natrium benzoat" in parsed.entities["preservatives"]
    assert "susu" in parsed.entities["allergens"]


def test_rule_engine_builtin_rules():
    product = Product(
        source="test",
        barcode="1",
        name="Snack",
        ingredients_text="gula, sirup glukosa, maltodekstrin, natrium benzoat, susu",
        nutriments={"sugars_100g": 20, "salt_100g": 2.5},
    )
    report = evaluate(product, context={"user_allergens": ["susu"]})
    ids = {h.rule_id for h in report.matched_hits}
    assert "gula_tersembunyi" in ids
    assert "pengawet" in ids
    assert "alergen" in ids
    assert "natrium_tinggi" in ids
    assert report.score < 100


def test_custom_rule_plugin(tmp_path):
    # register a temporary custom rule and ensure evaluator picks it up
    rule_id = "uji_plugin"
    clear = False
    try:
        @rule(rule_id, label="Uji Plugin", severity="info")
        def _tmp(product, parsed, ctx):
            return {"matched": "uji" in product.ingredients_text.lower(), "message": "ok", "score_impact": -1}

        clear = True
        report = evaluate(Product(source="t", barcode="2", name="X", ingredients_text="uji bahan"))
        assert any(h.rule_id == rule_id and h.matched for h in report.hits)
    finally:
        # remove temporary rule to avoid test leakage
        if clear:
            from core import rules

            rules._REGISTRY.pop(rule_id, None)


def test_scraper_sqlite_roundtrip(tmp_path: Path):
    db = tmp_path / "auto.db"
    ensure_db(db)
    p = Product(source="openfoodfacts", barcode="123", name="Produk", ingredients_text="gula, garam")
    stats = upsert_products(db, [p])
    assert stats["inserted"] == 1
    loaded = load_products(db)
    assert loaded[0].barcode == "123"


def test_daily_report(tmp_path: Path):
    db = tmp_path / "auto.db"
    ensure_db(db)
    upsert_products(
        db,
        [
            Product(source="openfoodfacts", barcode="1", name="A", ingredients_text="gula, sirup fruktosa, maltodekstrin"),
            Product(source="openfoodfacts", barcode="2", name="B", ingredients_text="air, beras"),
        ],
    )
    summary = build_daily_report(str(db))
    assert summary["total_products"] == 2
    assert summary["flagged_products"] >= 1
    assert "rule_counts" in summary