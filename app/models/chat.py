"""Model percakapan chatbot dan korpus RAG."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.extensions import db


def _utcnow():
    return datetime.utcnow()


class ChatSession(db.Model):
    """Sesi percakapan, opsional terikat pada sebuah scan."""

    __tablename__ = "chat_sessions"

    id = db.Column(Integer, primary_key=True)
    scan_id = db.Column(
        Integer, ForeignKey("scans.id", ondelete="SET NULL"), nullable=True, index=True
    )
    user_id = db.Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = db.Column(String(200), nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)

    user = relationship("User", back_populates="chat_sessions")
    scan = relationship("Scan", back_populates="chat_sessions")
    messages = relationship(
        "ChatMessage", back_populates="session", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<ChatSession {self.id} user={self.user_id}>"


class ChatMessage(db.Model):
    """Satu pesan dalam sesi chat."""

    __tablename__ = "chat_messages"

    id = db.Column(Integer, primary_key=True)
    session_id = db.Column(
        Integer, ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role = db.Column(String(20), nullable=False)
    content = db.Column(Text, nullable=False)
    refused = db.Column(Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)

    session = relationship("ChatSession", back_populates="messages")
    citations = relationship(
        "Citation", back_populates="message", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<ChatMessage {self.role} session={self.session_id}>"


class Citation(db.Model):
    """Kutipan sumber resmi yang mendukung sebuah jawaban."""

    __tablename__ = "citations"

    id = db.Column(Integer, primary_key=True)
    message_id = db.Column(
        Integer, ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_title = db.Column(String(300), nullable=False, default="")
    section = db.Column(String(200), nullable=True)
    page = db.Column(Integer, nullable=True)
    url = db.Column(String(500), nullable=True)
    chunk_id = db.Column(String(100), nullable=True)
    score = db.Column(Float, default=0.0, nullable=False)

    message = relationship("ChatMessage", back_populates="citations")

    def to_dict(self) -> dict:
        return {
            "n": self.id,
            "document": self.document_title,
            "document_title": self.document_title,
            "section": self.section,
            "page": self.page,
            "url": self.url,
            "chunk_id": self.chunk_id,
            "score": round(self.score, 3),
        }

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Citation {self.document_title}>"


class CorpusDocument(db.Model):
    """Metadata dokumen pedoman resmi yang menjadi sumber RAG."""

    __tablename__ = "corpus_documents"

    id = db.Column(Integer, primary_key=True)
    title = db.Column(String(300), nullable=False)
    regulator = db.Column(String(100), nullable=True)
    number_year = db.Column(String(100), nullable=True)
    source_url = db.Column(String(500), nullable=True)
    downloaded_at = db.Column(db.DateTime, nullable=True)
    version = db.Column(String(60), nullable=True)

    chunks = relationship(
        "CorpusChunk", back_populates="document", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<CorpusDocument {self.title}>"


class CorpusChunk(db.Model):
    """Potongan teks dokumen beserta metadata bagian/halaman."""

    __tablename__ = "corpus_chunks"

    id = db.Column(Integer, primary_key=True)
    document_id = db.Column(
        Integer, ForeignKey("corpus_documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    section = db.Column(String(200), nullable=True)
    page = db.Column(Integer, nullable=True)
    text = db.Column(Text, nullable=False)
    embedding_ref = db.Column(String(255), nullable=True)

    document = relationship("CorpusDocument", back_populates="chunks")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<CorpusChunk doc={self.document_id} section={self.section}>"
