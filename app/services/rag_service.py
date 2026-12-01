"""Chatbot RAG: hybrid retrieval (BM25 + vektor), reranking, kutipan, refusal.

Korpus diambil dari tabel ``CorpusDocument``/``CorpusChunk`` bila tersedia.
Untuk demo tanpa data resmi yang diunduh, service memakai korpus contoh pada
``data/corpus/seed_corpus.json`` yang ditandai sebagai ringkasan edukasi dan
HARUS diganti dengan dokumen Kemenkes/BPOM versi terbaru sebelum produksi.

Semua jawaban wajib memiliki kutipan yang merujuk ke chunk yang benar-benar
diambil. Bila relevansi di bawah ambang batas atau topik di luar gizi/label,
service menolak menjawab (FR-043, FR-045).
"""

from __future__ import annotations

import json
import logging
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from app.ml.prompts.rag_prompts import (
    RAG_SYSTEM_PROMPT,
    REFUSAL_RESPONSE,
    build_rag_prompt,
)
from app.utils.llm_client import call_llm

logger = logging.getLogger(__name__)

ALLOWED_TOPIC_KEYWORDS = (
    "gula", "garam", "natrium", "lemak", "kalori", "energi", "gizi", "nutrisi",
    "label", "komposisi", "bahan", "alergen", "alergi", "makanan", "minuman",
    "kemasan", "bpom", "kemenkes", "sajian", "pemanis", "pengawet", "serat",
    "protein", "karbohidrat", "diabetes", "hipertensi", "anak", "sehat",
    "aman", "konsumsi", "pedoman", "sugar", "salt", "fat", "nutrition",
    "tersembunyi", "gizi",
)

REFUSAL_MEDICAL = (
    "Saya tidak dapat memberikan diagnosis, dosis, atau anjuran terapi. "
    "Silakan konsultasikan pertanyaan kesehatan Anda dengan dokter atau ahli gizi."
)

RRF_K = 60

DEFAULT_EMBEDDING_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DEFAULT_RERANK_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"


def _config_value(name: str, default: Any) -> Any:
    """Baca konfigurasi Flask bila tersedia, dengan fallback nilai bawaan."""
    try:
        from flask import current_app

        return current_app.config.get(name, default)
    except RuntimeError:
        try:
            from app.config import Config

            return getattr(Config, name, default)
        except Exception:  # pragma: no cover
            return default


def _config_bool(name: str, default: bool) -> bool:
    value = _config_value(name, default)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _metadata_text(value: Any) -> str | None:
    """Normalisasi metadata opsional agar None/string kosong tetap aman."""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


@dataclass
class RetrievedChunk:
    """Satu potongan dokumen hasil retrieval."""

    chunk_id: str
    document_title: str
    section: str | None
    page: int | None
    url: str | None
    text: str
    score: float = 0.0
    version: str | None = None
    year: str | None = None

    @property
    def number_year(self) -> str | None:
        """Alias untuk metadata nomor/tahun dokumen."""
        return self.year

    def to_citation(self, n: int) -> dict[str, Any]:
        return {
            "n": n,
            "document_title": self.document_title,
            "document": self.document_title,
            "section": self.section,
            "page": self.page,
            "url": self.url,
            "chunk_id": self.chunk_id,
            "score": round(self.score, 4),
            "version": self.version,
            "year": self.year,
        }


@dataclass
class RAGResponse:
    """Respons akhir chatbot."""

    answer: str
    refused: bool = False
    citations: list[dict[str, Any]] = field(default_factory=list)
    retrieved: list[RetrievedChunk] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "answer": self.answer,
            "refused": self.refused,
            "citations": self.citations,
        }


