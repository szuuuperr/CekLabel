"""
Routes Blueprint Dashboard - Halaman visualisasi data dan evaluasi model.

Endpoint:
- /dashboard/           → Halaman utama dengan UMAP cluster + distribusi gula
- /dashboard/evaluation → Metrik evaluasi model (OCR, NER, Scoring, RAG)
- /dashboard/data/umap  → Data JSON untuk Plotly UMAP (AJAX)
- /dashboard/data/sugar → Data JSON distribusi gula (AJAX)
- /dashboard/data/radar → Data JSON radar chart (AJAX)
"""

import logging
from flask import render_template, jsonify, request, abort
from flask_login import login_required, current_user
from sqlalchemy import func, case

from app.blueprints.dashboard import bp
from app.extensions import db
from app.models.product import Product, NutritionFact
from app.models.scan import Scan, ScanResult, EvalRun

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Halaman utama dashboard
# ---------------------------------------------------------------------------

@bp.route("/")
@login_required
def index():
    """
    Dashboard utama: statistik ringkas dan embedded Plotly charts.
    Data chart dimuat via AJAX dari endpoint /data/*.
    """
    # Statistik ringkas untuk kartu summary
    total_scans = Scan.query.filter_by(user_id=current_user.id).count()
    total_products = (
        db.session.query(func.count(func.distinct(Scan.product_id)))
        .filter(Scan.user_id == current_user.id, Scan.product_id.isnot(None))
        .scalar()
        or 0
    )

    # Distribusi kategori skor dari scan user
    score_dist = (
        db.session.query(ScanResult.category, func.count(ScanResult.id))
        .join(Scan, Scan.id == ScanResult.scan_id)
        .filter(Scan.user_id == current_user.id)
        .group_by(ScanResult.category)
        .all()
    )
    score_map = {cat: cnt for cat, cnt in score_dist}

    stats = {
        "total_scans": total_scans,
        "total_products": total_products,
        "aman": score_map.get("Aman", 0),
        "hati_hati": score_map.get("Hati-hati", 0),
        "dihindari": score_map.get("Sebaiknya dihindari", 0),
    }

    return render_template("dashboard/index.html", stats=stats)


@bp.route("/evaluation")
@login_required
def evaluation():
    """
    Halaman evaluasi model: menampilkan metrik terbaru untuk setiap komponen.
    """
    # Ambil eval run terbaru untuk setiap komponen
    latest_runs = (
        db.session.query(EvalRun)
        .order_by(EvalRun.created_at.desc())
        .all()
    )

    # Kelompokkan per komponen, ambil yang terbaru
    components: dict = {}
    for run in latest_runs:
        if run.component not in components:
            components[run.component] = run

    return render_template("dashboard/evaluation.html", eval_runs=components)


# ---------------------------------------------------------------------------
# Endpoint data JSON untuk Plotly (AJAX)
# ---------------------------------------------------------------------------

