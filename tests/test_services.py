"""Pengujian kamus bahan, NER, ekstraksi, dan RAG."""

from __future__ import annotations

from app.ml.dictionaries.ingredient_dict import (
    allergen_types_from_text,
    get_all_terms_flat,
    lookup_ingredient,
)
from app.services.extraction_service import ExtractionService
from app.services.ner_service import NERService
from app.services.rag_service import RAGService

LABEL_TEXT = """KOMPOSISI: Air, gula, sirup fruktosa, aspartam, natrium benzoat, susu.
INFORMASI NILAI GIZI
Ukuran sajian: 250 ml
Energi 90 kkal
Lemak total 0 g
Lemak jenuh 0 g
Protein 0 g
Karbohidrat 22 g
Gula 20 g
Natrium 35 mg
Serat 0 g
Mengandung susu.
"""


def test_dictionary_lookup_and_allergens():
    canonical, group, _ = lookup_ingredient("sirup jagung fruktosa tinggi")
    assert canonical == "sirup fruktosa"
    assert group == "gula"

    assert "susu" in allergen_types_from_text("Mengandung susu dan kasein")
    assert len(get_all_terms_flat()) > 100


def test_ner_labels_groups():
    entities = NERService().recognize("air, gula, aspartam, natrium benzoat, susu")
    labels = {entity.label for entity in entities}
    assert "GULA" in labels
    assert "PEMANIS" in labels
    assert "PENGAWET" in labels
    assert "ALERGEN" in labels


def test_rule_based_extraction_validates_numbers():
    result = ExtractionService().extract(LABEL_TEXT)
    data = result.data
    assert result.source == "rules"
    assert data["serving"]["size"] == 250
    assert data["serving"]["unit"] == "ml"
    assert data["nutrition_per_serving"]["sugar_g"] == 20
    assert data["nutrition_per_serving"]["sodium_mg"] == 35
    assert any(item["canonical"] == "gula" for item in data["ingredients"])
    assert any(item["allergen"] == "susu" for item in data["allergen_statements"])
    assert result.verified_fields["sugar_g"] is True


def test_extraction_rejects_fabricated_numbers():
    data, warnings, verification = ExtractionService().validate(
        {
            "product_name": "Contoh",
            "category": "minuman",
            "serving": {"size": None, "unit": None, "servings_per_pack": None},
            "ingredients": [{"raw": "air", "canonical": "air", "group": "bahan_utama", "verified": True}],
            "allergen_statements": [],
            "nutrition_per_serving": {"sugar_g": 999},
        },
        "KOMPOSISI: Air. Gula 10 g.",
    )
    assert verification["sugar_g"] is False
    assert any("sugar_g" in message for message in warnings)
    assert data["nutrition_per_serving"]["sugar_g"] == 999  # tetap ditandai, bukan dihapus


def test_rag_cites_seed_corpus_and_refuses_out_of_domain():
    service = RAGService()
    result = service.generate_response("Berapa batas konsumsi gula tambahan per hari?")
    assert result["refused"] is False
    assert result["citations"]
    assert any("[1]" in result["answer"] for _ in [0])

    refused = service.generate_response("Siapa presiden Indonesia saat ini?")
    assert refused["refused"] is True
    assert refused["citations"] == []
