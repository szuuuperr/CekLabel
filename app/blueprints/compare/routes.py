"""
Routes Blueprint Compare - Perbandingan dua produk makanan secara berdampingan.

Endpoint:
- /compare/?a=<scan_id>&b=<scan_id>  → Halaman perbandingan
- /compare/data?a=<scan_id>&b=<scan_id> → Data JSON untuk radar chart (AJAX)
"""

import logging
from flask import render_template, jsonify, request, abort, url_for
from flask_login import login_required, current_user

from app.blueprints.compare import bp
from app.extensions import db
from app.models.scan import Scan, ScanResult
from app.models.product import Product, NutritionFact

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _get_scan_data(scan_id: int, user_id: int) -> dict | None:
    """
    Ambil data lengkap scan (produk, nutrisi, hasil, bahan) sebagai dict.
    Return None jika tidak ditemukan atau bukan milik user.
    """
    scan = Scan.query.get(scan_id)
    if scan is None or scan.user_id != user_id:
        return None

    product = scan.product
    scan_result = ScanResult.query.filter_by(scan_id=scan_id).first()
    nutrition = None
    ingredients = []

    if product:
        nutrition = NutritionFact.query.filter_by(product_id=product.id).first()
        ingredients = [
            {
                "raw_text": pi.raw_text,
                "canonical": pi.ingredient.canonical_name if pi.ingredient else pi.raw_text,
                "group": pi.ingredient.group if pi.ingredient else None,
                "allergen_type": pi.ingredient.allergen_type if pi.ingredient else None,
                "confidence": round(pi.confidence, 2) if pi.confidence else None,
            }
            for pi in (product.product_ingredients or [])
        ]

    return {
        "scan_id": scan.id,
        "product": {
            "id": product.id if product else None,
            "name": product.name if product else "Produk Tidak Diketahui",
            "brand": product.brand if product else "-",
            "category": product.category if product else "-",
            "barcode": product.barcode if product else None,
        } if product else None,
        "nutrition": {
            "serving_size": nutrition.serving_size if nutrition else None,
            "serving_unit": nutrition.serving_unit if nutrition else None,
            "servings_per_pack": nutrition.servings_per_pack if nutrition else None,
            "energy_kcal": nutrition.energy_kcal if nutrition else None,
            "fat_g": nutrition.fat_g if nutrition else None,
            "sat_fat_g": nutrition.sat_fat_g if nutrition else None,
            "protein_g": nutrition.protein_g if nutrition else None,
            "carbs_g": nutrition.carbs_g if nutrition else None,
            "sugar_g": nutrition.sugar_g if nutrition else None,
            "sodium_mg": nutrition.sodium_mg if nutrition else None,
            "fiber_g": nutrition.fiber_g if nutrition else None,
        } if nutrition else None,
        "result": {
            "score": scan_result.score if scan_result else None,
            "category": scan_result.category if scan_result else None,
            "flags": scan_result.flags if scan_result else {},
            "reasons": scan_result.reasons if scan_result else [],
        } if scan_result else None,
        "ingredients": ingredients,
    }


def _score_category_badge(category: str | None) -> str:
    """Return Bootstrap badge class berdasarkan kategori skor."""
    mapping = {
        "Aman": "success",
        "Hati-hati": "warning",
        "Sebaiknya dihindari": "danger",
    }
    return mapping.get(category or "", "secondary")


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@bp.route("/")
@login_required
def compare():
    """
    Halaman perbandingan dua produk.
    Query params: a=<scan_id>, b=<scan_id>
    
    Jika param tidak ada, tampilkan form pilih scan.
    """
    scan_a_id = request.args.get("a", type=int)
    scan_b_id = request.args.get("b", type=int)

    # Daftar scan user untuk form pilih (maks 50 terbaru)
    user_scans = (
        Scan.query
        .filter(
            Scan.user_id == current_user.id,
            Scan.status.in_(["done", "needs_review"]),
            Scan.product_id.isnot(None),
        )
        .order_by(Scan.created_at.desc())
        .limit(50)
        .all()
    )

    data_a = None
    data_b = None
    error = None

    if scan_a_id and scan_b_id:
        if scan_a_id == scan_b_id:
            error = "Pilih dua produk yang berbeda untuk dibandingkan."
        else:
            data_a = _get_scan_data(scan_a_id, current_user.id)
            data_b = _get_scan_data(scan_b_id, current_user.id)

            if data_a is None:
                error = f"Scan #{scan_a_id} tidak ditemukan atau bukan milik Anda."
            elif data_b is None:
                error = f"Scan #{scan_b_id} tidak ditemukan atau bukan milik Anda."

    # Fungsi helper tersedia di template via context
    return render_template(
        "compare/compare.html",
        data_a=data_a,
        data_b=data_b,
        user_scans=user_scans,
        scan_a_id=scan_a_id,
        scan_b_id=scan_b_id,
        error=error,
        badge_class=_score_category_badge,
    )


