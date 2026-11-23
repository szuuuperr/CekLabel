"""Model proses scan, hasil penilaian, rekomendasi, feedback, dan evaluasi."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.extensions import db


def _utcnow():
    return datetime.utcnow()


class Scan(db.Model):
    """Satu sesi pemindaian label oleh pengguna."""

    __tablename__ = "scans"

    STATUSES = ("queued", "processing", "needs_review", "done", "failed")

    id = db.Column(Integer, primary_key=True)
    user_id = db.Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id = db.Column(
        Integer, ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True
    )
    status = db.Column(String(20), default="queued", nullable=False, index=True)
    progress = db.Column(Integer, default=0, nullable=False)
    progress_message = db.Column(String(200), default="Menunggu antrean", nullable=True)
    ocr_confidence = db.Column(Float, nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False, index=True)
    completed_at = db.Column(db.DateTime, nullable=True)

    user = relationship("User", back_populates="scans")
    product = relationship("Product", back_populates="scans")
    images = relationship(
        "ScanImage", back_populates="scan", cascade="all, delete-orphan"
    )
    result = relationship(
        "ScanResult", back_populates="scan", uselist=False, cascade="all, delete-orphan"
    )
    recommendations = relationship(
        "Recommendation", back_populates="scan", cascade="all, delete-orphan"
    )
    chat_sessions = relationship(
        "ChatSession", back_populates="scan", cascade="all, delete-orphan"
    )
    feedback = relationship(
        "Feedback", back_populates="scan", cascade="all, delete-orphan"
    )

    @property
    def is_finished(self) -> bool:
        return self.status in {"done", "needs_review", "failed"}

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Scan {self.id} status={self.status}>"


class ScanImage(db.Model):
    """Foto label yang diunggah (disimpan di storage privat)."""

    __tablename__ = "scan_images"

    id = db.Column(Integer, primary_key=True)
    scan_id = db.Column(
        Integer, ForeignKey("scans.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_path = db.Column(String(500), nullable=False)
    original_name = db.Column(String(255), nullable=True)
    type = db.Column(String(20), default="composition", nullable=False)

    scan = relationship("Scan", back_populates="images")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<ScanImage {self.type} {self.file_path}>"


class ScanResult(db.Model):
    """Hasil OCR, ekstraksi, flag, dan skor personal sebuah scan."""

    __tablename__ = "scan_results"

    id = db.Column(Integer, primary_key=True)
    scan_id = db.Column(
        Integer, ForeignKey("scans.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    ocr_text_raw = db.Column(Text, nullable=True)
    ocr_text_corrected = db.Column(Text, nullable=True)
    extracted_json = db.Column(db.JSON, default=dict, nullable=False)
    flags = db.Column(db.JSON, default=dict, nullable=False)
    score = db.Column(Integer, nullable=True)
    category = db.Column(String(40), nullable=True, index=True)
    reasons = db.Column(db.JSON, default=list, nullable=False)
    model_versions = db.Column(db.JSON, default=dict, nullable=False)

    scan = relationship("Scan", back_populates="result")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<ScanResult scan_id={self.scan_id} score={self.score}>"


class Recommendation(db.Model):
    """Produk alternatif yang disarankan untuk sebuah scan."""

    __tablename__ = "recommendations"

    id = db.Column(Integer, primary_key=True)
    scan_id = db.Column(
        Integer, ForeignKey("scans.id", ondelete="CASCADE"), nullable=False, index=True
    )
    alt_product_id = db.Column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    alt_score = db.Column(Integer, nullable=True)
    rank = db.Column(Integer, nullable=False, default=0)
    reason = db.Column(String(300), nullable=True)

    scan = relationship("Scan", back_populates="recommendations")
    product = relationship("Product")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Recommendation scan={self.scan_id} product={self.alt_product_id}>"


class Feedback(db.Model):
    """Umpan balik pengguna atas hasil scan."""

    __tablename__ = "feedback"

    id = db.Column(Integer, primary_key=True)
    scan_id = db.Column(
        Integer, ForeignKey("scans.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = db.Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rating = db.Column(Integer, nullable=False)
    comment = db.Column(String(500), nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)

    scan = relationship("Scan", back_populates="feedback")
    user = relationship("User")


class EvalRun(db.Model):
    """Catatan hasil evaluasi komponen (OCR/NER/RAG/clustering)."""

    __tablename__ = "eval_runs"

    id = db.Column(Integer, primary_key=True)
    component = db.Column(String(30), nullable=False, index=True)
    metrics = db.Column(db.JSON, default=dict, nullable=False)
    dataset_version = db.Column(String(60), nullable=True)
    notes = db.Column(Text, nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<EvalRun {self.component} {self.created_at.date()}>"
