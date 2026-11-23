"""Data demo untuk pengembangan: kamus bahan, produk contoh, korpus, metrik."""

from __future__ import annotations

import json
from pathlib import Path

from app.extensions import db
from app.ml.dictionaries.ingredient_dict import seed_rows
from app.models.chat import CorpusChunk, CorpusDocument
from app.models.product import Ingredient, NutritionFact, Product, ProductIngredient
from app.models.scan import EvalRun

DEMO_PRODUCTS = [
    {
        "name": "Teh Manis Contoh",
        "brand": "CekLabel Demo",
        "category": "minuman",
        "ingredients": ["air", "gula", "sirup fruktosa", "ekstrak teh", "natrium benzoat"],
        "nutrition": dict(serving_size=250, serving_unit="ml", servings_per_pack=1,
                          energy_kcal=90, fat_g=0, sat_fat_g=0, protein_g=0,
                          carbs_g=22, sugar_g=20, sodium_mg=35, fiber_g=0),
    },
    {
        "name": "Air Mineral Contoh",
        "brand": "CekLabel Demo",
        "category": "minuman",
        "ingredients": ["air mineral"],
        "nutrition": dict(serving_size=500, serving_unit="ml", servings_per_pack=1,
                          energy_kcal=0, fat_g=0, sat_fat_g=0, protein_g=0,
                          carbs_g=0, sugar_g=0, sodium_mg=2, fiber_g=0),
    },
    {
        "name": "Kopi Susu Contoh",
        "brand": "CekLabel Demo",
        "category": "minuman",
        "ingredients": ["air", "susu", "gula", "kopi", "kasein"],
        "nutrition": dict(serving_size=250, serving_unit="ml", servings_per_pack=1,
                          energy_kcal=120, fat_g=4, sat_fat_g=2.5, protein_g=3,
                          carbs_g=19, sugar_g=15, sodium_mg=60, fiber_g=0),
    },
    {
        "name": "Keripik Kentang Contoh",
        "brand": "CekLabel Demo",
        "category": "camilan",
        "ingredients": ["kentang", "minyak sawit", "garam", "natrium glutamat"],
        "nutrition": dict(serving_size=50, serving_unit="g", servings_per_pack=2,
                          energy_kcal=270, fat_g=16, sat_fat_g=7, protein_g=3,
                          carbs_g=28, sugar_g=1, sodium_mg=480, fiber_g=2),
    },
    {
        "name": "Biskuit Gandum Contoh",
        "brand": "CekLabel Demo",
        "category": "camilan",
        "ingredients": ["tepung terigu", "gandum", "gula", "minyak sawit", "serat oat"],
        "nutrition": dict(serving_size=30, serving_unit="g", servings_per_pack=4,
                          energy_kcal=140, fat_g=6, sat_fat_g=2, protein_g=5,
                          carbs_g=20, sugar_g=8, sodium_mg=150, fiber_g=3),
    },
    {
        "name": "Yogurt Tawar Contoh",
        "brand": "CekLabel Demo",
        "category": "camilan",
        "ingredients": ["susu", "kultur hidup"],
        "nutrition": dict(serving_size=100, serving_unit="g", servings_per_pack=1,
                          energy_kcal=60, fat_g=3, sat_fat_g=2, protein_g=6,
                          carbs_g=5, sugar_g=4, sodium_mg=50, fiber_g=0),
    },
    {
        "name": "Soda Diet Contoh",
        "brand": "CekLabel Demo",
        "category": "minuman",
        "ingredients": ["air berkarbonasi", "aspartam", "asam sitrat", "perisa"],
        "nutrition": dict(serving_size=330, serving_unit="ml", servings_per_pack=1,
                          energy_kcal=0, fat_g=0, sat_fat_g=0, protein_g=0,
                          carbs_g=0, sugar_g=0, sodium_mg=15, fiber_g=0),
    },
    {
        "name": "Jus Apel Contoh",
        "brand": "CekLabel Demo",
        "category": "minuman",
        "ingredients": ["air", "sari buah pekat", "gula", "maltodekstrin", "sukralosa"],
        "nutrition": dict(serving_size=250, serving_unit="ml", servings_per_pack=1,
                          energy_kcal=110, fat_g=0, sat_fat_g=0, protein_g=0,
                          carbs_g=27, sugar_g=22, sodium_mg=10, fiber_g=1),
    },
]


