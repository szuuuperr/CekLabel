# app/blueprints/auth/forms.py
# Form WTForms untuk autentikasi: registrasi dan login

from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    EmailField,
    PasswordField,
    StringField,
    SubmitField,
)
from wtforms.validators import (
    DataRequired,
    Email,
    EqualTo,
    Length,
    Optional,
    Regexp,
    ValidationError,
)

from app.models.user import User


class RegistrationForm(FlaskForm):
    """Form registrasi akun baru."""

    display_name = StringField(
        "Nama Tampilan",
        validators=[
            DataRequired(message="Nama tampilan wajib diisi."),
            Length(min=2, max=80, message="Nama harus antara 2–80 karakter."),
            Regexp(
                r"^[\w\s\-\.]+$",
                message="Nama hanya boleh berisi huruf, angka, spasi, tanda hubung, dan titik.",
            ),
        ],
        render_kw={"placeholder": "Nama kamu", "autocomplete": "name"},
    )

    email = EmailField(
        "Email",
        validators=[
            DataRequired(message="Email wajib diisi."),
            Email(message="Format email tidak valid."),
            Length(max=254, message="Email terlalu panjang."),
        ],
        render_kw={"placeholder": "contoh@email.com", "autocomplete": "email"},
    )

    password = PasswordField(
        "Password",
        validators=[
            DataRequired(message="Password wajib diisi."),
            Length(min=8, max=128, message="Password minimal 8 karakter."),
            Regexp(
                r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).+$",
                message="Password harus mengandung huruf besar, huruf kecil, dan angka.",
            ),
        ],
        render_kw={"placeholder": "Min. 8 karakter", "autocomplete": "new-password"},
    )

    confirm_password = PasswordField(
        "Konfirmasi Password",
        validators=[
            DataRequired(message="Konfirmasi password wajib diisi."),
            EqualTo("password", message="Password tidak cocok."),
        ],
        render_kw={"placeholder": "Ulangi password", "autocomplete": "new-password"},
    )

    agree_terms = BooleanField(
        "Saya menyetujui syarat & ketentuan dan kebijakan privasi",
        validators=[DataRequired(message="Kamu harus menyetujui syarat & ketentuan.")],
    )

    submit = SubmitField("Daftar Sekarang")

    def validate_email(self, field: EmailField) -> None:
        """Pastikan email belum terdaftar."""
        existing = User.query.filter_by(email=field.data.lower().strip()).first()
        if existing:
            raise ValidationError(
                "Email ini sudah terdaftar. Silakan login atau gunakan email lain."
            )


class LoginForm(FlaskForm):
    """Form login pengguna."""

    email = EmailField(
        "Email",
        validators=[
            DataRequired(message="Email wajib diisi."),
            Email(message="Format email tidak valid."),
        ],
        render_kw={"placeholder": "contoh@email.com", "autocomplete": "email"},
    )

    password = PasswordField(
        "Password",
        validators=[DataRequired(message="Password wajib diisi.")],
        render_kw={"placeholder": "Password kamu", "autocomplete": "current-password"},
    )

    remember_me = BooleanField("Ingat saya selama 30 hari", default=False)

    submit = SubmitField("Masuk")


class GuestLoginForm(FlaskForm):
    """Form untuk masuk sebagai tamu (tanpa akun)."""

    submit = SubmitField("Lanjutkan sebagai Tamu")


class RequestPasswordResetForm(FlaskForm):
    """Form permintaan reset password."""

    email = EmailField(
        "Email Terdaftar",
        validators=[
            DataRequired(message="Email wajib diisi."),
            Email(message="Format email tidak valid."),
        ],
        render_kw={"placeholder": "contoh@email.com"},
    )

    submit = SubmitField("Kirim Link Reset Password")

    def validate_email(self, field: EmailField) -> None:
        """Pastikan email terdaftar di sistem."""
        user = User.query.filter_by(email=field.data.lower().strip()).first()
        if not user:
            # Pesan samar agar tidak bocorkan info pengguna terdaftar
            raise ValidationError(
                "Jika email ini terdaftar, link reset password akan dikirim."
            )


class ResetPasswordForm(FlaskForm):
    """Form reset password menggunakan token."""

    password = PasswordField(
        "Password Baru",
        validators=[
            DataRequired(message="Password baru wajib diisi."),
            Length(min=8, max=128, message="Password minimal 8 karakter."),
            Regexp(
                r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).+$",
                message="Password harus mengandung huruf besar, huruf kecil, dan angka.",
            ),
        ],
        render_kw={"placeholder": "Password baru", "autocomplete": "new-password"},
    )

    confirm_password = PasswordField(
        "Konfirmasi Password Baru",
        validators=[
            DataRequired(message="Konfirmasi password wajib diisi."),
            EqualTo("password", message="Password tidak cocok."),
        ],
        render_kw={"placeholder": "Ulangi password baru", "autocomplete": "new-password"},
    )

    submit = SubmitField("Reset Password")