@bp.route("/data/umap")
@login_required
def data_umap():
    """
    Data JSON untuk scatter plot UMAP cluster produk.
    Format: Plotly-compatible traces (list of dicts dengan x, y, text, cluster).
    
    Query param:
    - limit: jumlah produk (default 500)
    """
    limit = min(int(request.args.get("limit", 500)), 2000)

    products = (
        Product.query
        .filter(
            Product.umap_x.isnot(None),
            Product.umap_y.isnot(None),
        )
        .limit(limit)
        .all()
    )

    if not products:
        return jsonify({"traces": [], "message": "Belum ada data UMAP."})

    # Kelompokkan per cluster untuk warna berbeda
    clusters: dict = {}
    for p in products:
        cid = p.cluster_id if p.cluster_id is not None else -1
        clusters.setdefault(cid, []).append(p)

    traces = []
    cluster_names = {
        -1: "Tidak terkelompok",
        0: "Cluster A",
        1: "Cluster B",
        2: "Cluster C",
        3: "Cluster D",
        4: "Cluster E",
    }

    for cid, prods in sorted(clusters.items()):
        traces.append({
            "type": "scatter",
            "mode": "markers",
            "name": cluster_names.get(cid, f"Cluster {cid}"),
            "x": [p.umap_x for p in prods],
            "y": [p.umap_y for p in prods],
            "text": [
                f"{p.name}<br>{p.brand or '-'}<br>{p.category or '-'}"
                for p in prods
            ],
            "ids": [p.id for p in prods],
            "marker": {"size": 7, "opacity": 0.7},
            "hovertemplate": "%{text}<extra></extra>",
        })

    layout = {
        "title": "Peta Cluster Produk (UMAP)",
        "xaxis": {"title": "UMAP-1", "showgrid": False, "zeroline": False},
        "yaxis": {"title": "UMAP-2", "showgrid": False, "zeroline": False},
        "hovermode": "closest",
        "legend": {"title": {"text": "Cluster"}},
        "plot_bgcolor": "rgba(0,0,0,0)",
        "paper_bgcolor": "rgba(0,0,0,0)",
    }

    return jsonify({"traces": traces, "layout": layout})


@bp.route("/data/sugar-distribution")
@login_required
def data_sugar_distribution():
    """
    Data JSON untuk histogram distribusi kadar gula antar produk.
    Hanya produk yang sudah pernah di-scan ditampilkan.
    """
    # Ambil kadar gula produk yang sudah discan user
    rows = (
        db.session.query(NutritionFact.sugar_g, Product.category, Product.name)
        .join(Product, Product.id == NutritionFact.product_id)
        .join(Scan, Scan.product_id == Product.id)
        .filter(
            Scan.user_id == current_user.id,
            NutritionFact.sugar_g.isnot(None),
        )
        .distinct()
        .all()
    )

    if not rows:
        return jsonify({"traces": [], "message": "Belum ada data distribusi gula."})

    # Semua produk (histogram)
    all_sugar = [r.sugar_g for r in rows]
    all_names = [r.name for r in rows]

    traces = [
        {
            "type": "histogram",
            "name": "Semua Produk",
            "x": all_sugar,
            "text": all_names,
            "opacity": 0.75,
            "xbins": {"size": 2},
            "hovertemplate": "Gula: %{x} g<br>Jumlah: %{y}<extra></extra>",
        }
    ]

    # Garis WHO limit (25g/hari = ~6 sdt)
    shapes = [
        {
            "type": "line",
            "x0": 25,
            "x1": 25,
            "y0": 0,
            "y1": 1,
            "yref": "paper",
            "line": {"color": "red", "dash": "dash", "width": 2},
        }
    ]
    annotations = [
        {
            "x": 25,
            "y": 1,
            "yref": "paper",
            "text": "Batas WHO 25g",
            "showarrow": False,
            "font": {"color": "red", "size": 11},
            "xanchor": "left",
        }
    ]

    layout = {
        "title": "Distribusi Kadar Gula Produk (per sajian)",
        "xaxis": {"title": "Gula (gram per sajian)"},
        "yaxis": {"title": "Jumlah Produk"},
        "shapes": shapes,
        "annotations": annotations,
        "plot_bgcolor": "rgba(0,0,0,0)",
        "paper_bgcolor": "rgba(0,0,0,0)",
    }

    return jsonify({"traces": traces, "layout": layout})


