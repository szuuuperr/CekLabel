"""Celery tasks untuk pipeline CekLabel."""

from app.tasks.pipeline_tasks import (
    cleanup_failed_scan,
    process_scan_pipeline,
    run_cluster_step,
    run_extraction_step,
    run_ner_step,
    run_ocr_step,
    run_recommendation_step,
    run_scoring_step,
)

__all__ = [
    "process_scan_pipeline",
    "run_ocr_step",
    "run_ner_step",
    "run_extraction_step",
    "run_scoring_step",
    "run_cluster_step",
    "run_recommendation_step",
    "cleanup_failed_scan",
]

# Kompatibilitas dengan kode lama yang mengimpor ``pipeline_tasks`` langsung.
pipeline_tasks = __import__("app.tasks.pipeline_tasks", fromlist=["*"])
