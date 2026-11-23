"""Layer layanan (OCR, NER, ekstraksi, skor, clustering, rekomendasi, RAG)."""

from __future__ import annotations

from typing import Any


def __getattr__(name: str) -> Any:
    """Lazy import agar modul berat (OCR/RAG) tidak dimuat saat startup."""
    mapping = {
        "get_ner_service": ("app.services.ner_service", "get_ner_service"),
        "get_extraction_service": ("app.services.extraction_service", "get_extraction_service"),
        "get_rag_service": ("app.services.rag_service", "RAGService"),
        "calculate_score": ("app.services.scoring_service", "calculate_score"),
        "score_from_scan_result": ("app.services.scoring_service", "score_from_scan_result"),
        "cluster_products": ("app.services.cluster_service", "cluster_products"),
        "get_recommendations": ("app.services.recommend_service", "get_recommendations"),
        "run_ocr_from_path": ("app.services.ocr_service", "run_ocr_from_path"),
        "run_ocr_from_array": ("app.services.ocr_service", "run_ocr_from_array"),
    }
    if name in mapping:
        from importlib import import_module

        module_name, attribute = mapping[name]
        value = getattr(import_module(module_name), attribute)
        globals()[name] = value
        return value
    raise AttributeError(name)


__all__ = list(
    {
        "get_ner_service",
        "get_extraction_service",
        "get_rag_service",
        "calculate_score",
        "score_from_scan_result",
        "cluster_products",
        "get_recommendations",
        "run_ocr_from_path",
        "run_ocr_from_array",
    }
)