@bp.route("/data/radar")
@login_required
def data_radar():
    """
    Data JSON untuk radar chart profil nutrisi rata-rata berdasarkan kategori produk.
    
    Query param:
    - category: filter kategori produk (opsional)
    """
    category_filter = request.args.get("category", "")

    # Query nutrisi rata-rata per kategori
    base_query = (
        db.session.query(
            Product.category,
            func.avg(NutritionFact.energy_kcal).label("avg_energy"),
            func.avg(NutritionFact.fat_g).label("avg_fat"),
            func.avg(NutritionFact.sugar_g).label("avg_sugar"),
            func.avg(NutritionFact.sodium_mg).label("avg_sodium"),
            func.avg(NutritionFact.protein_g).label("avg_protein"),
            func.avg(NutritionFact.fiber_g).label("avg_fiber"),
        )
        .join(Product, Product.id == NutritionFact.product_id)
        .filter(Product.category.isnot(None))
    )

    if category_filter:
        base_query = base_query.filter(Product.category == category_filter)

    rows = base_query.group_by(Product.category).all()

    if not rows:
        return jsonify({"traces": [], "message": "Belum ada data radar."})

    # Normalisasi nilai ke 0-100 untuk perbandingan visual
    # Referensi nilai maksimum per nutrisi (per sajian tipikal)
    max_ref = {
        "Energi (kkal)": 500,
        "Lemak (g)": 25,
        "Gula (g)": 30,
        "Natrium (mg)": 800,
        "Protein (g)": 30,
        "Serat (g)": 10,
    }
    theta = list(max_ref.keys())

    traces = []
    for row in rows:
        raw_values = [
            row.avg_energy or 0,
            row.avg_fat or 0,
            row.avg_sugar or 0,
            row.avg_sodium or 0,
            row.avg_protein or 0,
            row.avg_fiber or 0,
        ]
        # Normalisasi ke persen dari nilai referensi
        normalized = [
            round(min(v / max_v * 100, 100), 1)
            for v, max_v in zip(raw_values, max_ref.values())
        ]
        normalized.append(normalized[0])  # tutup poligon

        traces.append({
            "type": "scatterpolar",
            "r": normalized + [normalized[0]],
            "theta": theta + [theta[0]],
            "fill": "toself",
            "name": row.category or "Lainnya",
            "hovertemplate": "%{theta}: %{r:.1f}%<extra></extra>",
        })

    layout = {
        "title": "Profil Nutrisi per Kategori Produk",
        "polar": {
            "radialaxis": {
                "visible": True,
                "range": [0, 100],
                "ticksuffix": "%",
            }
        },
        "showlegend": True,
        "plot_bgcolor": "rgba(0,0,0,0)",
        "paper_bgcolor": "rgba(0,0,0,0)",
    }

    return jsonify({"traces": traces, "layout": layout})


@bp.route("/data/scan-trend")
@login_required
def data_scan_trend():
    """
    Tren jumlah scan per hari selama 30 hari terakhir untuk grafik garis.
    """
    from datetime import date, timedelta
    from sqlalchemy import String, cast

    # Ambil data scan 30 hari terakhir. Cast ke String agar SQLite/PostgreSQL
    # sama-sama mengembalikan "YYYY-MM-DD" (bukan objek date yang tidak
    # dapat di-serialize oleh processor SQLAlchemy).
    thirty_days_ago = date.today() - timedelta(days=30)
    day = cast(func.date(Scan.created_at), String)
    rows = (
        db.session.query(
            day.label("scan_date"),
            func.count(Scan.id).label("scan_count"),
        )
        .filter(
            Scan.user_id == current_user.id,
            Scan.created_at >= thirty_days_ago,
        )
        .group_by(day)
        .order_by(day)
        .all()
    )

    dates = [str(r.scan_date) for r in rows]
    counts = [r.scan_count for r in rows]

    traces = [
        {
            "type": "scatter",
            "mode": "lines+markers",
            "name": "Jumlah Scan",
            "x": dates,
            "y": counts,
            "line": {"color": "#0d6efd", "width": 2},
            "marker": {"size": 6},
            "hovertemplate": "Tanggal: %{x}<br>Scan: %{y}<extra></extra>",
        }
    ]

    layout = {
        "title": "Tren Scan Harian (30 Hari Terakhir)",
        "xaxis": {"title": "Tanggal"},
        "yaxis": {"title": "Jumlah Scan", "dtick": 1},
        "plot_bgcolor": "rgba(0,0,0,0)",
        "paper_bgcolor": "rgba(0,0,0,0)",
    }

    return jsonify({"traces": traces, "layout": layout})
