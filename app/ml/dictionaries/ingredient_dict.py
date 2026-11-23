"""Kamus bahan makanan: sinonim gula tersembunyi, alergen, pengawet, dll.

Kamus ini dipakai untuk tiga hal:
1. Normalisasi sinonim pada tahap NER (FR-022).
2. Deteksi flag pada tahap skor (FR-030 s.d. FR-032).
3. Inisialisasi tabel ``Ingredient`` di database (lihat ``app.utils.seed``).

Daftar disusun dari literatur gizi umum dan contoh pada Lampiran C PRD.
Sebelum dipakai sebagai acuan medis, verifikasi terhadap BPOM/Kemenkes terbaru.
"""

from __future__ import annotations

import re
from typing import Iterable

# ---------------------------------------------------------------------------
# Kamus per kelompok: {nama baku: [sinonim/alias]}
# ---------------------------------------------------------------------------

HIDDEN_SUGARS: dict[str, list[str]] = {
    "gula": ["gula", "gula pasir", "gula putih", "sukrosa", "saccharum officinarum"],
    "gula tebu": ["gula tebu", "gula merah", "gula aren", "gula jawa", "molase", "tetes tebu"],
    "glukosa": ["glukosa", "dekstrosa", "dextrose", "gula anggur", "glucose"],
    "fruktosa": ["fruktosa", "fructose", "gula buah"],
    "sirup fruktosa": [
        "sirup fruktosa", "syrup fruktosa", "fructose syrup",
        "sirup jagung fruktosa tinggi", "high fructose corn syrup", "hfcs",
    ],
    "sirup glukosa": ["sirup glukosa", "glucose syrup", "sirup jagung", "corn syrup"],
    "maltosa": ["maltosa", "maltose", "gula malt"],
    "laktosa": ["laktosa", "lactose", "gula susu"],
    "maltodekstrin": ["maltodekstrin", "maltodextrin", "maltodextrine"],
    "gula invert": ["gula invert", "invert sugar", "invert syrup"],
    "madu": ["madu", "honey"],
    "sari buah pekat": [
        "sari buah pekat", "konsentrat buah", "fruit juice concentrate",
        "apple juice concentrate", "konsentrat apel",
    ],
    "karamel": ["gula karamel", "karamel", "caramel", "pewarna karamel"],
    "sirup maple": ["sirup maple", "maple syrup"],
    "sirup beras": ["sirup beras", "rice syrup", "brown rice syrup"],
    "tagatosa": ["tagatosa", "tagatose"],
    "trehalosa": ["trehalosa", "trehalose"],
}

ARTIFICIAL_SWEETENERS: dict[str, list[str]] = {
    "aspartam": ["aspartam", "aspartame", "nutrasweet"],
    "sukralosa": ["sukralosa", "sucralose", "splenda"],
    "asesulfam-k": ["asesulfam-k", "asessulfam k", "acesulfame k", "sunett"],
    "siklamat": ["siklamat", "cyclamate", "natrium siklamat", "sodium cyclamate"],
    "sakarin": ["sakarin", "saccharin", "natrium sakarin"],
    "neotam": ["neotam", "neotame"],
    "alitame": ["alitame"],
    "gula stevia": ["stevia", "steviol glikosida", "steviol glycoside"],
    "sorbitol": ["sorbitol"],
    "xilitol": ["xilitol", "xylitol"],
    "mannitol": ["mannitol"],
    "maltitol": ["maltitol"],
}

PRESERVATIVES: dict[str, list[str]] = {
    "natrium benzoat": ["natrium benzoat", "sodium benzoate", "benzoat"],
    "kalium benzoat": ["kalium benzoat", "potassium benzoate"],
    "asam benzoat": ["asam benzoat", "benzoic acid"],
    "kalium sorbat": ["kalium sorbat", "potassium sorbate"],
    "asam sorbat": ["asam sorbat", "sorbic acid"],
    "natrium sorbat": ["natrium sorbat", "sodium sorbate"],
    "natrium nitrit": ["natrium nitrit", "sodium nitrite"],
    "natrium nitrat": ["natrium nitrat", "sodium nitrate"],
    "asam sitrat": ["asam sitrat", "citric acid"],
    "natrium sitrat": ["natrium sitrat", "sodium citrate"],
    "asam laktat": ["asam laktat", "lactic acid"],
    "natrium propionat": ["natrium propionat", "sodium propionate"],
    "kalsium propionat": ["kalsium propionat", "calcium propionate"],
    "sulfur dioksida": ["sulfur dioksida", "sulfur dioxide", "sulfit"],
    "natrium metabisulfit": ["natrium metabisulfit", "sodium metabisulfite"],
    "edta": ["edta", "asam etilendiamintetraasetat"],
    "natrium diasetat": ["natrium diasetat", "sodium diacetate"],
}

