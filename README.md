# CekLabel

Aplikasi Flask untuk membantu konsumen Indonesia membaca label pangan kemasan: unggah foto label → OCR → ekstraksi → skor personal → alternatif produk, dengan chatbot RAG yang selalu menyertakan kutipan.

> **Status:** fondasi fungsional lengkap untuk alur utama sesuai `PRD_CekLabel.md`; sebagian besar *Must*/*Should* sudah terimplementasi. Kualitas model, dokumen resmi, dan metrik nyata masih memerlukan aset/evaluasi eksternal sebelum produksi. Bukan alat diagnosis; lihat halaman `/disclaimer` di aplikasi.

## Fitur yang tersedia

| Area | Fitur |
|---|---|
| Akun & profil | Registrasi, login, sesi tamu, reset password (token login tercatat di log saat development), profil alergen/kondisi/batas harian, hapus akun beserta data |
| Scan | Unggah 1–3 foto (file/kamera), validasi konten gambar, koreksi OCR, halaman hasil, riwayat + filter, hapus scan |
| Analisis | OCR EasyOCR/RapidOCR + preprocessing OpenCV (kualitas foto, perbaikan silau, YOLO opsional), NER kamus/fuzzy (opsional IndoBERT lokal), ekstraksi LLM/parser aturan dengan penolakan nilai yang tidak cocok dengan OCR |
| Penilaian | Mesin skor transparan berbasis aturan: alergen override, gula, gula tersembunyi, pemanis buatan, pengawet, natrium + hipertensi, lemak jenuh, serat, protein |
| Rekomendasi | Alternatif produk dari katalog/demo dengan skor lebih baik dan alasan |
| Chatbot | RAG hybrid (BM25 + TF-IDF/embedding cosine + RRF, reranker opsional), kutipan lengkap dengan versi/tahun, konteks profil + produk, penolakan bila tidak ada sumber, riwayat percakapan |
| Dashboard | Statistik, peta cluster 2D (UMAP fallback PCA), distribusi gula, radar, tren scan, halaman evaluasi |
| API | 20+ endpoint REST di `/api/v1` dengan sesi atau bearer token |
| Infrastruktur | App factory, blueprints, SQLAlchemy, Flask-Migrate, Celery/Redis (fallback eager), CORS, rate limiting aktif default, retensi foto otomatis, Docker Compose + Nginx dengan opsi TLS |

Belum dibundling/terverifikasi: bobot NER fine-tuned, model YOLO, dokumen resmi Kemenkes/BPOM versi terbaru, dataset anotasi + laporan evaluasi nyata, sertifikat TLS produksi, dan sertifikat/model pendukung lainnya. Stretch goal (barcode, ekspor PDF/CSV, PWA/offline, bilingual) masih di luar cakupan v1.0.

## Struktur utama

```
app/
  __init__.py          # app factory + error handler + CLI
  config.py            # konfigurasi & aturan skor
  extensions.py        # db, migrate, login, csrf, celery, limiter
  models/              # User, HealthProfile, Product, Scan, Chat, Corpus, EvalRun
  blueprints/          # main, auth, profile, scan, compare, chat, dashboard, api
  services/            # ocr, ner, extraction, scoring, cluster, recommend, rag
  ml/dictionaries/     # kamus bahan & alergen
  ml/prompts/          # prompt ekstraksi & RAG
  tasks/               # pipeline Celery + cleanup retensi foto
  templates/ static/   # UI Bootstrap 5 mobile-first
data/corpus/           # korpus contoh untuk demo RAG
data/eval/             # dataset & laporan evaluasi (lihat README di folder ini)
docs/                  # dokumentasi API & evaluasi
tests/                 # pengujian unit & integrasi
wsgi.py                # entrypoint Gunicorn & Celery
```

## Menjalankan secara lokal

```bash
python -m venv .venv          # atau: python -m venv venv
.venv\Scripts\activate        # Windows (venv\Scripts\activate jika pakai venv)
pip install -r requirements.txt
copy .env.example .env        # lalu ubah SECRET_KEY jika perlu

flask --app wsgi init-db
flask --app wsgi seed-demo    # opsional: produk & korpus contoh
flask --app wsgi run
```

`seed-demo` juga membuat akun `demo@ceklabel.test` / `demo12345`. Buka `http://127.0.0.1:5000`. Kunjungi `/health` atau `/api/v1/health` untuk health check.

> **Database:** `DATABASE_URL=sqlite:///instance/ceklabel.sqlite3` adalah nilai lokal yang benar. Path relatif dihitung dari root proyek, sehingga file dibuat di `instance/ceklabel.sqlite3`. Untuk PostgreSQL, pasang `psycopg2-binary` lalu ganti URL-nya.
>
> **Python 3.14:** `requirements.txt` masih memin versi lama untuk Docker/Python 3.12. Jika instal gagal, pasang paket inti versi terbaru: `flask flask-cors Flask-SQLAlchemy Flask-Migrate Flask-Login Flask-WTF Flask-Bcrypt bcrypt Flask-Limiter celery redis Pillow python-dotenv requests`. Dependensi OCR/ML bersifat opsional karena aplikasi punya fallback aturan.

Tanpa Redis, pipeline dapat dijalankan eager dengan `CELERY_TASK_ALWAYS_EAGER=true`. Dengan Redis + Celery:

```bash
redis-server
celery -A wsgi.celery worker --loglevel=info --queues=scan_pipeline,default
```

> **Catatan OCR:** EasyOCR dipakai bila terpasang (model diunduh saat pemakaian pertama). Jika tidak ada, aplikasi otomatis memakai `rapidocr-onnxruntime` yang lebih ringan. Pasang salah satu: `pip install easyocr` atau `pip install rapidocr-onnxruntime`. Tanpa keduanya, gunakan menu **Koreksi Teks** untuk menempel teks label secara manual. LLM bersifat opsional; tanpa `LLM_API_KEY`, ekstraksi memakai parser aturan dan RAG memakai jawaban ekstraktif dari korpus.

> **Catatan model LLM:** penyedia bisa menghentikan nama model kapan saja. Jika `LLM_MODEL` mengembalikan 404/503, aplikasi otomatis mencoba `LLM_FALLBACK_MODELS` (default `gemini-3.1-flash-lite,gemini-3.5-flash,gemini-flash-latest`). Log hanya menampilkan nama model dan status HTTP, bukan API key. Set `LLM_MODEL` ke model yang masih tersedia agar tidak ada percobaan yang gagal lebih dulu.

## Docker

```bash
docker compose up -d --build
docker compose exec web flask seed-demo    # opsional, akun demo + data contoh
docker compose logs -f web worker
```

Nginx tersedia di port 80, Flower (profil `monitoring`) di 5555. Credential default di `docker-compose.yml` hanya untuk development.

Seluruh variabel di `.env` dilewatkan ke `web`, `worker`, `beat`, dan `flower` melalui `env_file`. `.dockerignore` mencegah `.env` ikut tersalin ke dalam image Docker. Nilai yang ditetapkan eksplisit di `environment` compose (database, Redis, `FLASK_ENV`, `SECRET_KEY`) tetap menimpa nilai `.env`. Folder `./models` di-mount read-only ke `/app/models` pada `web` dan `worker`, jadi bobot YOLO/IndoBERT lokal bisa dipakai tanpa masuk image. Cukup jalankan `docker compose up -d` setelah mengubah `.env`; rebuild hanya perlu bila kode/Dockerfile berubah.

### HTTPS opsional (TLS)

Compose utama sengaja tetap HTTP agar berjalan tanpa sertifikat. Untuk mengaktifkan HTTPS, siapkan sertifikat lalu pakai override `docker-compose.tls.yml`:

```bash
mkdir -p docker/nginx/certs

# Demo/self-signed (jangan dipakai untuk produksi):
openssl req -x509 -nodes -newkey rsa:2048 -days 365 \
  -keyout docker/nginx/certs/privkey.pem \
  -out docker/nginx/certs/fullchain.pem \
  -subj "/CN=localhost" \
  -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"

docker compose -f docker-compose.yml -f docker-compose.tls.yml up -d --force-recreate nginx
```

Blok server di `docker/nginx/conf.d/tls.conf` sengaja disimpan sebagai
komentar agar compose biasa (yang me-mount seluruh folder `conf.d`) tetap bisa
start tanpa sertifikat. Override mengekstrak blok tersebut ke direktori sementara
di container: listener 443, proxy ke `web`, dan header HSTS hanya aktif saat
override dipakai. HTTP di port 80 tetap berfungsi. Untuk produksi,
ganti kedua file dengan sertifikat CA/full chain dan private key yang valid,
batasi izin private key (`chmod 600`), dan **jangan commit** isi folder
`docker/nginx/certs`.

## Ringkasan REST API

Basis URL: `/api/v1`. Format JSON. Autentikasi: cookie sesi atau `Authorization: Bearer <token>` dari `POST /auth/login`.

| Metode | Endpoint |
|---|---|
| POST | `/auth/register`, `/auth/login`, `/auth/logout`, `/chat/sessions`, `/chat/sessions/{id}/messages`, `/scoring/score` |
| GET | `/health`, `/profile`, `/scans`, `/scans/{id}`, `/scans/{id}/status`, `/scans/{id}/alternatives`, `/compare?a=&b=`, `/chat/sessions`, `/chat/sessions/{id}/messages`, `/dashboard/umap`, `/dashboard/sugar-distribution`, `/dashboard/radar`, `/dashboard/scan-trend`, `/evaluation` |
| PUT | `/profile`, `/scans/{id}/correction` |
| POST | `/scans` (multipart `composition_image`, `nutrition_image`, `category`, `product_name_hint`) |
| DELETE | `/scans/{id}` |

Contoh error:

```json
{ "error": { "code": "INVALID_IMAGE", "message": "Format gambar tidak didukung", "details": {} } }
```

Daftar lengkap endpoint, parameter, dan kode error ada di [`docs/API.md`](docs/API.md).

## Aturan skor (ringkas)

Mulai dari 100. Alergen yang cocok dengan profil **meng-override** menjadi 0/`Sebaiknya dihindari`. Penalti: gula per sajian −5…−35; ≥3 sumber gula tersembunyi −15; pemanis buatan −8 (−20 untuk anak); pengawet −10; natrium −5…−25 (hipertensi minimal −15); lemak jenuh −10. Bonus: serat +5, protein +3. Kategori: 70–100 `Aman`, 40–69 `Hati-hati`, 0–39 `Sebaiknya dihindari`. Ambang batas ada di `app/config.py`.

## Pengujian

```bash
pytest -q
```

## Retensi foto & evaluasi

Foto asli dibersihkan otomatis oleh Celery Beat setelah
`UPLOAD_RETENTION_DAYS` hari (default 30); hasil terstruktur tetap disimpan dan
`ScanImage.file_path` diisi marker kosong. Jalankan manual bila perlu:

```bash
flask --app wsgi cleanup-uploads --dry-run
flask --app wsgi cleanup-uploads --days 30
```

Evaluasi komponen dihitung dari dataset JSONL yang sudah dianotasi (tanpa
mengarang hasil):

```bash
python scripts/evaluate.py ocr --dataset data/eval/ocr.jsonl --output data/eval/ocr-report.json --dataset-version v1.0
flask --app wsgi import-eval-report data/eval/ocr-report.json
```

Skema dataset, definisi CER/WER, F1 per entitas, akurasi RAG, metrik clustering,
dan format laporan ada di [`docs/EVALUATION.md`](docs/EVALUATION.md) serta
[`data/eval/README.md`](data/eval/README.md). scikit-learn hanya diperlukan
bila ingin metrik clustering; paket lain tidak ditambahkan.

## CekLabel Auto (Scripting/Automation)

Fitur otomasi tambahan untuk kebutuhan mata kuliah Scripting ada di modul `core/`, `bot/`, `cli.py`, dan `scripts/run_daily_pipeline.py`.

Kemampuan utama:
- Parser komposisi bahan (`core/parser.py`)
- Rule engine plugin dengan decorator `@rule(...)` (`core/rules.py`)
- Scraper Open Food Facts ke SQLite (`core/scraper.py`)
- Laporan harian (`core/report.py`)
- CLI (`cli.py`)
- Bot Telegram (`bot/telegram_bot.py`)

Contoh cepat:

```bash
python cli.py rules
python cli.py check --text "gula, sirup fruktosa, maltodekstrin, natrium benzoat" --json
python cli.py scrape --db instance/ceklabel_auto.sqlite3 --query snack --page-size 20
python cli.py report --db instance/ceklabel_auto.sqlite3
python scripts/run_daily_pipeline.py --query snack --page-size 20 --json
```

Dokumen detail: [`docs/CEKLABEL_AUTO_SCRIPTING.md`](docs/CEKLABEL_AUTO_SCRIPTING.md).

## Model opsional: YOLO & IndoBERT

Keduanya **tidak dibundling**. Tanpa aset ini aplikasi tetap berjalan: YOLO jatuh ke OCR seluruh gambar, IndoBERT jatuh ke NER kamus + fuzzy.

### YOLO deteksi region label

```bash
pip install ultralytics
```

Siapkan bobot `.pt` yang mengenali kelas dengan nama mengandung `composition`, `ingredient`, `nutrition`, `gizi`, `komposisi`, atau `label`. Lalu isi `.env`:

```env
YOLO_MODEL_PATH=models/yolo/label.pt
```

Restart aplikasi/worker. Box dengan confidence < 0.25 dan area < 20×20 piksel diabaikan; bila model gagal dimuat, OCR memakai gambar utuh. GPU tidak wajib.

### NER IndoBERT

Siapkan dataset BIO JSONL, lalu latih model lokal:

```bash
python scripts/weak_label_ner.py --input data/raw/ingredient_lines.jsonl --output data/ner/train.jsonl --seed 42
# periksa/koreksi label di data/ner/train.jsonl sebelum training
python scripts/train_ner.py --input data/ner/train.jsonl --output-dir models/ner-indobert --epochs 3
```

Aktifkan di `.env`:

```env
USE_FINE_TUNED_NER=true
NER_MODEL_PATH=models/ner-indobert
```

`NER_MODEL_PATH` lebih diutamakan daripada `NER_MODEL_NAME`. Model dimuat dengan `local_files_only=True`, jadi bobot harus sudah ada di path lokal atau di cache HuggingFace. Jika gagal dimuat, service otomatis kembali ke kamus.

## Korpus & scraping

Korpus RAG bisa diisi dari korpus contoh atau di-scrape dari sumber resmi:

```bash
flask --app wsgi ingest-corpus --use-seed
flask --app wsgi ingest-corpus --url https://www.kemenkes.go.id/artikel-contoh
flask --app wsgi ingest-corpus --source-file sources.txt
```

- `sources.txt` berisi satu URL per baris; `.json` juga bisa berisi `{"urls": [...]}`.
- Format yang didukung: HTML, PDF (`pdfplumber`), DOCX (`python-docx`), dan TXT.
- Teks dipotong menjadi chunk lalu disimpan ke `CorpusDocument`/`CorpusChunk` secara idempoten; RAG otomatis membangun ulang indeks saat korpus berubah.
- Daftar URL juga bisa diisi lewat `CORPUS_SOURCES` di `.env`.
- Jika tidak ada URL dan tidak ada `--use-seed`, perintah memakai `data/corpus/seed_corpus.json`.
- `number_year` diambil dari judul/URL yang memuat pola `No.` / `Nomor` + angka; `version` dibuat otomatis sebagai `ingest-<timestamp>` setiap ingest. Kutipan chat menampilkan keduanya bila tersedia.
- Korpus contoh tidak dihapus otomatis. Untuk produksi, reset DB atau hapus dokumen demo sebelum ingest resmi:

```bash
flask --app wsgi shell
>>> from app.extensions import db
>>> from app.models.chat import CorpusDocument
>>> doc = CorpusDocument.query.filter_by(source_url="local://seed_corpus.json").first()
>>> db.session.delete(doc) if doc else None
>>> db.session.commit()
```

## Sumber & disclaimer

Korpus demo di `data/corpus/seed_corpus.json` adalah **ringkasan edukasi**, bukan dokumen resmi. Sebelum produksi, ganti dengan dokumen Kemenkes/BPOM versi terbaru beserta nomor, tahun, halaman, dan URL resmi. CekLabel bukan pengganti saran tenaga kesehatan; untuk alergi berat selalu periksa label fisik kemasan.
