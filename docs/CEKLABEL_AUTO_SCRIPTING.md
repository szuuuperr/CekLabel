# CekLabel Auto - Fitur Scripting

Dokumen ini menjelaskan fitur **CekLabel Auto** sebagai mesin otomasi/scripting. Fokus implementasi: 3 hal inti yang diminta.

## 3 Fitur Inti

1. **Scraper harian terjadwal**
   - Ambil data produk baru dari **Open Food Facts API** (publik/legal).
   - Opsional ambil daftar produk dari satu toko online/file lokal, **hanya jika `robots.txt` mengizinkan** untuk URL remote.
   - Data dibersihkan/normalisasi lalu disimpan ke **SQLite**.
   - Data SQLite bisa dipakai sebagai bahan clustering mata kuliah lain.

2. **Rule engine plugin**
   - Aturan ditulis sebagai fungsi kecil dengan decorator `@rule("nama_rule")`.
   - Menambah aturan baru cukup menambah fungsi, tanpa ubah kode inti evaluator.

3. **Bot Telegram**
   - Kirim laporan harian otomatis (contoh: "5 produk baru hari ini, 2 mengandung gula tersembunyi").
   - Terima perintah `/cek ...` dan `/profil ...`.

## Struktur

```text
core/
  models.py
  parser.py
  rules.py          # @rule decorator + rule bawaan
  scraper.py        # OFF API + optional store source + robots.txt + SQLite
  report.py         # headline + ringkasan harian
bot/
  telegram_bot.py   # /cek /profil /laporan + job harian opsional
cli.py
scripts/run_daily_pipeline.py
```

## Struktur

```text
core/
  __init__.py
  models.py         # dataclass Product, RuleHit, ScanReport
  parser.py         # normalisasi & parsing komposisi, deteksi entitas
  rules.py          # rule engine + @rule decorator + aturan bawaan
  scraper.py        # Open Food Facts API + SQLite storage + retry
  report.py         # agregasi laporan harian

bot/
  __init__.py
  telegram_bot.py   # /start /cek /profil /laporan

cli.py              # argparse CLI
scripts/run_daily_pipeline.py
tests/test_core_auto.py
docs/CEKLABEL_AUTO_SCRIPTING.md
```

## 1. Parser Komposisi (`core/parser.py`)

Fungsi utama: `parse_ingredients(text)`.

Yang dilakukan:
- normalisasi teks (lowercase, spasi, persen, tanda kurung),
- split token bahan,
- deteksi entitas dari kamus: `hidden_sugars`, `artificial_sweeteners`, `preservatives`, `artificial_colors`, `thickeners`, `flavor_enhancers`, `allergens`.

Parser mencoba memuat kamus dari `app/ml/dictionaries/ingredient_dict.py` secara langsung via file path agar bisa reuse kamus proyek tanpa memaksa import `app/__init__.py`.

## 2. Rule Engine Plugin (`core/rules.py`)

Aturan didaftarkan dengan decorator:

```python
from core.rules import rule

@rule("gula_tersembunyi", label="Gula Tersembunyi", severity="warning")
def cek_gula(product, parsed, ctx):
    ...
    return {"matched": True, "message": "...", "evidence": [...], "score_impact": -15}
```

Menambah aturan baru cukup menambah fungsi; evaluator `evaluate()` otomatis menjalankan semua rule terdaftar.

Aturan bawaan inti yang diminta:
- `gula_tersembunyi`
- `alergen`
- `pengawet`

Aturan tambahan yang sudah ada:
- `pemanis_buatan`
- `pewarna_buatan`
- `natrium_tinggi`
- `msg_penguat_rasa`
- `profil_diabetes`

## 3. Scraper Harian Terjadwal (`core/scraper.py`)

Sumber utama: Open Food Facts API `https://world.openfoodfacts.org/api/v2/search`.

Sumber opsional: `--store-source` berupa file lokal (`.json/.csv`) atau URL remote. URL remote **hanya di-fetch jika `robots.txt` mengizinkan**.

