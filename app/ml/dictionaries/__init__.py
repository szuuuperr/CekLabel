# app/ml/dictionaries/__init__.py
# Ekspor kamus bahan untuk kemudahan import
from .ingredient_dict import (
    HIDDEN_SUGARS,
    ARTIFICIAL_SWEETENERS,
    PRESERVATIVES,
    ARTIFICIAL_COLORS,
    THICKENERS,
    FLAVOR_ENHANCERS,
    ALLERGEN_MAP,
    ALL_CATEGORIES,
    lookup_ingredient,
    get_all_terms_flat,
)

__all__ = [
    "HIDDEN_SUGARS",
    "ARTIFICIAL_SWEETENERS",
    "PRESERVATIVES",
    "ARTIFICIAL_COLORS",
    "THICKENERS",
    "FLAVOR_ENHANCERS",
    "ALLERGEN_MAP",
    "ALL_CATEGORIES",
    "lookup_ingredient",
    "get_all_terms_flat",
]
