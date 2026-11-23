"""Model pengguna dan profil kesehatan."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from flask_login import UserMixin
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import Boolean, DateTime, Integer, String
from sqlalchemy.orm import relationship

from app.extensions import db


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(UserMixin, db.Model):
    """Akun pengguna (atau sesi tamu)."""

    __tablename__ = "users"

    id = db.Column(Integer, primary_key=True)
    email = db.Column(String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(String(255), nullable=False, default="")
    display_name = db.Column(String(120), nullable=False, default="Pengguna")
    is_guest = db.Column(Boolean, default=False, nullable=False)
    created_at = db.Column(DateTime, default=_utcnow, nullable=False)

    health_profile = relationship(
        "HealthProfile", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    scans = relationship("Scan", back_populates="user", cascade="all, delete-orphan")
    chat_sessions = relationship(
        "ChatSession", back_populates="user", cascade="all, delete-orphan"
    )

    # --- Password ---------------------------------------------------------
    def set_password(self, password: str) -> None:
        """Hash password memakai bcrypt (fallback: werkzeug scrypt)."""
        if not password:
            raise ValueError("Password tidak boleh kosong")
        try:
            import bcrypt

            hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
            self.password_hash = hashed.decode("utf-8")
        except ImportError:  # pragma: no cover
            from werkzeug.security import generate_password_hash

            self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        if not self.password_hash:
            return False
        try:
            import bcrypt

            return bcrypt.checkpw(
                str(password).encode("utf-8"), self.password_hash.encode("utf-8")
            )
        except (ImportError, ValueError):  # pragma: no cover
            from werkzeug.security import check_password_hash

            return check_password_hash(self.password_hash, password)

    # --- Token reset password --------------------------------------------
    def generate_reset_token(self, expires_sec: int = 1800) -> str:
        from flask import current_app

        serializer = URLSafeTimedSerializer(current_app.config["SECRET_KEY"])
        return serializer.dumps(str(self.id), salt="ceklabel-password-reset")

    @staticmethod
    def verify_reset_token(token: str, max_age: int = 1800):
        from flask import current_app

        from app.extensions import db

        serializer = URLSafeTimedSerializer(current_app.config["SECRET_KEY"])
        try:
            user_id = serializer.loads(
                token, salt="ceklabel-password-reset", max_age=max_age
            )
        except (BadSignature, SignatureExpired):
            return None
        return db.session.get(User, int(user_id))

    @property
    def is_active(self) -> bool:  # UserMixin already provides this; kept explicit
        return True

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "email": self.email,
            "display_name": self.display_name,
            "is_guest": self.is_guest,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    def __repr__(self) -> str:  # pragma: no cover
        return f"<User {self.email}>"


class HealthProfile(db.Model):
    """Profil kesehatan sensitif yang dipakai mesin skor personal."""

    __tablename__ = "health_profiles"

    id = db.Column(Integer, primary_key=True)
    user_id = db.Column(
        Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    allergens = db.Column(db.JSON, default=list, nullable=False)
    conditions = db.Column(db.JSON, default=list, nullable=False)
    daily_sugar_limit_g = db.Column(db.Float, default=50.0, nullable=False)
    daily_sodium_limit_mg = db.Column(db.Float, default=2000.0, nullable=False)
    child_age_years = db.Column(Integer, nullable=True)
    notes = db.Column(db.String(500), nullable=True)
    updated_at = db.Column(DateTime, default=_utcnow, onupdate=_utcnow, nullable=False)

    user = relationship("User", back_populates="health_profile")

    def has_allergen(self, name: str) -> bool:
        return str(name).strip().lower() in {
            str(a).strip().lower() for a in (self.allergens or [])
        }

    def has_condition(self, name: str) -> bool:
        return str(name).strip().lower() in {
            str(c).strip().lower() for c in (self.conditions or [])
        }

    @property
    def has_child(self) -> bool:
        return self.child_age_years is not None

    def to_dict(self) -> dict:
        return {
            "allergens": self.allergens or [],
            "conditions": self.conditions or [],
            "daily_sugar_limit_g": self.daily_sugar_limit_g,
            "daily_sodium_limit_mg": self.daily_sodium_limit_mg,
            "child_age_years": self.child_age_years,
            "notes": self.notes,
        }

    def __repr__(self) -> str:  # pragma: no cover
        return f"<HealthProfile user_id={self.user_id}>"
