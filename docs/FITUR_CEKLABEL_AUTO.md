# Penjelasan Fitur CekLabel Auto

Dokumen ini menjelaskan **3 fitur utama CekLabel Auto**:
1. **Scraper harian terjadwal**
2. **Rule engine plugin**
3. **Bot Telegram**

Penjelasan dibuat sederhana, tapi tetap rinci agar mudah dipahami saat presentasi atau demo.

---

## Gambaran Besar

CekLabel Auto adalah mesin otomasi di belakang CekLabel. Tugasnya mengambil data produk, mengecek komposisi/risiko dengan aturan, lalu mengirim laporan.

**Alur besar:**

```text
Sumber data produk
(Open Food Facts API / file toko opsional)
        │
        ▼
[1] Scraper harian terjadwal
    - ambil data
    - bersihkan/normalisasi
    - simpan ke SQLite
        │
        ▼
[2] Rule engine plugin
    - baca komposisi produk
    - jalankan aturan @rule(...)
    - hasil: match / tidak match + alasan
        │
        ▼
[3] Bot Telegram / CLI / Pipeline
    - jawab /cek dan /profil
    - kirim laporan harian otomatis
```

**File penting:**
- `core/scraper.py` — scraper + SQLite
- `core/rules.py` — rule engine plugin
- `core/parser.py` — baca/bersihkan teks komposisi
- `core/report.py` — buat ringkasan laporan harian
- `bot/telegram_bot.py` — bot Telegram
- `cli.py` — jalankan lewat command line
- `scripts/run_daily_pipeline.py` — pipeline harian/manual/scheduler

---

## 1. Scraper Harian Terjadwal

### Apa fungsinya?
Scraper bertugas **mengambil data produk secara otomatis**, membersihkannya, lalu menyimpannya ke database SQLite. Data ini bisa dipakai untuk:
- laporan harian,
- pengecekan aturan,
- bahan clustering/data analisis mata kuliah lain.

### Sumber data
1. **Open Food Facts API (utama)**
   - URL: `https://world.openfoodfacts.org/api/v2/search`
   - Dipakai lewat API, jadi lebih aman/legal dibanding scraping HTML sembarangan.
   - Data yang diambil: barcode, nama produk, merek, komposisi, nutrisi, kategori, URL.

2. **Sumber toko opsional (tambahan)**
   - Bisa file lokal `.json` / `.csv`, atau URL remote.
   - **Kalau URL remote**, scraper akan cek `robots.txt` dulu.
   - Jika `robots.txt` tidak mengizinkan, data **tidak akan diambil**.

### Alur kerja scraper

```text
Mulai
  │
  ├─ Ambil produk dari Open Food Facts API
  │    └─ retry/backoff jika request gagal sementara
  │
  ├─ (Opsional) Ambil data toko
  │    ├─ jika file lokal: baca langsung
  │    └─ jika URL: cek robots.txt → boleh? ambil : tolak
  │
  ├─ Cleaning/normalisasi data
  │    - rapikan spasi/teks
  │    - pastikan nama/barcode ada
  │    - nutrisi diubah ke format angka jika ada
  │
  ├─ Simpan ke SQLite (upsert)
  │    - kalau produk sudah ada: update
  │    - kalau produk baru: insert
  │
  └─ Catat hasil scrape ke tabel scrape_runs
```

### Kenapa pakai SQLite?
SQLite sederhana, file-based, tidak perlu server database terpisah. Cocok untuk otomatisasi harian dan mudah dipakai ulang untuk analisis/clustering.

**DB default:** `instance/ceklabel_auto.sqlite3`

**Tabel:**
- `products` — data produk hasil scrape.
- `scrape_runs` — log proses scrape (waktu, sumber, jumlah fetched/inserted/updated, status, error).

### Contoh cara menjalankan
```bash
# Scrape 20 produk snack dari Open Food Facts
python cli.py scrape --query snack --page-size 20

# Scrape + sumber toko opsional (file lokal)
python cli.py scrape --query snack --store-source data\store_products.csv

# Pipeline harian (scrape + buat laporan)
python scripts\run_daily_pipeline.py --query snack --page-size 20 --json
```

### Penjadwalan harian
Pipeline bisa dijalankan otomatis lewat Task Scheduler (Windows) atau cron (Linux/Mac).

Contoh Windows Task Scheduler (jam 08:00):
```bash
schtasks /Create /SC DAILY /TN "CekLabelAutoDaily" /TR "C:\project\cobalabel\.venv\Scripts\python.exe C:\project\cobalabel\scripts\run_daily_pipeline.py --send-telegram" /ST 08:00
```

