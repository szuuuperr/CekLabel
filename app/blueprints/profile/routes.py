"""Route pengelolaan profil kesehatan dan hapus akun."""

from __future__ import annotations

import logging
import os

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.blueprints.profile import bp
from app.blueprints.profile.forms import HealthProfileForm
from app.extensions import db
from app.models.user import HealthProfile

logger = logging.getLogger(__name__)


def _get_or_create_profile() -> HealthProfile:
    profile = current_user.health_profile
    if profile is None:
        profile = HealthProfile(user=current_user)
        db.session.add(profile)
        db.session.commit()
    return profile


@bp.route("/")
@login_required
def index():
    return redirect(url_for("profile.edit"))


@bp.route("/edit", methods=["GET", "POST"])
@login_required
def edit():
    """Lihat dan ubah profil kesehatan."""
    profile = _get_or_create_profile()
    form = HealthProfileForm()

    if request.method == "GET":
        form.allergens.data = list(profile.allergens or [])
        form.conditions.data = list(profile.conditions or [])
        form.daily_sugar_limit_g.data = profile.daily_sugar_limit_g
        form.daily_sodium_limit_mg.data = profile.daily_sodium_limit_mg
        form.child_age_years.data = profile.child_age_years
        form.notes.data = profile.notes
        form.display_name.data = current_user.display_name

    if form.validate_on_submit():
        profile.allergens = list(form.allergens.data or [])
        profile.conditions = list(form.conditions.data or [])
        profile.daily_sugar_limit_g = float(form.daily_sugar_limit_g.data or 50.0)
        profile.daily_sodium_limit_mg = float(form.daily_sodium_limit_mg.data or 2000.0)
        profile.child_age_years = form.child_age_years.data
        profile.notes = form.notes.data
        if form.display_name.data:
            current_user.display_name = form.display_name.data.strip()
        db.session.commit()

        logger.info("Profil diperbarui untuk user_id=%s", current_user.id)
        flash("Profil kesehatan berhasil disimpan. Hasil scan akan lebih personal.", "success")
        return redirect(url_for("profile.edit"))

    return render_template(
        "profile/edit.html",
        form=form,
        profile=profile,
        title="Profil Kesehatan",
    )


@bp.route("/delete-account", methods=["POST"])
@login_required
def delete_account():
    """Hapus akun beserta scan, chat, dan foto milik pengguna (FR-004)."""
    from flask_login import logout_user

    user = current_user
    uploads = [image.file_path for scan in user.scans for image in scan.images]

    db.session.delete(user)
    db.session.commit()

    for path in uploads:
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:  # pragma: no cover
            logger.warning("Gagal menghapus file %s", path)

    logout_user()
    flash("Akun dan seluruh data kamu telah dihapus.", "info")
    return redirect(url_for("main.index"))