@bp.route("/data")
@login_required
def compare_data():
    """
    Endpoint AJAX: data radar chart untuk dua produk.
    Query params: a=<scan_id>, b=<scan_id>
    
    Mengembalikan Plotly traces untuk scatterpolar (radar chart).
    """
    scan_a_id = request.args.get("a", type=int)
    scan_b_id = request.args.get("b", type=int)

    if not scan_a_id or not scan_b_id:
        return jsonify({"error": "Parameter a dan b diperlukan."}), 400

    data_a = _get_scan_data(scan_a_id, current_user.id)
    data_b = _get_scan_data(scan_b_id, current_user.id)

    if data_a is None or data_b is None:
        return jsonify({"error": "Satu atau lebih scan tidak ditemukan."}), 404

    # Dimensi radar: nama, field di nutrition, nilai max referensi
    radar_dims = [
        ("Energi (kkal)", "energy_kcal", 500),
        ("Lemak (g)", "fat_g", 30),
        ("Lemak Jenuh (g)", "sat_fat_g", 10),
        ("Gula (g)", "sugar_g", 30),
        ("Natrium (mg)", "sodium_mg", 1000),
        ("Protein (g)", "protein_g", 30),
        ("Serat (g)", "fiber_g", 10),
    ]

    theta = [d[0] for d in radar_dims]

    def build_trace(data: dict, label: str, color: str) -> dict:
        nutr = data.get("nutrition") or {}
        raw = [nutr.get(field) or 0 for _, field, _ in radar_dims]
        normalized = [
            round(min(v / max_v * 100, 100), 1)
            for v, (_, _, max_v) in zip(raw, radar_dims)
        ]
        # Tutup poligon
        return {
            "type": "scatterpolar",
            "r": normalized + [normalized[0]],
            "theta": theta + [theta[0]],
            "fill": "toself",
            "name": label,
            "opacity": 0.7,
            "line": {"color": color},
            "hovertemplate": "%{theta}: %{r:.1f}%<extra></extra>",
        }

    name_a = data_a["product"]["name"] if data_a["product"] else f"Produk A"
    name_b = data_b["product"]["name"] if data_b["product"] else f"Produk B"

    traces = [
        build_trace(data_a, name_a, "#0d6efd"),
        build_trace(data_b, name_b, "#dc3545"),
    ]

    layout = {
        "title": "Perbandingan Profil Nutrisi",
        "polar": {
            "radialaxis": {
                "visible": True,
                "range": [0, 100],
                "ticksuffix": "%",
            }
        },
        "showlegend": True,
        "legend": {"orientation": "h", "y": -0.15},
        "plot_bgcolor": "rgba(0,0,0,0)",
        "paper_bgcolor": "rgba(0,0,0,0)",
    }

    return jsonify({
        "traces": traces,
        "layout": layout,
        "product_a": name_a,
        "product_b": name_b,
    })


@bp.route("/quick")
@login_required
def quick_compare():
    """
    Redirect cepat: bandingkan dua scan terakhir dari riwayat user.
    Berguna untuk tombol "Bandingkan Terakhir".
    """
    recent = (
        Scan.query
        .filter(
            Scan.user_id == current_user.id,
            Scan.status.in_(["done", "needs_review"]),
            Scan.product_id.isnot(None),
        )
        .order_by(Scan.created_at.desc())
        .limit(2)
        .all()
    )

    if len(recent) < 2:
        from flask import flash, redirect
        flash("Butuh minimal 2 scan untuk perbandingan.", "warning")
        return redirect(url_for("compare.compare"))

    return redirect(
        url_for("compare.compare", a=recent[0].id, b=recent[1].id)
    )