Fitur:
- retry request dengan backoff,
- normalisasi/cleaning data produk,
- simpan ke SQLite (`products`, `scrape_runs`),
- `upsert` berdasarkan `(source, barcode)`.

DB default: `instance/ceklabel_auto.sqlite3`.

Jalankan harian (Windows Task Scheduler contoh):

```bash
schtasks /Create /SC DAILY /TN "CekLabelAutoDaily" /TR "C:\path\to\venv\Scripts\python.exe C:\project\cobalabel\scripts\run_daily_pipeline.py --send-telegram" /ST 08:00
```

Pipeline manual:

```bash
python scripts/run_daily_pipeline.py --query snack --page-size 20 --store-source data/store_products.csv --json
```

## 4. CLI (`cli.py`)

```bash
python cli.py rules
python cli.py check --text "gula, maltodekstrin, natrium benzoat" --json
python cli.py scrape --db instance/ceklabel_auto.sqlite3 --query snack --page-size 20
python cli.py report --db instance/ceklabel_auto.sqlite3 --json
python cli.py scan-db --db instance/ceklabel_auto.sqlite3 --only-flagged
```

Contoh cek profil:

```bash
python cli.py check --text "air, gula, sirup fruktosa" --profile diabetes --sugar 20 --salt 0.2 --json
```

## 5. Bot Telegram (`bot/telegram_bot.py`)

Env:
- `TELEGRAM_BOT_TOKEN` (wajib)
- `TELEGRAM_CHAT_ID` (opsional, untuk laporan otomatis terjadwal)
- `CEKLABEL_AUTO_DB` (opsional)
- `CEKLABEL_AUTO_REPORT_HOUR`, `CEKLABEL_AUTO_REPORT_MINUTE` (opsional)

Perintah:
- `/start` atau `/help`
- `/cek <daftar bahan>` (contoh: `/cek maltodekstrin`)
- `/profil <diabetes|alergi_susu|anak> <daftar bahan>` (contoh: `/profil diabetes gula, sirup fruktosa`)
- `/laporan`
- `/kirim_laporan`

Jalankan:

```bash
pip install python-telegram-bot[job-queue]
set TELEGRAM_BOT_TOKEN=...
set TELEGRAM_CHAT_ID=...
python -m bot.telegram_bot
```

Laporan otomatis harian bot aktif jika `TELEGRAM_CHAT_ID` diset dan job-queue tersedia. Alternatifnya, gunakan Task Scheduler + `scripts/run_daily_pipeline.py --send-telegram`.

## 6. Pipeline Harian (`scripts/run_daily_pipeline.py`)

Menjalankan scraper + membuat ringkasan laporan. Opsional kirim ke Telegram.

```bash
python scripts/run_daily_pipeline.py --query snack --page-size 20 --limit 50 --json
```

Dengan Telegram:

```bash
set TELEGRAM_BOT_TOKEN=...
set TELEGRAM_CHAT_ID=...
python scripts/run_daily_pipeline.py --send-telegram
```

## 7. Pengujian

Test ditambahkan: `tests/test_core_auto.py`.

Cakupan:
- parser mendeteksi gula/pengawet/alergen,
- rule engine bawaan menghasilkan hit,
- rule plugin custom terdaftar via decorator,
- SQLite scraper roundtrip,
- laporan harian.

Catatan: pada environment ini `pytest` tidak terpasang di venv, tapi modul inti bisa dicek langsung dengan CLI/skrip Python.

## Catatan Integrasi

- Implementasi ini **fokus scripting/otomasi** dan memakai SQLite `instance/ceklabel_auto.sqlite3` agar mudah dijalankan mandiri dan dipakai sebagai bahan clustering.
- Rule engine ini independen dari `app/services/scoring_service.py` web utama; bisa diintegrasikan nanti jika ingin satu sumber aturan.
- Bot Telegram opsional, butuh `python-telegram-bot`.