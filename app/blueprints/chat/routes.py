"""
Routes Blueprint Chat - Halaman chatbot untuk tanya jawab seputar label makanan.

Fitur:
- Membuka sesi chat terkait scan tertentu
- Mengirim pesan dan menerima respons RAG
- Menampilkan kutipan (citation) dari korpus regulasi
- Mendukung streaming response (SSE)
"""

import json
import logging
from flask import (
    render_template,
    redirect,
    url_for,
    request,
    jsonify,
    abort,
    g,
    Response,
    stream_with_context,
)
from flask_login import login_required, current_user

from app.blueprints.chat import bp
from app.extensions import db
from app.models.chat import ChatSession, ChatMessage, Citation
from app.models.scan import Scan, ScanResult
from app.services.rag_service import RAGService

logger = logging.getLogger(__name__)

# Inisialisasi RAG service (singleton)
_rag_service: RAGService | None = None


def get_rag_service() -> RAGService:
    """Lazy-load RAG service agar tidak memuat model saat import."""
    global _rag_service
    if _rag_service is None:
        _rag_service = RAGService()
    return _rag_service


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _get_scan_or_404(scan_id: int) -> Scan:
    """Ambil Scan milik current_user atau abort 404."""
    scan = Scan.query.get_or_404(scan_id)
    # Izinkan akses jika pemilik atau guest yang sama (by user_id)
    if scan.user_id != current_user.id:
        abort(403)
    return scan


def _get_session_or_404(session_id: int) -> ChatSession:
    """Ambil ChatSession milik current_user atau abort 404."""
    session = ChatSession.query.get_or_404(session_id)
    if session.user_id != current_user.id:
        abort(403)
    return session


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@bp.route("/scan/<int:scan_id>")
@login_required
def new_session(scan_id: int):
    """
    Buat atau lanjutkan sesi chat untuk scan tertentu.
    Jika sudah ada sesi untuk scan ini, langsung redirect ke sesi tersebut.
    """
    scan = _get_scan_or_404(scan_id)

    # Cek apakah sudah ada sesi chat untuk scan ini
    existing = ChatSession.query.filter_by(
        scan_id=scan_id, user_id=current_user.id
    ).order_by(ChatSession.created_at.desc()).first()

    if existing:
        return redirect(url_for("chat.session", session_id=existing.id))

    # Buat sesi baru
    chat_session = ChatSession(scan_id=scan_id, user_id=current_user.id)
    db.session.add(chat_session)

    # Pesan selamat datang otomatis dari sistem
    scan_result = ScanResult.query.filter_by(scan_id=scan_id).first()
    if scan_result:
        product_name = scan.product.name if scan.product else "produk ini"
        welcome_content = (
            f"Halo! Saya siap menjawab pertanyaan Anda tentang **{product_name}**. "
            f"Produk ini mendapat skor **{scan_result.score}/100** "
            f"({scan_result.category}). "
            "Apa yang ingin Anda ketahui lebih lanjut?"
        )
    else:
        welcome_content = (
            "Halo! Saya adalah asisten CekLabel. "
            "Silakan tanyakan apa saja tentang kandungan dan keamanan produk makanan ini."
        )

    welcome_msg = ChatMessage(
        session=chat_session,
        role="assistant",
        content=welcome_content,
        refused=False,
    )
    db.session.add(welcome_msg)
    db.session.commit()

    logger.info(
        "Sesi chat baru dibuat: session_id=%d, scan_id=%d, user_id=%d",
        chat_session.id,
        scan_id,
        current_user.id,
    )
    return redirect(url_for("chat.session", session_id=chat_session.id))


