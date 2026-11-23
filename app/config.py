"""Konfigurasi aplikasi CekLabel.

Nilai dapat ditimpa lewat environment variable (lihat ``.env.example``).
Ambang batas skor sengaja disimpan di sini (bukan hardcode di service) agar
mudah diverifikasi terhadap pedoman resmi terbaru dan dapat diubah tanpa
mengubah logika penilaian.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Root proyek: dua level di atas file ini (app/config.py -> project root)
BASE_DIR = Path(__file__).resolve().parent.parent
INSTANCE_DIR = BASE_DIR / "instance"


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


class Config:
    """Konfigurasi dasar untuk semua lingkungan."""

    SECRET_KEY = os.getenv("SECRET_KEY", "ceklabel-dev-secret-key-change-me")
    MAX_CONTENT_LENGTH = _env_int("MAX_CONTENT_LENGTH", 8 * 1024 * 1024)

    # --- Database ---
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL", f"sqlite:///{INSTANCE_DIR / 'ceklabel.sqlite3'}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    # --- Upload ---
    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", str(INSTANCE_DIR / "uploads"))
    ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
    ALLOWED_IMAGE_MIME_TYPES = {
        "image/jpeg",
        "image/png",
        "image/webp",
    }
    MAX_IMAGES_PER_SCAN = 3
    MIN_IMAGE_WIDTH = 480
    MIN_IMAGE_HEIGHT = 320

    # --- Keamanan ---
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    WTF_CSRF_ENABLED = not _env_bool("DISABLE_CSRF", False)
    RATELIMIT_ENABLED = not _env_bool("DISABLE_RATELIMIT", True)
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_DEFAULT = "200 per hour;30 per minute"

    # --- Celery / Redis ---
    REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", REDIS_URL)
    CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", REDIS_URL)
    CELERY_TASK_ALWAYS_EAGER = False
    CELERY_TASK_EAGER_PROPAGATES = False
    CELERY_TASK_SERIALIZER = "json"
    CELERY_RESULT_SERIALIZER = "json"
    CELERY_TIMEZONE = "Asia/Jakarta"

    # --- LLM (opsional; aplikasi tetap berjalan dengan fallback rule-based) ---
    LLM_API_KEY = os.getenv("LLM_API_KEY", "")
    LLM_MODEL = os.getenv("LLM_MODEL", "gemini-1.5-flash")
    LLM_API_URL = os.getenv("LLM_API_URL", "")
    LLM_TIMEOUT = _env_int("LLM_TIMEOUT", 25)
    LLM_TEMPERATURE = _env_float("LLM_TEMPERATURE", 0.1)

    # --- OCR / NER / RAG ---
    OCR_LANGUAGES = os.getenv("OCR_LANGUAGES", "en").split(",")
    OCR_MIN_CONFIDENCE = _env_float("OCR_MIN_CONFIDENCE", 0.45)
    NER_MODEL_NAME = os.getenv("NER_MODEL_NAME", "indobenchmark/indobert-base-p1")
    USE_FINE_TUNED_NER = _env_bool("USE_FINE_TUNED_NER", False)
    EMBEDDING_MODEL = os.getenv(
        "EMBEDDING_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    )
    RAG_TOP_K = _env_int("RAG_TOP_K", 5)
    RAG_RELEVANCE_THRESHOLD = _env_float("RAG_RELEVANCE_THRESHOLD", 0.28)
    CORPUS_DIR = os.getenv("CORPUS_DIR", str(BASE_DIR / "data" / "corpus"))

    # --- Aturan skor personal (PRD bab 11) ---
    # Batas harian rujukan; dapat disesuaikan dengan pedoman Kemenkes terbaru.
    DEFAULT_DAILY_SUGAR_LIMIT_G = _env_float("DEFAULT_DAILY_SUGAR_LIMIT_G", 50.0)
    DEFAULT_DAILY_SODIUM_LIMIT_MG = _env_float("DEFAULT_DAILY_SODIUM_LIMIT_MG", 2000.0)
    DEFAULT_DAILY_SAT_FAT_LIMIT_G = _env_float("DEFAULT_DAILY_SAT_FAT_LIMIT_G", 20.0)

    SCORING_RULES = {
        "sugar": [
            # (batas atas rasio terhadap batas harian, penalti)
            (0.10, -5),
            (0.20, -10),
            (0.30, -15),
            (0.40, -20),
            (0.50, -30),
            (float("inf"), -35),
        ],
        "hidden_sugar_min": 3,
        "hidden_sugar_penalty": -15,
        "artificial_sweetener_child_penalty": -20,
        "artificial_sweetener_penalty": -8,
        "preservative_penalty": -10,
        "sodium": [
            (0.10, -5),
            (0.20, -10),
            (0.35, -15),
            (0.50, -20),
            (float("inf"), -25),
        ],
        "sodium_hypertension_multiplier": 1.5,
        "sat_fat_penalty": -10,
        "fiber_bonus": 5,
        "protein_bonus": 3,
        "allergen_trace_penalty": -25,
    }

    SCORE_CATEGORIES = (
        (70, "Aman", "success"),
        (40, "Hati-hati", "warning"),
        (0, "Sebaiknya dihindari", "danger"),
    )

    DISCLAIMER = (
        "CekLabel adalah alat edukasi, bukan alat diagnosis dan bukan pengganti "
        "saran tenaga kesehatan. Untuk alergi berat, selalu periksa label fisik "
        "produk dan konsultasikan dengan dokter atau ahli gizi."
    )

    @staticmethod
    def init_app(app):
        """Hook tambahan setelah konfigurasi dimuat (opsional)."""
        for folder in (app.config["UPLOAD_FOLDER"], app.instance_path):
            Path(folder).mkdir(parents=True, exist_ok=True)


class DevelopmentConfig(Config):
    DEBUG = True
    TESTING = False
    EXPLAIN_TEMPLATE_LOADING = False


class TestingConfig(Config):
    TESTING = True
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = os.getenv("TEST_DATABASE_URL", "sqlite:///:memory:")
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
    CELERY_TASK_ALWAYS_EAGER = True
    CELERY_TASK_EAGER_PROPAGATES = True
    # Eager test runs should not require a Redis broker/backend.
    CELERY_BROKER_URL = "memory://"
    CELERY_RESULT_BACKEND = "cache+memory://"
    SECRET_KEY = "test-secret-key"
    SERVER_NAME = "localhost"


class ProductionConfig(Config):
    DEBUG = False
    TESTING = False
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True
    SECRET_KEY = os.getenv("SECRET_KEY", "")


config_by_name = {
    "development": DevelopmentConfig,
    "test": TestingConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
    "default": DevelopmentConfig,
}
