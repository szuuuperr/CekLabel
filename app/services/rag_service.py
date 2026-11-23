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

import requests

from app.ml.prompts.rag_prompts import (
    RAG_SYSTEM_PROMPT,
    REFUSAL_RESPONSE,
    build_rag_prompt,
)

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
        except ImportError:  # pragma: no cover
            self.bm25 = None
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
        except Exception as exc:  # pragma: no cover
            logger.warning("Vector retriever tidak dapat dibangun: %s", exc)
            self.vectorizer = None

    def search(self, query: str, top_k: int = 5) -> list[tuple[int, float]]:
        if self.vectorizer is None or self.matrix is None:
            return []
        try:
            from sklearn.metrics.pairwise import cosine_similarity

            query_vector = self.vectorizer.transform([query])
            scores = cosine_similarity(query_vector, self.matrix).ravel()
        except Exception:  # pragma: no cover
            return []
        ordered = sorted(enumerate(scores), key=lambda item: -float(item[1]))
        return [(idx, float(score)) for idx, score in ordered[:top_k] if score > 0]


class CrossEncoderReranker:
    """Reranking opsional; tanpa model, mengembalikan urutan RRF apa adanya."""

    def __init__(self, enabled: bool = False) -> None:
        self.enabled = enabled
        self.model = None

    def rerank(self, query: str, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
        if not self.enabled or len(chunks) <= 1:
            return chunks
        try:  # pragma: no cover
            from sentence_transformers import CrossEncoder

            if self.model is None:
                self.model = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
            scores = self.model.predict([(query, c.text) for c in chunks])
            for chunk, score in zip(chunks, scores):
                chunk.score = float(score)
            return sorted(chunks, key=lambda c: -c.score)
        except Exception as exc:  # pragma: no cover
            logger.debug("Reranker tidak tersedia: %s", exc)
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
            )
            for idx, row in enumerate(rows)
        ]
        self.bm25.fit(self.chunks)
        self.vector.fit(self.chunks)

    def search(self, query: str, top_k: int | None = None) -> list[RetrievedChunk]:
        self.build()
        if top_k is None:
            try:
                from flask import current_app

                top_k = int(current_app.config.get("RAG_TOP_K", 5))
            except RuntimeError:
                top_k = 5
        if not self.chunks:
            return []

        rankings = [
            self.bm25.search(query, top_k * 2),
            self.vector.search(query, top_k * 2),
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
    model = current_app.config.get("LLM_MODEL", "gemini-1.5-flash")
    url = current_app.config.get("LLM_API_URL", "")
    timeout = current_app.config.get("LLM_TIMEOUT", 25)

    try:
        if not url:
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}"
                f":generateContent?key={api_key}"
            )
            response = requests.post(
                url,
                json={
                    "systemInstruction": {"parts": [{"text": RAG_SYSTEM_PROMPT}]},
                    "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.1},
                },
                timeout=timeout,
            )
            response.raise_for_status()
            return response.json()["candidates"][0]["content"]["parts"][0]["text"].strip()

        response = requests.post(
            url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "temperature": 0.1,
                "messages": [
                    {"role": "system", "content": RAG_SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
            },
            timeout=timeout,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"].strip()
    except Exception as exc:
        logger.warning("LLM RAG gagal, pakai jawaban ekstraktif: %s", exc)
        return None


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