@bp.route("/session/<int:session_id>")
@login_required
def session(session_id: int):
    """
    Halaman utama chatbot untuk sesi tertentu.
    Menampilkan riwayat pesan beserta citation.
    """
    chat_session = _get_session_or_404(session_id)

    # Ambil semua pesan dengan citation secara eager
    messages = (
        ChatMessage.query
        .filter_by(session_id=session_id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )

    # Konteks produk dari scan terkait
    scan = chat_session.scan
    scan_result = ScanResult.query.filter_by(scan_id=scan.id).first() if scan else None

    return render_template(
        "chat/chat.html",
        chat_session=chat_session,
        messages=messages,
        scan=scan,
        scan_result=scan_result,
    )


@bp.route("/session/<int:session_id>/send", methods=["POST"])
@login_required
def send_message(session_id: int):
    """
    Endpoint AJAX untuk mengirim pesan pengguna dan mendapat respons RAG.
    Menerima JSON: {"message": "..."}
    Mengembalikan JSON: {"role": "assistant", "content": "...", "citations": [...]}
    """
    chat_session = _get_session_or_404(session_id)

    data = request.get_json(silent=True) or {}
    user_text = (data.get("message") or "").strip()

    if not user_text:
        return jsonify({"error": "Pesan tidak boleh kosong."}), 400

    if len(user_text) > 1000:
        return jsonify({"error": "Pesan terlalu panjang (maks 1000 karakter)."}), 400

    # Simpan pesan pengguna
    user_msg = ChatMessage(
        session_id=session_id,
        role="user",
        content=user_text,
        refused=False,
    )
    db.session.add(user_msg)
    db.session.flush()  # dapatkan ID tanpa commit

    # Bangun konteks produk untuk RAG
    scan = chat_session.scan
    product_context = _build_product_context(scan)

    # Ambil riwayat pesan untuk konteks multi-turn (maks 10 pesan terakhir)
    history = (
        ChatMessage.query
        .filter_by(session_id=session_id)
        .order_by(ChatMessage.created_at.desc())
        .limit(10)
        .all()
    )
    history = list(reversed(history))  # urut dari lama ke baru

    try:
        rag = get_rag_service()
        result = rag.generate_response(
            query=user_text,
            product_context=product_context,
            history=[{"role": m.role, "content": m.content} for m in history],
        )

        assistant_content = result.get("answer", "Maaf, saya tidak dapat menjawab pertanyaan tersebut.")
        refused = result.get("refused", False)
        raw_citations = result.get("citations", [])

    except Exception as exc:
        logger.exception("RAG service error pada session_id=%d: %s", session_id, exc)
        assistant_content = (
            "Maaf, terjadi kesalahan saat memproses pertanyaan Anda. "
            "Silakan coba lagi dalam beberapa saat."
        )
        refused = False
        raw_citations = []

    # Simpan respons asisten
    assistant_msg = ChatMessage(
        session_id=session_id,
        role="assistant",
        content=assistant_content,
        refused=refused,
    )
    db.session.add(assistant_msg)
    db.session.flush()

    # Simpan citation
    saved_citations = []
    for cit in raw_citations:
        citation = Citation(
            message_id=assistant_msg.id,
            document_title=cit.get("document_title", ""),
            section=cit.get("section", ""),
            page=cit.get("page"),
            url=cit.get("url", ""),
            chunk_id=cit.get("chunk_id"),
            score=cit.get("score", 0.0),
        )
        db.session.add(citation)
        saved_citations.append({
            "document_title": citation.document_title,
            "section": citation.section,
            "page": citation.page,
            "url": citation.url,
            "score": round(citation.score, 3),
        })

    db.session.commit()

    logger.info(
        "Pesan terkirim: session_id=%d, refused=%s, citations=%d",
        session_id,
        refused,
        len(saved_citations),
    )

    return jsonify({
        "role": "assistant",
        "content": assistant_content,
        "refused": refused,
        "citations": saved_citations,
        "message_id": assistant_msg.id,
    })


@bp.route("/session/<int:session_id>/history")
@login_required
def message_history(session_id: int):
    """
    Endpoint AJAX untuk mengambil riwayat pesan dalam format JSON.
    Berguna untuk reload halaman tanpa full refresh.
    """
    chat_session = _get_session_or_404(session_id)

    messages = (
        ChatMessage.query
        .filter_by(session_id=session_id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )

    result = []
    for msg in messages:
        citations = [
            {
                "document_title": c.document_title,
                "section": c.section,
                "page": c.page,
                "url": c.url,
                "score": round(c.score, 3),
            }
            for c in msg.citations
        ]
        result.append({
            "id": msg.id,
            "role": msg.role,
            "content": msg.content,
            "refused": msg.refused,
            "created_at": msg.created_at.isoformat(),
            "citations": citations,
        })

    return jsonify({"messages": result, "session_id": session_id})


@bp.route("/history")
@login_required
def history():
    """
    Daftar semua sesi chat pengguna (riwayat percakapan).
    """
    sessions = (
        ChatSession.query
        .filter_by(user_id=current_user.id)
        .order_by(ChatSession.created_at.desc())
        .limit(50)
        .all()
    )
    return render_template("chat/history.html", sessions=sessions)


# ---------------------------------------------------------------------------
# Helper internal
# ---------------------------------------------------------------------------

def _build_product_context(scan: Scan | None) -> dict:
    """
    Bangun dict konteks produk dari objek Scan untuk dikirim ke RAG service.
    """
    if scan is None:
        return {}

    ctx: dict = {}

    if scan.product:
        p = scan.product
        ctx["product_name"] = p.name
        ctx["brand"] = p.brand
        ctx["category"] = p.category

        # Daftar bahan
        ingredients = [pi.raw_text for pi in p.product_ingredients if pi.raw_text]
        ctx["ingredients"] = ingredients

        # Fakta gizi
        if p.nutrition_facts:
            nf = p.nutrition_facts
            ctx["nutrition"] = {
                "serving_size": f"{nf.serving_size} {nf.serving_unit}",
                "energy_kcal": nf.energy_kcal,
                "fat_g": nf.fat_g,
                "sat_fat_g": nf.sat_fat_g,
                "protein_g": nf.protein_g,
                "carbs_g": nf.carbs_g,
                "sugar_g": nf.sugar_g,
                "sodium_mg": nf.sodium_mg,
                "fiber_g": nf.fiber_g,
            }

    # Hasil scan
    scan_result = ScanResult.query.filter_by(scan_id=scan.id).first()
    if scan_result:
        ctx["score"] = scan_result.score
        ctx["category"] = scan_result.category
        ctx["flags"] = scan_result.flags or {}
        ctx["reasons"] = scan_result.reasons or []

    return ctx
