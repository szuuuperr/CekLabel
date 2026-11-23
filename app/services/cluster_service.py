"""Clustering produk berbasis fitur gizi dan komposisi (PRD bab 10 tahap 4).

Fitur: nilai gizi per sajian, proporsi flag bahan, dan--bila tersedia--embedding
komposisi. K-Means dipakai sebagai algoritma utama; jumlah klaster dipilih
memakai silhouette. UMAP dipakai untuk koordinat visualisasi; bila paket UMAP
tidak tersedia, fallback ke PCA.
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

from app.extensions import db
from app.models.product import NutritionFact, Product, ProductIngredient

logger = logging.getLogger(__name__)

FEATURE_FIELDS = (
    "energy_kcal",
    "fat_g",
    "sat_fat_g",
    "protein_g",
    "carbs_g",
    "sugar_g",
    "sodium_mg",
    "fiber_g",
)

FLAG_GROUPS = ("gula", "pemanis", "pengawet", "pewarna", "alergen")


def _feature_vector(product: Product) -> list[float]:
    """Bangun vektor fitur satu produk."""
    nutrition = product.nutrition_facts
    values: list[float] = []
    for field in FEATURE_FIELDS:
        value = getattr(nutrition, field, None) if nutrition else None
        values.append(float(value) if value is not None else 0.0)

    ingredients = product.product_ingredients or []
    total = max(len(ingredients), 1)
    groups = {group: 0 for group in FLAG_GROUPS}
    for item in ingredients:
        group = item.ingredient.group if item.ingredient else "lain"
        if group in groups:
            groups[group] += 1
    values.extend(groups[group] / total for group in FLAG_GROUPS)
    values.append(min(len(ingredients), 30) / 30.0)
    return values


def cluster_products(max_clusters: int = 5, persist: bool = True) -> dict[str, Any]:
    """Klasterkan seluruh produk yang memiliki data gizi.

    Returns ringkasan: ``n_products``, ``n_clusters``, ``silhouette``, dan
    ``method``.
    """
    products = (
        db.session.query(Product)
        .join(NutritionFact, NutritionFact.product_id == Product.id)
        .order_by(Product.id)
        .all()
    )
    n = len(products)
    if n == 0:
        return {"n_products": 0, "n_clusters": 0, "silhouette": None, "method": "empty"}

    matrix = np.array([_feature_vector(p) for p in products], dtype=float)
    if n < 3:
        for product in products:
            product.cluster_id = 0
        if persist:
            db.session.commit()
        return {
            "n_products": n,
            "n_clusters": 1,
            "silhouette": None,
            "method": "single-cluster",
        }

    try:
        from sklearn.cluster import KMeans
        from sklearn.metrics import silhouette_score
        from sklearn.preprocessing import StandardScaler

        scaled = StandardScaler().fit_transform(matrix)
        best_k, best_score, best_labels = 2, -1.0, None
        for k in range(2, min(max_clusters, n - 1) + 1):
            labels = KMeans(n_clusters=k, n_init=10, random_state=42).fit_predict(scaled)
            score = float(silhouette_score(scaled, labels))
            if score > best_score:
                best_k, best_score, best_labels = k, score, labels
        labels = best_labels
        method = "kmeans"
    except Exception as exc:  # pragma: no cover
        logger.warning("K-Means gagal, pakai aturan gula: %s", exc)
        labels = [0 if (p.nutrition_facts and (p.nutrition_facts.sugar_g or 0) >= 10) else 1 for p in products]
        best_score = None
        best_k = len(set(labels))
        method = "rule-based"

    # Koordinat 2D untuk peta UMAP
    coordinates = None
    try:
        import umap

        reducer = umap.UMAP(n_components=2, random_state=42, n_neighbors=min(15, n - 1))
        coordinates = reducer.fit_transform(matrix)
        method += "+umap"
    except Exception:  # pragma: no cover
        try:
            from sklearn.decomposition import PCA

            scaled = StandardScaler().fit_transform(matrix)
            coordinates = PCA(n_components=2, random_state=42).fit_transform(scaled)
            method += "+pca"
        except Exception as exc:  # pragma: no cover
            logger.warning("Reduksi dimensi gagal: %s", exc)
            coordinates = np.column_stack(
                [np.arange(n, dtype=float), np.asarray(labels, dtype=float)]
            )

    for product, label, (x, y) in zip(products, labels, coordinates):
        product.cluster_id = int(label)
        product.umap_x = float(x)
        product.umap_y = float(y)

    if persist:
        db.session.commit()

    return {
        "n_products": n,
        "n_clusters": int(best_k),
        "silhouette": None if best_score is None else round(best_score, 4),
        "method": method,
    }


def get_cluster_profiles() -> list[dict[str, Any]]:
    """Ringkasan rata-rata gizi per klaster."""
    products = Product.query.filter(Product.cluster_id.isnot(None)).all()
    clusters: dict[int, list[Product]] = {}
    for product in products:
        clusters.setdefault(product.cluster_id, []).append(product)

    profiles = []
    for cluster_id, items in sorted(clusters.items()):
        rows = [_feature_vector(p) for p in items]
        averages = np.mean(rows, axis=0)
        profiles.append(
            {
                "cluster_id": cluster_id,
                "count": len(items),
                "features": {
                    name: round(float(value), 2)
                    for name, value in zip((*FEATURE_FIELDS, *FLAG_GROUPS, "ingredient_count"), averages)
                },
                "products": [p.name for p in items[:10]],
            }
        )
    return profiles
