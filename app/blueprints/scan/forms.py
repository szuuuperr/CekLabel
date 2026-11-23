# app/blueprints/scan/forms.py
# Form WTForms untuk fitur scan label makanan

import os

from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField, FileRequired
from wtforms import (
    HiddenField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import (
    DataRequired,
    Length,
    NumberRange,
    Optional,
    ValidationError,
)

# Ekstensi file gambar yang diizinkan
ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "heic", "heif"}

# Ukuran file maksimum dalam byte (10 MB)
MAX_FILE_SIZE = 10 * 1024 * 1024


class ScanUploadForm(FlaskForm):
    """Form untuk mengunggah gambar label makanan."""

    # Gambar file utama (dari input file)
    image = FileField(
        "Foto Label Kemasan",
        validators=[
            FileAllowed(
                list(ALLOWED_EXTENSIONS),
                message=f"Format file tidak didukung. Gunakan: {', '.join(ALLOWED_EXTENSIONS)}.",
            ),
        ],
    )

    # Gambar yang diambil dari kamera (base64 data URL)
    camera_data = HiddenField(
        "Data Kamera",
        validators=[Optional()],
    )

    # Nama produk opsional untuk membantu konteks OCR
    product_name_hint = StringField(
        "Nama Produk (Opsional)",
        validators=[
            Optional(),
            Length(max=200, message="Nama produk maksimal 200 karakter."),
        ],
        render_kw={
            "placeholder": "Contoh: Chitato Sapi Panggang 68g",
            "autocomplete": "off",
        },
    )

    submit = SubmitField("Scan Label")

    def validate(self, extra_validators=None):
        """Pastikan minimal salah satu sumber gambar tersedia."""
        rv = super().validate(extra_validators)
        if not rv:
            return False

        # Harus ada gambar dari file ATAU dari kamera
        has_file = self.image.data and hasattr(self.image.data, "filename") and self.image.data.filename
        has_camera = self.camera_data.data and len(self.camera_data.data) > 100

        if not has_file and not has_camera:
            self.image.errors.append(
                "Pilih foto dari galeri atau ambil foto menggunakan kamera."
            )
            return False

        return True


class OCRCorrectionForm(FlaskForm):
    """Form untuk mengoreksi hasil OCR sebelum ekstraksi ulang."""

    # Teks daftar bahan hasil OCR (dapat diedit)
    ingredients_text = TextAreaField(
        "Daftar Bahan",
        validators=[
            Optional(),
            Length(max=5000, message="Teks bahan terlalu panjang."),
        ],
        render_kw={
            "rows": "8",
            "placeholder": "Tepung terigu, gula, minyak kelapa sawit, ...",
            "class": "form-control font-monospace",
        },
    )

    # Teks informasi nilai gizi hasil OCR (dapat diedit)
    nutrition_text = TextAreaField(
        "Informasi Nilai Gizi",
        validators=[
            Optional(),
            Length(max=3000, message="Teks nilai gizi terlalu panjang."),
        ],
        render_kw={
            "rows": "8",
            "placeholder": "Energi Total: 150 kkal\nLemak Total: 7g\n...",
            "class": "form-control font-monospace",
        },
    )

    # ID scan yang sedang dikoreksi
    scan_id = HiddenField(
        "Scan ID",
        validators=[DataRequired(message="ID scan tidak valid.")],
    )

    submit = SubmitField("Proses Ulang dengan Koreksi Ini")


class ScanFilterForm(FlaskForm):
    """Form filter untuk riwayat scan."""

    # Filter berdasarkan kategori skor
    category = SelectField(
        "Kategori",
        choices=[
            ("", "Semua Kategori"),
            ("aman", "Aman (Hijau)"),
            ("hati-hati", "Hati-hati (Kuning)"),
            ("hindari", "Sebaiknya Dihindari (Merah)"),
        ],
        validators=[Optional()],
    )

    # Filter berdasarkan rentang tanggal
    date_range = SelectField(
        "Periode",
        choices=[
            ("", "Semua Waktu"),
            ("7d", "7 Hari Terakhir"),
            ("30d", "30 Hari Terakhir"),
            ("90d", "90 Hari Terakhir"),
        ],
        validators=[Optional()],
    )

    submit = SubmitField("Filter")


class FeedbackForm(FlaskForm):
    """Form feedback pengguna untuk hasil scan."""

    rating = SelectField(
        "Penilaian",
        choices=[
            ("5", "⭐⭐⭐⭐⭐ Sangat Membantu"),
            ("4", "⭐⭐⭐⭐ Membantu"),
            ("3", "⭐⭐⭐ Cukup"),
            ("2", "⭐⭐ Kurang Membantu"),
            ("1", "⭐ Tidak Membantu"),
        ],
        validators=[DataRequired(message="Pilih penilaian.")],
    )

    comment = TextAreaField(
        "Komentar (Opsional)",
        validators=[
            Optional(),
            Length(max=500, message="Komentar maksimal 500 karakter."),
        ],
        render_kw={
            "rows": "3",
            "placeholder": "Bagaimana pengalaman kamu menggunakan CekLabel?",
        },
    )

    scan_id = HiddenField(
        "Scan ID",
        validators=[DataRequired(message="ID scan tidak valid.")],
    )

    submit = SubmitField("Kirim Feedback")