### Output yang dihasilkan
Contoh hasil scrape:
```json
{
  "status": "ok",
  "source": "openfoodfacts",
  "query": "snack",
  "fetched": 20,
  "inserted": 5,
  "updated": 15,
  "total": 20
}
```

Artinya: 20 produk diambil, 5 baru masuk, 15 sudah ada dan diperbarui.

---

## 2. Rule Engine Plugin

### Apa fungsinya?
Rule engine adalah "mesin aturan" untuk mengecek bahan/risiko pada produk. Aturan dibuat sebagai **plugin fungsi kecil**. Jadi saat ada aturan baru, kita **tidak perlu ubah kode inti evaluator**.

### Ide utamanya: decorator `@rule(...)`
Decorator `@rule(...)` dipakai untuk mendaftarkan aturan ke sistem.

Contoh:
```python
from core.rules import rule

@rule("gula_tersembunyi", label="Gula Tersembunyi", severity="warning")
def cek_gula(product, parsed, ctx):
    sugars = parsed.entities.get("hidden_sugars", [])
    matched = len(sugars) > 0
    return {
        "matched": matched,
        "message": f"Terdeteksi {len(sugars)} sumber gula" if matched else "Aman",
        "evidence": sugars,
        "score_impact": -10 if matched else 0
    }
```

### Kenapa ini disebut plugin?
Karena setiap rule adalah fungsi terpisah yang "dipasang" lewat decorator. Evaluator akan otomatis menemukan rule yang sudah terdaftar.

**Tambah rule baru = tambah 1 fungsi.** Tidak perlu mengedit loop utama evaluator.

### Alur kerja rule engine

```text
Input: Product (nama, komposisi, nutrisi)
  │
  ▼
Parser komposisi (core/parser.py)
  - normalisasi teks: lowercase, hapus simbol/%, rapikan spasi
  - pecah bahan: "gula, garam, susu" -> ["gula", "garam", "susu"]
  - deteksi entitas: gula tersembunyi, alergen, pengawet, dll.
  │
  ▼
Evaluator (core/rules.py)
  - ambil semua rule yang terdaftar di registry
  - jalankan satu per satu: rule(product, parsed, ctx)
  - kumpulkan hasil RuleHit
  │
  ▼
Output: ScanReport
  - skor (mulai 100, dikurangi score_impact rule yang match)
  - daftar hit/match
  - alasan/evidence
```

### Apa yang dicek parser?
`core/parser.py` membaca teks komposisi dan mencari entitas seperti:
- `hidden_sugars` — gula/sinonim gula (mis. gula, sirup fruktosa, maltodekstrin)
- `artificial_sweeteners` — pemanis buatan
- `preservatives` — pengawet
- `artificial_colors` — pewarna
- `thickeners` — pengental
- `flavor_enhancers` — penguat rasa/MSG
- `allergens` — alergen

Parser memakai kamus yang sudah ada di proyek (`app/ml/dictionaries/ingredient_dict.py`) supaya konsisten.

### Aturan bawaan
Aturan inti yang diminta:
- `gula_tersembunyi`
- `alergen`
- `pengawet`

Aturan tambahan yang juga tersedia:
- `pemanis_buatan`
- `pewarna_buatan`
- `natrium_tinggi`
- `msg_penguat_rasa`
- `profil_diabetes`

### Contoh hasil evaluasi
Input:
```bash
python cli.py check --text "maltodekstrin" --json
```

Hasil ringkas:
- Rule `gula_tersembunyi` **MATCH**
- Pesan: "Terdeteksi 1 sumber gula: maltodekstrin"
- Skor turun dari 100 menjadi 95

Ini menunjukkan rule engine bisa mengenali bahan gula tersembunyi walau namanya bukan "gula".

### Kenapa pendekatan ini bagus?
- **Mudah dikembangkan**: tambah aturan baru tanpa bongkar evaluator.
- **Rapi**: tiap aturan punya tanggung jawab sendiri.
- **Mudah diuji**: rule bisa dites satu per satu.
- **Bisa dipakai ulang**: CLI, bot, pipeline, dan web bisa memanggil rule engine yang sama.

---

## 3. Bot Telegram

### Apa fungsinya?
Bot Telegram menjadi antarmuka chat untuk pengguna. Bot bisa:
- mengecek bahan secara cepat,
- mengecek berdasarkan profil (mis. diabetes),
- menampilkan laporan harian,
- mengirim laporan harian otomatis.