ARTIFICIAL_COLORS: dict[str, list[str]] = {
    "tartrazin": ["tartrazin", "tartrazine", "kuning FCF", "yellow 4", "CI 19140"],
    "karmoisin": ["karmoisin", "carmoisine", "merah M", "red 3", "CI 14720"],
    "kuning FCF": ["kuning FCF", "sunset yellow", "orange yellow S", "CI 15985"],
    "merah allura": ["merah allura", "allura red", "red 40", "CI 16035"],
    "indigotin": ["indigotin", "indigo carmine", "biru V", "CI 73015"],
    "brilliant blue": ["brilliant blue", "biru FCF", "blue 1", "CI 42090"],
    "pewarna karamel": ["pewarna karamel", "caramel color", "karamel E150"],
    "ekstrak paprika": ["ekstrak paprika", "paprika oleoresin"],
    "kurkumin": ["kurkumin", "turmeric", "kunyit"],
    "antosianin": ["antosianin", "anthocyanin"],
    "klorofil": ["klorofil", "chlorophyll"],
    "titanium dioksida": ["titanium dioksida", "titanium dioxide", "E171"],
}

THICKENERS: dict[str, list[str]] = {
    "gelatin": ["gelatin", "gelatine"],
    "agar-agar": ["agar-agar", "agar", "agar agar"],
    "karagenan": ["karagenan", "carrageenan", "E407"],
    "pektin": ["pektin", "pectin"],
    "gom arab": ["gom arab", "gum arabic", "akasia"],
    "xanthan gum": ["xanthan gum", "gom xanthan", "E415"],
    "guar gum": ["guar gum", "gom guar", "E412"],
    "natrium karboksimetil selulosa": ["CMC", "natrium CMC", "karboksimetil selulosa", "E466"],
    "modifikasi pati": ["pati modifikasi", "modified starch", "starch modified"],
    "pati jagung": ["pati jagung", "corn starch", "tepung jagung"],
    "lesitin": ["lesitin", "lecithin", "soy lecithin"],
    "mono digliserida": ["mono dan digliserida", "monoglyceride", "emulsifier"],
}

FLAVOR_ENHANCERS: dict[str, list[str]] = {
    "natrium glutamat": ["natrium glutamat", "msg", "monosodium glutamate", "vetsin"],
    "natrium inosinat": ["natrium inosinat", "sodium inosinate", "IMP"],
    "natrium guanilat": ["natrium guanilat", "sodium guanylate", "GMP"],
    "asam glutamat": ["asam glutamat", "glutamic acid"],
    "hidrolisat protein": ["hidrolisat protein", "protein hydrolysate"],
    "ekstrak ragi": ["ekstrak ragi", "yeast extract"],
    "garam": ["garam", "salt", "natrium klorida", "sodium chloride"],
}

# Alergen: {jenis: sinonim}
ALLERGEN_MAP: dict[str, list[str]] = {
    "kacang tanah": [
        "kacang tanah", "peanut", "groundnut", "kacang goreng", "minyak kacang tanah",
    ],
    "kacang pohon": [
        "kacang almond", "almond", "kacang mete", "cashew", "kenari", "walnut",
        "hazelnut", "kacang Brazil", "pistachio", "tree nut",
    ],
    "susu": [
        "susu", "milk", "laktosa", "lactose", "kasein", "casein", "whey",
        "dadih", "keju", "yogurt", "susu bubuk", "skim milk", "creamer",
    ],
    "telur": [
        "telur", "egg", "albumin", "ovalbumin", "kuning telur", "putih telur",
        "mayones",
    ],
    "gluten": [
        "gandum", "wheat", "gluten", "terigu", "tepung terigu", "barley", "jelai",
        "rye", "gandum hitam", "oat", "gandum utuh",
    ],
    "kedelai": [
        "kedelai", "soy", "soya", "kacang kedelai", "tauco", "tahu", "tempe",
        "protein kedelai", "soy protein isolate",
    ],
    "ikan": [
        "ikan", "fish", "ikan tuna", "ikan salmon", "minyak ikan", "gelatin ikan",
        "surimi",
    ],
    "krustasea": [
        "udang", "shrimp", "kepiting", "crab", "lobster", "krustasea", "crustacean",
        "cumai", "cumi", "sotong", "moluska",
    ],
    "wijen": ["wijen", "sesame", "minyak wijen", "tahini"],
    "seledri": ["seledri", "celery"],
    "mustard": ["mustard", "sawi putih", "biji sawi"],
}

BAHAN_UTAMA: dict[str, list[str]] = {
    "air": ["air", "aqua", "water", "air mineral"],
    "gula": ["gula", "sugar"],
    "minyak sawit": ["minyak sawit", "minyak kelapa sawit", "palm oil", "CPO"],
    "tepung terigu": ["tepung terigu", "terigu", "wheat flour"],
    "susu": ["susu", "milk"],
    "kopi": ["kopi", "coffee", "ekstrak kopi"],
    "teh": ["teh", "tea", "ekstrak teh"],
    "cokelat": ["cokelat", "coklat", "chocolate", "cocoa", "bubuk kakao"],
    "kentang": ["kentang", "potato"],
    "jagung": ["jagung", "corn"],
    "beras": ["beras", "rice", "tepung beras"],
    "karbonat": ["air berkarbonasi", "karbonasi", "carbonated water"],
}

