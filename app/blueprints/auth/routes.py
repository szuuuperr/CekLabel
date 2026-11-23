# app/blueprints/auth/routes.py
# Route-route autentikasi: register, login, logout, guest login

import logging
from datetime import timedelta

from flask import (
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user

from app.blueprints.auth import auth_bp
from app.blueprints.auth.forms import (
    GuestLoginForm,
    LoginForm,
    RegistrationForm,
    RequestPasswordResetForm,
    ResetPasswordForm,
)
from app.extensions import db
from app.models.user import HealthProfile, User

# Logger khusus untuk modul autentikasi
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _redirect_next_or(default_endpoint: str):
    """
    Redirect ke URL 'next' yang aman (hanya path relatif) atau ke endpoint default.
    Mencegah open-redirect attack.
    """
    next_url = request.args.get("next") or session.pop("next_url", None)
    if next_url and next_url.startswith("/") and not next_url.startswith("//"):
        return redirect(next_url)
    return redirect(url_for(default_endpoint))


# ---------------------------------------------------------------------------
# Register
# ---------------------------------------------------------------------------

@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Halaman registrasi akun baru."""
    # Jika sudah login, langsung ke dashboard
    if current_user.is_authenticated and not current_user.is_guest:
        return redirect(url_for("dashboard.index"))

    form = RegistrationForm()

    if form.validate_on_submit():
        try:
            # Buat pengguna baru
            user = User(
                email=form.email.data.lower().strip(),
                display_name=form.display_name.data.strip(),
                is_guest=False,
            )
            user.set_password(form.password.data)

            # Buat profil kesehatan kosong secara otomatis
            health_profile = HealthProfile(user=user)

            db.session.add(user)
            db.session.add(health_profile)
            db.session.commit()

            logger.info("Pengguna baru terdaftar: %s (ID: %s)", user.email, user.id)

            # Login otomatis setelah registrasi
            login_user(user, remember=False)

            flash(
                f"Selamat datang, {user.display_name}! Akun kamu berhasil dibuat. "
                "Lengkapi profil kesehatan untuk hasil yang lebih personal.",
                "success",
            )
            return redirect(url_for("profile.edit"))

        except Exception as exc:
            db.session.rollback()
            logger.exception("Gagal mendaftarkan pengguna: %s", exc)
            flash(
                "Terjadi kesalahan saat membuat akun. Silakan coba lagi.",
                "danger",
            )

    return render_template(
        "auth/register.html",
        form=form,
        title="Daftar Akun Baru",
    )


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------

@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Halaman login pengguna."""
    # Jika sudah login sebagai pengguna nyata, ke dashboard
    if current_user.is_authenticated and not current_user.is_guest:
        return redirect(url_for("dashboard.index"))

    form = LoginForm()
    guest_form = GuestLoginForm(prefix="guest")

    if form.validate_on_submit():
        email = form.email.data.lower().strip()
        user = User.query.filter_by(email=email, is_guest=False).first()

        # Verifikasi kredensial
        if user is None or not user.check_password(form.password.data):
            logger.warning("Percobaan login gagal untuk email: %s", email)
            flash(
                "Email atau password salah. Silakan periksa kembali.",
                "danger",
            )
            # Tambahkan sedikit delay untuk mencegah brute-force (di production gunakan rate limiting)
            return render_template(
                "auth/login.html",
                form=form,
                guest_form=guest_form,
                title="Masuk",
            )

        # Durasi sesi: 30 hari jika "ingat saya", 1 hari jika tidak
        remember_duration = timedelta(days=30) if form.remember_me.data else timedelta(days=1)
        login_user(user, remember=form.remember_me.data, duration=remember_duration)

        logger.info("Pengguna login: %s (ID: %s)", user.email, user.id)
        flash(f"Selamat datang kembali, {user.display_name}!", "success")

        return _redirect_next_or("dashboard.index")

    # Simpan URL tujuan agar bisa redirect setelah login
    if request.args.get("next"):
        session["next_url"] = request.args.get("next")

    return render_template(
        "auth/login.html",
        form=form,
        guest_form=guest_form,
        title="Masuk",
    )


# ---------------------------------------------------------------------------
# Guest Login
# ---------------------------------------------------------------------------

@auth_bp.route("/guest", methods=["POST"])
def guest_login():
    """Masuk sebagai pengguna tamu tanpa akun."""
    guest_form = GuestLoginForm(prefix="guest")

    if guest_form.validate_on_submit():
        # Buat akun tamu sementara
        import uuid
        guest_email = f"guest_{uuid.uuid4().hex[:12]}@guest.ceklabel.id"
        guest_user = User(
            email=guest_email,
            display_name="Tamu",
            is_guest=True,
        )
        # Password acak karena tidak akan digunakan
        guest_user.set_password(uuid.uuid4().hex)

        try:
            db.session.add(guest_user)
            db.session.commit()

            # Sesi tamu hanya 24 jam
            login_user(guest_user, remember=False, duration=timedelta(hours=24))

            logger.info("Pengguna tamu login: %s", guest_email)
            flash(
                "Kamu masuk sebagai tamu. Daftar akun untuk menyimpan riwayat scan.",
                "info",
            )
            return redirect(url_for("scan.new"))

        except Exception as exc:
            db.session.rollback()
            logger.exception("Gagal membuat sesi tamu: %s", exc)
            flash("Gagal memulai sesi tamu. Silakan coba lagi.", "danger")

    return redirect(url_for("auth.login"))


# ---------------------------------------------------------------------------
# Logout
# ---------------------------------------------------------------------------

@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    """Logout pengguna dan hapus sesi."""
    user_email = current_user.email
    is_guest = current_user.is_guest
    guest_id = current_user.id if is_guest else None

    logout_user()
    session.clear()

    # Hapus akun tamu setelah logout untuk menjaga kebersihan database
    if is_guest and guest_id:
        try:
            guest = User.query.get(guest_id)
            if guest and guest.is_guest:
                db.session.delete(guest)
                db.session.commit()
                logger.info("Akun tamu dihapus: %s", user_email)
        except Exception as exc:
            db.session.rollback()
            logger.warning("Gagal menghapus akun tamu %s: %s", user_email, exc)

    flash("Kamu berhasil keluar. Sampai jumpa!", "info")
    return redirect(url_for("main.index"))


# ---------------------------------------------------------------------------
# Request Password Reset
# ---------------------------------------------------------------------------

@auth_bp.route("/reset-password", methods=["GET", "POST"])
def request_password_reset():
    """Halaman permintaan reset password."""
    if current_user.is_authenticated and not current_user.is_guest:
        return redirect(url_for("dashboard.index"))

    form = RequestPasswordResetForm()

    if form.validate_on_submit():
        email = form.email.data.lower().strip()
        user = User.query.filter_by(email=email, is_guest=False).first()

        if user:
            # Di implementasi penuh: kirim email dengan token reset
            # Untuk sekarang hanya log (email service belum diimplementasi)
            token = user.generate_reset_token()
            reset_url = url_for("auth.reset_password", token=token, _external=True)
            logger.info(
                "Link reset password untuk %s: %s",
                email,
                reset_url,
            )
            # TODO: Kirim email menggunakan Flask-Mail atau SendGrid

        # Selalu tampilkan pesan sukses (agar tidak bocorkan apakah email terdaftar)
        flash(
            "Jika email ini terdaftar, link reset password akan dikirim dalam beberapa menit.",
            "info",
        )
        return redirect(url_for("auth.login"))

    return render_template(
        "auth/reset_request.html",
        form=form,
        title="Lupa Password",
    )


# ---------------------------------------------------------------------------
# Reset Password (dengan token)
# ---------------------------------------------------------------------------

@auth_bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token: str):
    """Halaman reset password menggunakan token dari email."""
    if current_user.is_authenticated and not current_user.is_guest:
        return redirect(url_for("dashboard.index"))

    # Verifikasi token
    user = User.verify_reset_token(token)
    if user is None:
        flash(
            "Link reset password tidak valid atau sudah kadaluarsa. Minta link baru.",
            "danger",
        )
        return redirect(url_for("auth.request_password_reset"))

    form = ResetPasswordForm()

    if form.validate_on_submit():
        try:
            user.set_password(form.password.data)
            db.session.commit()

            logger.info("Password berhasil direset untuk: %s", user.email)
            flash(
                "Password berhasil diperbarui! Silakan login dengan password baru.",
                "success",
            )
            return redirect(url_for("auth.login"))

        except Exception as exc:
            db.session.rollback()
            logger.exception("Gagal mereset password: %s", exc)
            flash("Terjadi kesalahan. Silakan coba lagi.", "danger")

    return render_template(
        "auth/reset_password.html",
        form=form,
        title="Reset Password",
    )