### Perintah bot
- `/start` atau `/help` — menampilkan bantuan.
- `/cek <daftar bahan>` — cek komposisi bahan.
  - Contoh: `/cek maltodekstrin`
- `/profil <kondisi> <daftar bahan>` — cek dengan konteks profil.
  - Contoh: `/profil diabetes gula, sirup fruktosa`
- `/laporan` — menampilkan laporan harian dari database lokal.
- `/kirim_laporan` — memicu pengiriman laporan sekarang.

### Alur kerja bot

#### A. Perintah `/cek`
```text
User kirim: /cek maltodekstrin
    │
    ▼
Bot ambil teks setelah command
    │
    ▼
Buat Product sementara (source=telegram, ingredients_text=...)
    │
    ▼
Panggil rule engine evaluate()
    │
    ▼
Format hasil: skor + temuan rule yang match
    │
    ▼
Bot kirim balasan ke user
```

#### B. Perintah `/profil`
```text
User kirim: /profil diabetes gula, sirup fruktosa
    │
    ▼
Bot pisahkan profil = "diabetes", bahan = "gula, sirup fruktosa"
    │
    ▼
Buat context profil (mis. conditions=["diabetes"])
    │
    ▼
Rule engine evaluasi dengan context
    │
    ▼
Bot kirim hasil + peringatan yang relevan
```

#### C. Laporan harian otomatis
```text
Scheduler (job_queue bot / Task Scheduler script)
    │
    ▼
Ambil data produk dari SQLite
    │
    ▼
Evaluasi rule + hitung ringkasan
    │
    ▼
Buat headline laporan, misalnya:
"5 produk baru hari ini, 2 mengandung gula tersembunyi"
    │
    ▼
Kirim ke TELEGRAM_CHAT_ID
```

### Cara menjalankan bot
1. Install dependensi bot:
```bash
pip install python-telegram-bot[job-queue]
```

2. Set environment variable:
```powershell
$env:TELEGRAM_BOT_TOKEN="token_dari_botfather"
$env:TELEGRAM_CHAT_ID="chat_id_tujuan"   # opsional untuk auto report
$env:CEKLABEL_AUTO_DB="instance/ceklabel_auto.sqlite3"
```

3. Jalankan bot:
```bash
python -m bot.telegram_bot
```

### Laporan harian
Laporan dibuat oleh `core/report.py` dari data SQLite. Isi laporan:
- tanggal,
- headline ringkas,
- total produk diperiksa,
- jumlah produk terflag,
- jumlah temuan per rule,
- daftar produk terflag teratas.

Contoh headline:
```text
5 produk baru hari ini, 2 mengandung gula tersembunyi
```

### Dua cara kirim laporan otomatis
1. **Job queue bot Telegram**  
   Bot berjalan terus dan mengirim sesuai jam yang diset (`CEKLABEL_AUTO_REPORT_HOUR/MINUTE`).
2. **Task Scheduler + script pipeline**  
   Jalankan `scripts/run_daily_pipeline.py --send-telegram` pada jam tertentu. Cocok jika bot tidak ingin selalu aktif.

---

## Cara Menjalankan Cepat (Demo)

```bash
# 1. Lihat rule yang tersedia
python cli.py rules

# 2. Cek bahan
python cli.py check --text "maltodekstrin" --json

# 3. Scrape produk dari Open Food Facts
python cli.py scrape --query snack --page-size 20

# 4. Buat laporan
python cli.py report --json

# 5. Jalankan pipeline harian
python scripts\run_daily_pipeline.py --query snack --page-size 20 --json
```

Untuk bot Telegram:
```bash
python -m bot.telegram_bot
```

---

## Ringkasan Singkat untuk Presentasi

- **Scraper**: mengambil data produk harian dari Open Food Facts (dan sumber toko opsional yang diizinkan `robots.txt`), membersihkan, lalu menyimpan ke SQLite.
- **Rule Engine Plugin**: aturan penilaian dibuat dengan `@rule(...)`; tambah aturan baru cukup tambah fungsi, tanpa ubah evaluator inti.
- **Bot Telegram**: menerima `/cek` dan `/profil`, serta mengirim laporan harian otomatis dengan ringkasan temuan.

Ketiganya saling terhubung: **scraper mengumpulkan data → rule engine menganalisis → bot/CLI/pipeline melaporkan hasil**.