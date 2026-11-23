"""Form profil kesehatan pengguna."""

from flask_wtf import FlaskForm
from wtforms import FloatField, IntegerField, SelectMultipleField, StringField, SubmitField, TextAreaField
from wtforms.validators import NumberRange, Optional
from wtforms.widgets import CheckboxInput, ListWidget

ALLERGEN_CHOICES = [
    ("kacang tanah", "Kacang tanah"),
    ("kacang pohon", "Kacang pohon / almond / mete"),
    ("susu", "Susu / laktosa / kasein"),
    ("telur", "Telur"),
    ("gluten", "Gandum / gluten"),
    ("kedelai", "Kedelai"),
    ("ikan", "Ikan"),
    ("krustasea", "Krustasea / udang / kepiting"),
    ("wijen", "Wijen"),
    ("lainnya", "Lainnya"),
]

CONDITION_CHOICES = [
    ("diabetes", "Diabetes tipe 2"),
    ("prediabetes", "Prediabetes"),
    ("hipertensi", "Hipertensi"),
    ("anak", "Membeli untuk anak"),
]


class _CheckboxList(SelectMultipleField):
    """SelectMultipleField yang dirender sebagai deretan checkbox."""

    widget = ListWidget(prefix_label=False)
    option_widget = CheckboxInput()


class HealthProfileForm(FlaskForm):
    """Form tambah/ubah profil kesehatan."""

    allergens = _CheckboxList("Alergen", choices=ALLERGEN_CHOICES)
    conditions = _CheckboxList("Kondisi Kesehatan", choices=CONDITION_CHOICES)
    daily_sugar_limit_g = FloatField(
        "Batas gula harian (gram)",
        validators=[Optional(), NumberRange(min=0, max=500)],
    )
    daily_sodium_limit_mg = FloatField(
        "Batas garam/natrium harian (mg)",
        validators=[Optional(), NumberRange(min=0, max=20000)],
    )
    child_age_years = IntegerField(
        "Usia anak (tahun)",
        validators=[Optional(), NumberRange(min=0, max=18)],
    )
    notes = TextAreaField("Catatan Tambahan", validators=[Optional()])
    display_name = StringField("Nama Tampilan", validators=[Optional()])
    submit = SubmitField("Simpan Profil")
