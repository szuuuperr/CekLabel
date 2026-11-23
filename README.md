# CekLabel

Aplikasi Flask untuk membantu konsumen Indonesia membaca label pangan kemasan: unggah foto label → OCR → ekstraksi → skor personal → alternatif produk, dengan chatbot RAG yang selalu menyertakan kutipan.

> **Status:** implementasi fondasi fungsional 70% sesuai `PRD_CekLabel.md` (semua *Must* dan sebagian besar *Should* prioritas tinggi). Bukan alat diagnosis; lihat halaman `/disclaimer` di aplikasi.

## Fitur yang tersedia

| Area | Fitur |
|---|---|
| Akun & profil | Registrasi, login, sesi tamu, reset password (token login tercatat di log saat development), profil alergen/kondisi/batas harian, hapus akun beserta data |
| Scan | Unggah 1–3 foto (file/kamera), validasi konten gambar, koreksi OCR, halaman hasil, riwayat + filter, hapus scan |
| Analisis | OCR EasyOCR + preprocessing OpenCV, NER kamus dengan fuzzy fallback (opsional IndoBERT), ekstraksi LLM/parser aturan dengan validasi terhadap teks OCR |
| Penilaian | Mesin skor transparan berbasis aturan: alergen override, gula, gula tersembunyi, pemanis buatan, pengawet, natrium + hipertensi, lemak jenuh, serat, protein |
| Rekomendasi | Alternatif produk dari katalog/demo dengan skor lebih baik dan alasan |
| Chatbot | RAG hybrid (BM25 + TF-IDF cosine + RRF), kutipan terverifikasi, penolakan bila tidak ada sumber, riwayat percakapan |
| Dashboard | Statistik, peta cluster 2D (UMAP fallback PCA), distribusi gula, radar, tren scan, halaman evaluasi |
| API | 20+ endpoint REST di `/api/v1` dengan sesi atau bearer token |
| Infrastruktur | App factory, blueprints, SQLAlchemy, Flask-Migrate, Celery/Redis (fallback eager), CORS, rate limiting opsional, Docker Compose + Nginx |

Tidak termasuk (30% berikutnya): bobot NER fine-tuned, YOLO deteksi label, UMAP streaming, UI perbandingan penuh dengan ekspor PDF/CSV, offline/PWA, pipeline email produksi.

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
  tasks/               # pipeline Celery (8 task)
  templates/ static/   # UI Bootstrap 5 mobile-first
data/corpus/           # korpus contoh untuk demo RAG
tests/                 # pengujian unit & integrasi
wsgi.py                # entrypoint Gunicorn & Celery
```

## Menjalankan secara lokal

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
copy .env.example .env        # lalu ubah SECRET_KEY jika perlu

flask --app wsgi init-db
flask --app wsgi seed-demo    # opsional: produk & korpus contoh
flask --app wsgi run
```

`seed-demo` juga membuat akun `demo@ceklabel.test` / `demo12345`. Buka `http://127.0.0.1:5000`. Kunjungi `/health` atau `/api/v1/health` untuk health check.

Tanpa Redis, pipeline dapat dijalankan eager dengan `CELERY_TASK_ALWAYS_EAGER=true`. Dengan Redis + Celery:

```bash
redis-server
celery -A wsgi.celery worker --loglevel=info --queues=scan_pipeline,default
```

> **Catatan OCR:** EasyOCR mengunduh model pada pemakaian pertama. Pastikan koneksi internet tersedia atau unduh model terlebih dahulu. LLM bersifat opsional; tanpa `LLM_API_KEY`, ekstraksi memakai parser aturan dan RAG memakai jawaban ekstraktif dari korpus.

## Docker

```bash
docker compose up -d --build
docker compose exec web flask seed-demo    # opsional, akun demo + data contoh
docker compose logs -f web worker
```

Nginx tersedia di port 80, Flower (profil `monitoring`) di 5555. Credential default di `docker-compose.yml` hanya untuk development.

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

## Aturan skor (ringkas)

Mulai dari 100. Alergen yang cocok dengan profil **meng-override** menjadi 0/`Sebaiknya dihindari`. Penalti: gula per sajian −5…−35; ≥3 sumber gula tersembunyi −15; pemanis buatan −8 (−20 untuk anak); pengawet −10; natrium −5…−25 (hipertensi minimal −15); lemak jenuh −10. Bonus: serat +5, protein +3. Kategori: 70–100 `Aman`, 40–69 `Hati-hati`, 0–39 `Sebaiknya dihindari`. Ambang batas ada di `app/config.py`.

## Pengujian

```bash
pytest -q
```

## Sumber & disclaimer

Korpus demo di `data/corpus/seed_corpus.json` adalah **ringkasan edukasi**, bukan dokumen resmi. Sebelum produksi, ganti dengan dokumen Kemenkes/BPOM versi terbaru beserta nomor, tahun, halaman, dan URL resmi. CekLabel bukan pengganti saran tenaga kesehatan; untuk alergi berat selalu periksa label fisik kemasan.