# Gabungan seluruh kelompok sesuai skema JSON Lampiran A PRD
ALL_CATEGORIES: dict[str, dict[str, list[str]]] = {
    "bahan_utama": BAHAN_UTAMA,
    "gula": HIDDEN_SUGARS,
    "pemanis": ARTIFICIAL_SWEETENERS,
    "pengawet": PRESERVATIVES,
    "pewarna": ARTIFICIAL_COLORS,
    "pengental": THICKENERS,
    "perisa": FLAVOR_ENHANCERS,
    "alergen": ALLERGEN_MAP,
}

# alias untuk kompatibilitas dengan modul lama
ALLERGEN_KEYWORDS = ALLERGEN_MAP

GROUP_LABELS = {
    "bahan_utama": "Bahan Utama",
    "gula": "Gula",
    "pemanis": "Pemanis Buatan",
    "pengawet": "Pengawet",
    "pewarna": "Pewarna",
    "pengental": "Pengental/Stabilizer",
    "perisa": "Perisa",
    "alergen": "Alergen",
    "lain": "Lainnya",
}

_FLAG_GROUPS = ("gula", "pemanis", "pengawet", "pewarna", "alergen")

# Indeks pencarian: "nama baku" -> (canonical, group, allergen_type)
_LOOKUP: dict[str, tuple[str, str, str | None]] = {}


def _build_lookup() -> None:
    for group, entries in ALL_CATEGORIES.items():
        for canonical, aliases in entries.items():
            terms = [canonical, *aliases]
            allergen_type = canonical if group == "alergen" else None
            for term in terms:
                _LOOKUP[normalize_term(term)] = (canonical, group, allergen_type)


def normalize_term(term: str) -> str:
    """Normalisasi istilah bahan untuk pencocokan yang tahan OCR."""
    text = str(term or "").lower().strip()
    text = text.replace("–", "-").replace("—", "-")
    text = re.sub(r"[^\w\s-]", " ", text)
    text = re.sub(r"\s+", " ", text)
    # Koreksi kesalahan OCR yang umum
    text = text.replace("0", "o").replace("1", "l")
    return text.strip()


def lookup_ingredient(term: str) -> tuple[str, str, str | None]:
    """Cari nama baku, kelompok, dan jenis alergen dari sebuah istilah.

    Returns ``(canonical, group, allergen_type)``. Bila tidak ditemukan,
    ``canonical`` = teks asli, ``group`` = ``"lain"``, ``allergen_type`` = None.
    """
    if not _LOOKUP:
        _build_lookup()
    key = normalize_term(term)
    if key in _LOOKUP:
        return _LOOKUP[key]
    # Pencocokan substring (misal "gula pasir (sukrosa)")
    for indexed, value in _LOOKUP.items():
        if len(indexed) >= 4 and indexed in key:
            return value
    return (str(term or "").strip(), "lain", None)


def get_all_terms_flat() -> list[str]:
    """Daftar semua sinonim yang dikenal (untuk weak labeling NER)."""
    terms: set[str] = set()
    for entries in ALL_CATEGORIES.values():
        for canonical, aliases in entries.items():
            terms.add(canonical)
            terms.update(aliases)
    return sorted(terms)


def find_terms(text: str, group: str | None = None) -> list[str]:
    """Temukan semua istilah kamus yang muncul di ``text``."""
    if not _LOOKUP:
        _build_lookup()
    normalized = normalize_term(text)
    found: dict[str, str] = {}
    for term, (canonical, term_group, _) in _LOOKUP.items():
        if group and term_group != group:
            continue
        if len(term) >= 3 and term in normalized:
            found.setdefault(canonical, term)
    return [found[key] for key in found]


def allergen_types_from_text(text: str) -> list[str]:
    """Kembalikan jenis alergen yang terdeteksi pada teks."""
    result = set()
    normalized = normalize_term(text)
    for allergen, aliases in ALLERGEN_MAP.items():
        for term in [allergen, *aliases]:
            if normalize_term(term) in normalized:
                result.add(allergen)
                break
    return sorted(result)


def seed_rows() -> Iterable[tuple[str, str, list[str], str | None]]:
    """Baris-baris untuk mengisi tabel ``Ingredient`` (canonical, group, aliases, allergen)."""
    for group, entries in ALL_CATEGORIES.items():
        for canonical, aliases in entries.items():
            yield (
                canonical,
                group,
                [canonical, *aliases],
                canonical if group == "alergen" else None,
            )
