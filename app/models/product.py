"""Model katalog produk, kamus bahan, dan fakta gizi."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Float, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.extensions import db


def _utcnow():
    return datetime.utcnow()


class Ingredient(db.Model):
    """Entitas kamus bahan dengan nama baku dan sinonim."""

    __tablename__ = "ingredients"

    id = db.Column(Integer, primary_key=True)
    canonical_name = db.Column(String(200), unique=True, nullable=False, index=True)
    group = db.Column(String(40), nullable=False, default="lain", index=True)
    aliases = db.Column(db.JSON, default=list, nullable=False)
    allergen_type = db.Column(String(60), nullable=True)

    product_ingredients = relationship(
        "ProductIngredient", back_populates="ingredient", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Ingredient {self.canonical_name} ({self.group})>"


class Product(db.Model):
    """Produk makanan/minuman kemasan hasil scan atau dari katalog."""

    __tablename__ = "products"

    id = db.Column(Integer, primary_key=True)
    name = db.Column(String(255), nullable=False, index=True)
    brand = db.Column(String(120), nullable=True)
    category = db.Column(String(60), nullable=True, index=True)
    barcode = db.Column(String(64), nullable=True, index=True)
    source = db.Column(String(20), default="user", nullable=False)
    cluster_id = db.Column(Integer, nullable=True, index=True)
    umap_x = db.Column(Float, nullable=True)
    umap_y = db.Column(Float, nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)

    product_ingredients = relationship(
        "ProductIngredient", back_populates="product", cascade="all, delete-orphan"
    )
    nutrition_facts = relationship(
        "NutritionFact",
        back_populates="product",
        uselist=False,
        cascade="all, delete-orphan",
    )
    scans = relationship("Scan", back_populates="product")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Product {self.name}>"


class ProductIngredient(db.Model):
    """Relasi banyak-ke-banyak antara Product dan Ingredient."""

    __tablename__ = "product_ingredients"

    id = db.Column(Integer, primary_key=True)
    product_id = db.Column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ingredient_id = db.Column(
        Integer, ForeignKey("ingredients.id", ondelete="SET NULL"), nullable=True, index=True
    )
    raw_text = db.Column(String(255), nullable=False)
    position = db.Column(Integer, default=0, nullable=False)
    confidence = db.Column(Float, default=1.0, nullable=False)
    verified = db.Column(db.Boolean, default=True, nullable=False)

    product = relationship("Product", back_populates="product_ingredients")
    ingredient = relationship("Ingredient", back_populates="product_ingredients")

    @property
    def group(self):
        return self.ingredient.group if self.ingredient else "lain"

    def __repr__(self) -> str:  # pragma: no cover
        return f"<ProductIngredient {self.raw_text}>"


class NutritionFact(db.Model):
    """Nilai gizi per sajian (dan ukuran sajian)."""

    __tablename__ = "nutrition_facts"

    id = db.Column(Integer, primary_key=True)
    product_id = db.Column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    serving_size = db.Column(Float, nullable=True)
    serving_unit = db.Column(String(20), nullable=True)
    servings_per_pack = db.Column(Integer, nullable=True)
    energy_kcal = db.Column(Float, nullable=True)
    fat_g = db.Column(Float, nullable=True)
    sat_fat_g = db.Column(Float, nullable=True)
    protein_g = db.Column(Float, nullable=True)
    carbs_g = db.Column(Float, nullable=True)
    sugar_g = db.Column(Float, nullable=True)
    sodium_mg = db.Column(Float, nullable=True)
    fiber_g = db.Column(Float, nullable=True)

    product = relationship("Product", back_populates="nutrition_facts")

    def to_dict(self) -> dict:
        return {
            "serving_size": self.serving_size,
            "serving_unit": self.serving_unit,
            "servings_per_pack": self.servings_per_pack,
            "energy_kcal": self.energy_kcal,
            "fat_g": self.fat_g,
            "sat_fat_g": self.sat_fat_g,
            "protein_g": self.protein_g,
            "carbs_g": self.carbs_g,
            "sugar_g": self.sugar_g,
            "sodium_mg": self.sodium_mg,
            "fiber_g": self.fiber_g,
        }

    def __repr__(self) -> str:  # pragma: no cover
        return f"<NutritionFact product_id={self.product_id}>"