def seed_demo_data() -> None:
    """Isi data contoh. Aman dipanggil berulang (idempoten)."""
    # 0. Akun demo untuk mencoba alur web/API.
    from app.models.user import HealthProfile, User

    demo_user = User.query.filter_by(email="demo@ceklabel.test").first()
    if demo_user is None:
        demo_user = User(email="demo@ceklabel.test", display_name="Pengguna Demo")
        demo_user.set_password("demo12345")
        db.session.add(demo_user)
        db.session.flush()
    if demo_user.health_profile is None:
        db.session.add(HealthProfile(user=demo_user))
    db.session.commit()

    # 1. Kamus bahan
    for canonical, group, aliases, allergen_type in seed_rows():
        if Ingredient.query.filter_by(canonical_name=canonical).first() is None:
            db.session.add(
                Ingredient(
                    canonical_name=canonical,
                    group=group,
                    aliases=aliases,
                    allergen_type=allergen_type,
                )
            )
    db.session.commit()

    # 2. Produk contoh
    for item in DEMO_PRODUCTS:
        product = Product.query.filter_by(name=item["name"]).first()
        if product is None:
            product = Product(
                name=item["name"],
                brand=item["brand"],
                category=item["category"],
                source="demo",
            )
            db.session.add(product)
            db.session.flush()

        if product.nutrition_facts is None:
            db.session.add(NutritionFact(product_id=product.id, **item["nutrition"]))

        if not product.product_ingredients:
            for position, raw in enumerate(item["ingredients"]):
                from app.ml.dictionaries.ingredient_dict import lookup_ingredient

                canonical, group, allergen_type = lookup_ingredient(raw)
                ingredient = Ingredient.query.filter_by(canonical_name=canonical).first()
                if ingredient is None:
                    ingredient = Ingredient(
                        canonical_name=canonical,
                        group=group,
                        aliases=[raw],
                        allergen_type=allergen_type,
                    )
                    db.session.add(ingredient)
                    db.session.flush()
                db.session.add(
                    ProductIngredient(
                        product_id=product.id,
                        ingredient_id=ingredient.id,
                        raw_text=raw,
                        position=position,
                        confidence=0.95,
                    )
                )
    db.session.commit()

    # 3. Korpus RAG dari berkas contoh (jika belum ada)
    if CorpusChunk.query.count() == 0:
        from flask import current_app

        seed_path = Path(current_app.config.get("CORPUS_DIR")) / "seed_corpus.json"
        if seed_path.exists():
            payload = json.loads(seed_path.read_text(encoding="utf-8"))
            document = CorpusDocument(
                title="Ringkasan Edukasi CekLabel (korpus contoh)",
                regulator="Kemenkes/BPOM (ringkasan, bukan dokumen resmi)",
                number_year="Edukasi/2026",
                source_url="https://www.kemenkes.go.id/",
                version="demo-1",
            )
            db.session.add(document)
            db.session.flush()
            for chunk in payload.get("chunks", []):
                db.session.add(
                    CorpusChunk(
                        document_id=document.id,
                        section=chunk.get("section"),
                        page=chunk.get("page"),
                        text=chunk.get("text", ""),
                        embedding_ref=chunk.get("chunk_id"),
                    )
                )
            db.session.commit()

    # 4. Metrik evaluasi contoh (ditandai sebagai baseline demo)
    sample_metrics = {
        "ocr": {"cer": 0.08, "wer": 0.14, "dataset": "demo-20-foto"},
        "ner": {"f1_macro": 0.82, "precision": 0.84, "recall": 0.80},
        "rag": {"source_alignment": 0.86, "refusal_accuracy": 0.9},
        "cluster": {"silhouette": 0.31, "n_clusters": 3},
    }
    for component, metrics in sample_metrics.items():
        exists = EvalRun.query.filter_by(component=component, dataset_version="demo-1").first()
        if exists is None:
            db.session.add(
                EvalRun(
                    component=component,
                    metrics=metrics,
                    dataset_version="demo-1",
                    notes="Metrik ilustratif untuk demo; ukur dengan dataset nyata sebelum pelaporan.",
                )
            )
    db.session.commit()