class _SimpleBM25:
    """Fallback BM25 murni Python bila ``rank_bm25`` tidak tersedia."""

    def __init__(self, tokenized: list[list[str]], k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.tokenized = tokenized
        n_docs = len(tokenized)
        self.avgdl = (sum(len(doc) for doc in tokenized) / n_docs) if n_docs else 0.0
        df: dict[str, int] = {}
        for doc in tokenized:
            for token in set(doc):
                df[token] = df.get(token, 0) + 1
        self.idf: dict[str, float] = {
            token: math.log((n_docs - freq + 0.5) / (freq + 0.5) + 1.0)
            for token, freq in df.items()
        }

    def get_scores(self, query: list[str]) -> list[float]:  # noqa: N802 - kompatibel rank_bm25
        scores: list[float] = []
        for doc in self.tokenized:
            score = 0.0
            tf: dict[str, int] = {}
            for token in doc:
                tf[token] = tf.get(token, 0) + 1
            for token in set(query):
                freq = tf.get(token, 0)
                if not freq:
                    continue
                idf = self.idf.get(token, 0.0)
                denom = freq + self.k1 * (1.0 - self.b + self.b * (len(doc) / self.avgdl if self.avgdl else 0.0))
                score += idf * (freq * (self.k1 + 1.0)) / denom
            scores.append(score)
        return scores


class BM25Retriever:
    """BM25 sederhana (opsional memakai paket ``rank_bm25``)."""

    def __init__(self) -> None:
        self.corpus: list[RetrievedChunk] = []
        self.tokenized: list[list[str]] = []
        self.bm25 = None
        self._idf: dict[str, float] = {}

    def fit(self, chunks: Iterable[RetrievedChunk]) -> None:
        self.corpus = list(chunks)
        self.tokenized = [tokenize(c.text) for c in self.corpus]
        try:
            from rank_bm25 import BM25Okapi

            self.bm25 = BM25Okapi(self.tokenized)
        except ImportError:
            self.bm25 = _SimpleBM25(self.tokenized) if self.tokenized else None
            n_docs = max(len(self.tokenized), 1)
            for tokens in self.tokenized:
                for token in set(tokens):
                    self._idf[token] = 1.0 + math.log(
                        n_docs / (1 + sum(token in doc for doc in self.tokenized))
                    )

    def search(self, query: str, top_k: int = 5) -> list[tuple[int, float]]:
        if not self.corpus:
            return []
        tokens = tokenize(query)
        if self.bm25 is not None:
            scores = self.bm25.get_scores(tokens)
        else:  # pragma: no cover
            scores = [
                sum(self._idf.get(token, 0.0) for token in tokens if token in doc)
                for doc in self.tokenized
            ]
        ordered = sorted(enumerate(scores), key=lambda item: -item[1])
        return [(idx, float(score)) for idx, score in ordered[:top_k] if score > 0]


class _SimpleSparseMatrix:
    """Matriks sparse sederhana berbasis list-of-dict untuk fallback TF-IDF."""

    def __init__(self, vectors: list[dict[int, float]]) -> None:
        self.vectors = vectors

    def __len__(self) -> int:
        return len(self.vectors)

    def __iter__(self):
        return iter(self.vectors)

    def ravel(self) -> list[float]:  # noqa: A003 - kompatibel skripsi sklearn
        raise NotImplementedError("Gunakan helper _cosine_scores untuk fallback.")

    @property
    def shape(self) -> tuple[int, int]:
        return (len(self.vectors), max((max(v.keys(), default=-1) for v in self.vectors), default=-1) + 1)

    def dot(self, other: "_SimpleSparseMatrix") -> list[float]:
        out: list[float] = []
        for row in self.vectors:
            score = 0.0
            for idx, val in row.items():
                score += val * other.vectors[0].get(idx, 0.0)
            out.append(score)
        return out

    def tolist(self) -> list[list[float]]:  # pragma: no cover - debugging only
        width = self.shape[1]
        return [[row.get(i, 0.0) for i in range(width)] for row in self.vectors]


class _SimpleTfidfVectorizer:
    """TF-IDF sederhana murni Python (fallback saat sklearn tidak tersedia)."""

    def __init__(self, lowercase: bool = True, ngram_range: tuple[int, int] = (1, 2), min_df: int = 1, sublinear_tf: bool = True) -> None:
        self.lowercase = lowercase
        self.ngram_range = ngram_range
        self.min_df = min_df
        self.sublinear_tf = sublinear_tf
        self.vocabulary_: dict[str, int] = {}
        self.idf_: dict[int, float] = {}

    @staticmethod
    def _ngrams(tokens: list[str], low: int, high: int) -> list[str]:
        out: list[str] = []
        for n in range(low, high + 1):
            for i in range(len(tokens) - n + 1):
                out.append(" ".join(tokens[i : i + n]))
        return out

    def _tokenize(self, text: str) -> list[str]:
        lowered = text.lower() if self.lowercase else text
        tokens = re.findall(r"[a-z0-9]+", lowered)
        return self._ngrams(tokens, *self.ngram_range)

    def fit_transform(self, texts: list[str]) -> _SimpleSparseMatrix:  # noqa: N802 - kompatibel sklearn
        tokenized = [self._tokenize(t) for t in texts]
        df: dict[str, int] = {}
        for tokens in tokenized:
            for token in set(tokens):
                df[token] = df.get(token, 0) + 1
        kept = sorted(t for t, freq in df.items() if freq >= self.min_df)
        self.vocabulary_ = {token: idx for idx, token in enumerate(kept)}
        n_docs = len(tokenized)
        self.idf_ = {
            idx: math.log((n_docs + 1.0) / (freq + 1.0)) + 1.0
            for token, freq in df.items()
            if token in self.vocabulary_
            for idx in [self.vocabulary_[token]]
        }
        return self._vectorize(tokenized)

    def transform(self, texts: list[str]) -> _SimpleSparseMatrix:
        tokenized = [self._tokenize(t) for t in texts]
        return self._vectorize(tokenized)

    def _vectorize(self, tokenized: list[list[str]]) -> _SimpleSparseMatrix:
        vectors: list[dict[int, float]] = []
        for tokens in tokenized:
            tf: dict[str, int] = {}
            for token in tokens:
                tf[token] = tf.get(token, 0) + 1
            vec: dict[int, float] = {}
            for token, freq in tf.items():
                idx = self.vocabulary_.get(token)
                if idx is None:
                    continue
                weight = math.log(freq) + 1.0 if self.sublinear_tf else float(freq)
                vec[idx] = weight * self.idf_.get(idx, 0.0)
            norm = math.sqrt(sum(w * w for w in vec.values())) or 1.0
            vectors.append({idx: w / norm for idx, w in vec.items()})
        return _SimpleSparseMatrix(vectors)


def _cosine_scores(query_vector: dict[int, float], matrix: _SimpleSparseMatrix) -> list[float]:
    scores: list[float] = []
    for row in matrix.vectors:
        score = sum(query_vector.get(idx, 0.0) * weight for idx, weight in row.items())
        scores.append(score)
    return scores


class VectorRetriever:
    """Retriever berbasis TF-IDF cosine (vektor sparse, tanpa model berat)."""

    def __init__(self) -> None:
        self.corpus: list[RetrievedChunk] = []
        self.vectorizer = None
        self.matrix = None

    def fit(self, chunks: Iterable[RetrievedChunk]) -> None:
        self.corpus = list(chunks)
        if not self.corpus:
            return
        try:
            from sklearn.feature_extraction.text import TfidfVectorizer

            self.vectorizer = TfidfVectorizer(
                lowercase=True, ngram_range=(1, 2), min_df=1, sublinear_tf=True
            )
            self.matrix = self.vectorizer.fit_transform([c.text for c in self.corpus])
        except Exception:
            try:
                self.vectorizer = _SimpleTfidfVectorizer(
                    lowercase=True, ngram_range=(1, 2), min_df=1, sublinear_tf=True
                )
                self.matrix = self.vectorizer.fit_transform([c.text for c in self.corpus])
            except Exception as exc:  # pragma: no cover
                logger.warning("Vector retriever tidak dapat dibangun: %s", exc)
                self.vectorizer = None

    def search(self, query: str, top_k: int = 5) -> list[tuple[int, float]]:
        if self.vectorizer is None or self.matrix is None:
            return []
        if isinstance(self.matrix, _SimpleSparseMatrix):
            query_vector = self.vectorizer.transform([query]).vectors[0]
            scores = _cosine_scores(query_vector, self.matrix)
        else:
            try:
                from sklearn.metrics.pairwise import cosine_similarity

                query_vector = self.vectorizer.transform([query])
                scores = cosine_similarity(query_vector, self.matrix).ravel()
            except Exception:  # pragma: no cover
                return []
        ordered = sorted(enumerate(scores), key=lambda item: -float(item[1]))
        return [(idx, float(score)) for idx, score in ordered[:top_k] if score > 0]


class EmbeddingRetriever:
    """Retriever semantik opsional; cosine numpy dengan fallback TF-IDF."""

    def __init__(
        self,
        enabled: bool | None = None,
        model_name: str | None = None,
        local_files_only: bool | None = None,
    ) -> None:
        self._enabled_override = None if enabled is None else bool(enabled)
        self._model_name_override = model_name
        self._local_files_only_override = (
            None if local_files_only is None else bool(local_files_only)
        )
        self.corpus: list[RetrievedChunk] = []
        self.model: Any = None
        self.embeddings: Any = None
        self._unavailable = False

    @property
    def enabled(self) -> bool:
        if self._enabled_override is not None:
            return self._enabled_override
        return _config_bool("RAG_USE_EMBEDDINGS", True)

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled_override = bool(value)

    @property
    def model_name(self) -> str:
        if self._model_name_override:
            return str(self._model_name_override)
        return str(_config_value("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL) or DEFAULT_EMBEDDING_MODEL)

    @model_name.setter
    def model_name(self, value: str) -> None:
        self._model_name_override = str(value)

    @property
    def local_files_only(self) -> bool:
        if self._local_files_only_override is not None:
            return self._local_files_only_override
        return _config_bool("RAG_MODEL_LOCAL_FILES_ONLY", True)

    @local_files_only.setter
    def local_files_only(self, value: bool) -> None:
        self._local_files_only_override = bool(value)

    def fit(self, chunks: Iterable[RetrievedChunk]) -> None:
        """Simpan korpus; model dan embedding dibuat saat pertama dibutuhkan."""
        self.corpus = list(chunks)
        self.embeddings = None

    def _load_model(self) -> bool:
        if not self.enabled or self._unavailable:
            return False
        if self.model is not None:
            return True
        try:
            from sentence_transformers import SentenceTransformer

            self.model = SentenceTransformer(
                self.model_name, local_files_only=self.local_files_only
            )
            return True
        except Exception as exc:  # pragma: no cover
            logger.debug("Embedding retriever tidak tersedia: %s", exc)
            self._unavailable = True
            self.model = None
            return False

    @property
    def available(self) -> bool:
        """Status model embedding (memuat model secara malas bila diperlukan)."""
        return self.enabled and self._load_model()

    def search(self, query: str, top_k: int = 5) -> list[tuple[int, float]]:
        if not self.enabled or not self.corpus or not self._load_model():
            return []
        try:
            import numpy as np

            query_vector = np.asarray(self.model.encode([query]), dtype=float).reshape(-1)
            if self.embeddings is None:
                self.embeddings = np.asarray(
                    self.model.encode([chunk.text for chunk in self.corpus]), dtype=float
                )
            matrix = np.asarray(self.embeddings, dtype=float)
            if matrix.ndim != 2 or query_vector.size != matrix.shape[1]:
                return []
            denominator = np.linalg.norm(matrix, axis=1) * np.linalg.norm(query_vector)
            scores = np.divide(
                matrix @ query_vector,
                denominator,
                out=np.zeros(matrix.shape[0], dtype=float),
                where=denominator != 0,
            )
            ordered = sorted(enumerate(scores), key=lambda item: -float(item[1]))
            return [(idx, float(score)) for idx, score in ordered[:top_k] if score > 0]
        except Exception as exc:  # pragma: no cover
            logger.debug("Pencarian embedding gagal, pakai TF-IDF: %s", exc)
            self._unavailable = True
            self.embeddings = None
            return []


class CrossEncoderReranker:
    """Reranking opsional; tanpa model, mengembalikan urutan RRF apa adanya."""

    def __init__(
        self,
        enabled: bool | None = None,
        model_name: str | None = None,
        local_files_only: bool | None = None,
    ) -> None:
        self._enabled_override = None if enabled is None else bool(enabled)
        self._model_name_override = model_name
        self._local_files_only_override = (
            None if local_files_only is None else bool(local_files_only)
        )
        self.model = None
        self._unavailable = False

    @property
    def enabled(self) -> bool:
        if self._enabled_override is not None:
            return self._enabled_override
        return _config_bool("RAG_ENABLE_RERANK", True)

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled_override = bool(value)

    @property
    def model_name(self) -> str:
        if self._model_name_override:
            return str(self._model_name_override)
        return str(_config_value("RAG_RERANK_MODEL", DEFAULT_RERANK_MODEL) or DEFAULT_RERANK_MODEL)

    @model_name.setter
    def model_name(self, value: str) -> None:
        self._model_name_override = str(value)

    @property
    def local_files_only(self) -> bool:
        if self._local_files_only_override is not None:
            return self._local_files_only_override
        return _config_bool("RAG_MODEL_LOCAL_FILES_ONLY", True)

    @local_files_only.setter
    def local_files_only(self, value: bool) -> None:
        self._local_files_only_override = bool(value)

    def _load_model(self) -> bool:
        if not self.enabled or self._unavailable:
            return False
        if self.model is not None:
            return True
        try:
            from sentence_transformers import CrossEncoder

            self.model = CrossEncoder(
                self.model_name, local_files_only=self.local_files_only
            )
            return True
        except Exception as exc:  # pragma: no cover
            logger.debug("Reranker tidak tersedia: %s", exc)
            self._unavailable = True
            self.model = None
            return False

    @property
    def available(self) -> bool:
        """Status model reranker (memuat model secara malas bila diperlukan)."""
        return self.enabled and self._load_model()

    def rerank(self, query: str, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
        if not self.enabled or len(chunks) <= 1 or not self._load_model():
            return chunks
        try:
            scores = self.model.predict([(query, chunk.text) for chunk in chunks])
            for chunk, score in zip(chunks, scores):
                chunk.score = float(score)
            return sorted(chunks, key=lambda chunk: -chunk.score)
        except Exception as exc:  # pragma: no cover
            logger.debug("Reranker gagal, pakai urutan RRF: %s", exc)
            self._unavailable = True
            return chunks


def tokenize(text: str) -> list[str]:
    """Tokenisasi sederhana untuk BM25."""
    return re.findall(r"[a-z0-9]+", str(text or "").lower())


def reciprocal_rank_fusion(rankings: list[list[tuple[int, float]]], k: int = RRF_K) -> list[tuple[int, float]]:
    """Gabungkan beberapa peringkat memakai Reciprocal Rank Fusion."""
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, (index, _) in enumerate(ranking, start=1):
            fused[index] = fused.get(index, 0.0) + 1.0 / (k + rank)
    return sorted(fused.items(), key=lambda item: -item[1])


def is_on_topic(query: str) -> bool:
    """Tolak pertanyaan di luar domain gizi/label pangan."""
    lowered = query.lower()
    tokens = set(tokenize(query))
    return any(
        keyword in tokens or keyword in lowered or f"{keyword} " in lowered
        for keyword in ALLOWED_TOPIC_KEYWORDS
    )


def is_medical_query(query: str) -> bool:
    lowered = query.lower()
    return any(
        phrase in lowered
        for phrase in ("diagnosis", "dosis", "obat", "terapi", "penyakit saya", "sakit saya")
    )


def load_corpus_from_db() -> list[dict[str, Any]]:
    """Ambil chunk dari database; fallback ke korpus contoh bila kosong."""
    chunks: list[dict[str, Any]] = []
    try:
        from app.extensions import db
        from app.models.chat import CorpusChunk, CorpusDocument

        rows = (
            db.session.query(CorpusChunk, CorpusDocument)
            .join(CorpusDocument, CorpusDocument.id == CorpusChunk.document_id)
            .all()
        )
        for chunk, document in rows:
            chunks.append(
                {
                    "chunk_id": f"db-{chunk.id}",
                    "document_title": document.title,
                    "section": chunk.section,
                    "page": chunk.page,
                    "url": document.source_url,
                    "text": chunk.text,
                    "version": getattr(document, "version", None),
                    "year": getattr(document, "number_year", None),
                    "number_year": getattr(document, "number_year", None),
                }
            )
    except Exception as exc:  # pragma: no cover
        logger.debug("Korpus DB tidak tersedia: %s", exc)

    if chunks:
        return chunks

    try:
        from flask import current_app

        seed_path = Path(current_app.config.get("CORPUS_DIR")) / "seed_corpus.json"
    except RuntimeError:
        seed_path = Path(__file__).resolve().parent.parent.parent / "data" / "corpus" / "seed_corpus.json"

    try:
        if seed_path.exists():
            payload = json.loads(seed_path.read_text(encoding="utf-8"))
            return payload.get("chunks", [])
    except Exception as exc:  # pragma: no cover
        logger.warning("Korpus contoh gagal dibaca: %s", exc)
    return []


class RAGIndexManager:
    """Kelola indeks retrieval (di-bangun ulang bila korpus berubah)."""

    def __init__(self) -> None:
        self.bm25 = BM25Retriever()
        self.vector = VectorRetriever()
        self.embeddings = EmbeddingRetriever()
        self.reranker = CrossEncoderReranker()
        self.chunks: list[RetrievedChunk] = []
        self._signature = ""

    def build(self, force: bool = False) -> None:
        rows = load_corpus_from_db()
        signature = json.dumps(rows, ensure_ascii=False, sort_keys=True)
        if not force and signature == self._signature:
            return
        self._signature = signature
        self.chunks = [
            RetrievedChunk(
                chunk_id=str(row.get("chunk_id", f"chunk-{idx}")),
                document_title=str(row.get("document_title", "Dokumen tanpa judul")),
                section=row.get("section"),
                page=row.get("page"),
                url=row.get("url"),
                text=str(row.get("text", "")),
                version=_metadata_text(row.get("version")),
                year=_metadata_text(row.get("year") or row.get("number_year")),
            )
            for idx, row in enumerate(rows)
        ]
        self.bm25.fit(self.chunks)
        self.vector.fit(self.chunks)
        self.embeddings.fit(self.chunks)

    def search(self, query: str, top_k: int | None = None) -> list[RetrievedChunk]:
        self.build()
        if top_k is None:
            top_k = int(_config_value("RAG_TOP_K", 5))
        if not self.chunks:
            return []

        rankings = [
            self.bm25.search(query, top_k * 2),
            self.vector.search(query, top_k * 2),
            self.embeddings.search(query, top_k * 2),
        ]
        fused = reciprocal_rank_fusion([r for r in rankings if r])[:top_k]
        results = []
        for index, score in fused:
            chunk = self.chunks[index]
            chunk.score = score
            results.append(chunk)
        return self.reranker.rerank(query, results)

    def status(self) -> dict[str, Any]:
        self.build()
        return {
            "chunks": len(self.chunks),
            "documents": len({c.document_title for c in self.chunks}),
            "bm25": self.bm25.bm25 is not None,
            "vector": self.vector.vectorizer is not None,
            "embeddings": self.embeddings.available,
            "reranker": self.reranker.available,
        }


_index_manager: RAGIndexManager | None = None


def get_index_manager() -> RAGIndexManager:
    global _index_manager
    if _index_manager is None:
        _index_manager = RAGIndexManager()
    return _index_manager


def rebuild_rag_index() -> dict[str, Any]:
    manager = RAGIndexManager()
    manager.build(force=True)
    global _index_manager
    _index_manager = manager
    return manager.status()


def get_index_status() -> dict[str, Any]:
    return get_index_manager().status()


def _product_context_text(product_context: dict | None, user_profile: dict | None) -> str:
    parts = []
    if product_context:
        if product_context.get("product_name"):
            parts.append("Produk: " + str(product_context["product_name"]))
        if product_context.get("category"):
            parts.append("Kategori: " + str(product_context["category"]))
        if product_context.get("ingredients"):
            parts.append("Bahan: " + ", ".join(map(str, product_context["ingredients"][:20])))
        if product_context.get("nutrition"):
            parts.append("Gizi: " + json.dumps(product_context["nutrition"], ensure_ascii=False))
        if product_context.get("score") is not None:
            parts.append(f"Skor personal: {product_context['score']} ({product_context.get('category', '')})")
    if user_profile:
        parts.append("Profil pengguna: " + json.dumps(user_profile, ensure_ascii=False))
    return "\n".join(parts)


def _extractive_answer(query: str, chunks: list[RetrievedChunk]) -> str:
    """Fallback jawaban: kutip kalimat paling relevan dari chunk teratas."""
    query_tokens = set(tokenize(query))
    sentences: list[tuple[float, str, int]] = []
    for n, chunk in enumerate(chunks, start=1):
        for sentence in re.split(r"(?<=[.!?])\s+", chunk.text):
            tokens = set(tokenize(sentence))
            if not tokens:
                continue
            overlap = len(query_tokens & tokens) / max(len(query_tokens), 1)
            if overlap >= 0.08 or len(sentences) < 2:
                sentences.append((overlap, sentence.strip(), n))
    sentences.sort(key=lambda item: -item[0])
    selected = sentences[:3]
    if not selected:
        for n, chunk in enumerate(chunks[:2], start=1):
            selected.append((0.0, chunk.text.strip()[:300], n))

    lines = ["Berdasarkan sumber yang tersedia:"]
    for _, sentence, n in selected:
        lines.append(f"- {sentence} [{n}]")
    lines.append(
        "Catatan: ini adalah ringkasan dari sumber yang tersedia. "
        "Untuk keputusan kesehatan, konsultasikan dengan tenaga kesehatan."
    )
    return "\n".join(lines)


def _call_generative_llm(prompt: str) -> str | None:
    """Panggil LLM generatif bila dikonfigurasi; kembalikan None bila gagal."""
    from flask import has_app_context

    if not has_app_context():
        return None
    from flask import current_app

    api_key = current_app.config.get("LLM_API_KEY")
    if not api_key:
        return None
    model = current_app.config.get("LLM_MODEL", "")
    url = current_app.config.get("LLM_API_URL", "")
    timeout = current_app.config.get("LLM_TIMEOUT", 25)
    total_timeout = current_app.config.get("LLM_TOTAL_TIMEOUT", 45)
    fallbacks = current_app.config.get("LLM_FALLBACK_MODELS") or []
    try:
        temperature = float(current_app.config.get("LLM_TEMPERATURE", 0.1))
    except (TypeError, ValueError):
        temperature = 0.1

    return call_llm(
        api_key=api_key,
        prompt=prompt,
        system=RAG_SYSTEM_PROMPT,
        temperature=temperature,
        timeout=timeout,
        total_timeout=total_timeout,
        model=model,
        url=url,
        fallbacks=fallbacks,
    )


def _validate_citations(answer: str, citations: list[dict[str, Any]]) -> bool:
    """Setiap kutipan [n] harus merujuk ke sumber yang benar-benar diambil."""
    used = {int(n) for n in re.findall(r"\[(\d+)\]", answer)}
    valid = {item["n"] for item in citations}
    return bool(used) and used.issubset(valid)


class RAGService:
    """Facade yang dipakai blueprint chat & API."""

    def __init__(self, index_manager: RAGIndexManager | None = None) -> None:
        self.index = index_manager or get_index_manager()

    def generate_response(
        self,
        query: str,
        product_context: dict | None = None,
        history: list[dict] | None = None,
        user_profile: dict | None = None,
    ) -> dict[str, Any]:
        """Jawab pertanyaan disertai kutipan, atau tolak bila tidak ada sumber."""
        query = str(query or "").strip()
        if not query:
            return RAGResponse(answer=REFUSAL_RESPONSE, refused=True).to_dict()

        if is_medical_query(query):
            return RAGResponse(answer=REFUSAL_MEDICAL, refused=True).to_dict()

        if not is_on_topic(query):
            return RAGResponse(answer=REFUSAL_RESPONSE, refused=True).to_dict()

        chunks = self.index.search(query)
        if not chunks:
            return RAGResponse(answer=REFUSAL_RESPONSE, refused=True).to_dict()

        try:
            from flask import current_app

            threshold = float(current_app.config.get("RAG_RELEVANCE_THRESHOLD", 0.28))
        except RuntimeError:
            threshold = 0.28
        query_tokens = set(tokenize(query))
        lexical_overlap = max(
            (len(query_tokens & set(tokenize(c.text))) / max(len(query_tokens), 1) for c in chunks),
            default=0.0,
        )
        best_score = max(chunks[0].score, lexical_overlap)
        if best_score < threshold:
            logger.info("RAG refusal: score=%.3f threshold=%.3f query=%s", best_score, threshold, query)
            return RAGResponse(answer=REFUSAL_RESPONSE, refused=True).to_dict()

        citations = [chunk.to_citation(n) for n, chunk in enumerate(chunks, start=1)]
        context = "\n\n".join(
            f"[{n}] {chunk.document_title} | {chunk.section or '-'} | hlm. {chunk.page or '-'}\n{chunk.text}"
            for n, chunk in enumerate(chunks, start=1)
        )
        prompt = build_rag_prompt(
            query,
            context,
            _product_context_text(product_context, user_profile),
            history,
        )
        answer = _call_generative_llm(prompt)
        if not answer or not _validate_citations(answer, citations):
            answer = _extractive_answer(query, chunks)

        return RAGResponse(answer=answer, refused=False, citations=citations, retrieved=chunks).to_dict()

    # Alias kompatibilitas
    answer = generate_response


def generate_answer(query: str, scan_context: str = "", **kwargs) -> dict[str, Any]:
    """Fungsi tingkat modul untuk pemanggil lama."""
    service = RAGService()
    product_context = {"product_name": scan_context} if isinstance(scan_context, str) and scan_context else None
    return service.generate_response(query, product_context=product_context, **kwargs)
