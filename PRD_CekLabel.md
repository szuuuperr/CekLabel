# Product Requirements Document (PRD)
# CekLabel: Aplikasi Web Pembaca dan Penilai Label Makanan Kemasan

| Atribut | Keterangan |
|---|---|
| Nama Produk | CekLabel |
| Jenis Dokumen | Product Requirements Document (PRD) |
| Versi | 1.0 (Draft) |
| Tanggal | 22 November 2026 |
| Konteks | Proyek Akhir Matakuliah Aplikasi Web |
| Framework Utama | Flask (Python) |
| Status | Draft untuk review |

---

## Daftar Isi

1. [Ringkasan Eksekutif](#1-ringkasan-eksekutif)
2. [Latar Belakang dan Masalah](#2-latar-belakang-dan-masalah)
3. [Tujuan, Non-Tujuan, dan Metrik Keberhasilan](#3-tujuan-non-tujuan-dan-metrik-keberhasilan)
4. [Pengguna Sasaran dan Persona](#4-pengguna-sasaran-dan-persona)
5. [Ruang Lingkup](#5-ruang-lingkup)
6. [User Journey dan User Stories](#6-user-journey-dan-user-stories)
7. [Kebutuhan Fungsional](#7-kebutuhan-fungsional)
8. [Kebutuhan Non-Fungsional](#8-kebutuhan-non-fungsional)
9. [Arsitektur Sistem (Flask)](#9-arsitektur-sistem-flask)
10. [Desain Pipeline AI/ML](#10-desain-pipeline-aiml)
11. [Desain Skor Personal](#11-desain-skor-personal)
12. [Desain RAG Chatbot](#12-desain-rag-chatbot)
13. [Desain Database](#13-desain-database)
14. [Spesifikasi REST API](#14-spesifikasi-rest-api)
15. [Desain Antarmuka (UI/UX)](#15-desain-antarmuka-uiux)
16. [Data dan Dataset](#16-data-dan-dataset)
17. [Rencana Evaluasi dan Pengujian](#17-rencana-evaluasi-dan-pengujian)
18. [Keamanan, Privasi, dan Etika](#18-keamanan-privasi-dan-etika)
19. [Deployment dan DevOps](#19-deployment-dan-devops)
20. [Rencana Kerja dan Milestone](#20-rencana-kerja-dan-milestone)
21. [Risiko dan Mitigasi](#21-risiko-dan-mitigasi)
22. [Asumsi, Dependensi, dan Pertanyaan Terbuka](#22-asumsi-dependensi-dan-pertanyaan-terbuka)
23. [Luaran dan Kriteria Penerimaan](#23-luaran-dan-kriteria-penerimaan)
24. [Lampiran](#24-lampiran)

---

## 1. Ringkasan Eksekutif

**CekLabel** adalah aplikasi web berbasis **Flask** yang membantu masyarakat memahami label komposisi dan tabel gizi pada makanan/minuman kemasan. Pengguna cukup memotret label, lalu sistem:

1. membaca teks dari foto (OCR),
2. mengenali bahan penting seperti alergen, gula tersembunyi, dan pengawet (NER),
3. merapikan hasil menjadi data terstruktur,
4. menghitung **skor personal** sesuai profil kesehatan pengguna,
5. merekomendasikan **alternatif produk** yang lebih baik (clustering),
6. menjawab pertanyaan lanjutan melalui **chatbot RAG** dengan kutipan sumber resmi,
7. menampilkan semuanya di **dashboard** interaktif.

Produk ini adalah **alat edukasi**, bukan alat diagnosis atau pengganti saran tenaga kesehatan.

**Nilai utama:** produk yang sama dapat dinilai aman untuk satu orang dan sebaiknya dihindari untuk orang lain, dengan alasan yang transparan dan dapat ditelusuri ke sumber.

---

## 2. Latar Belakang dan Masalah

### 2.1 Latar Belakang
Hampir semua makanan kemasan memiliki label komposisi dan tabel informasi nilai gizi, tetapi sulit dipahami orang awam. Istilah seperti "maltodekstrin", "sirup fruktosa", atau "natrium benzoat" jarang dikenali, padahal sebagian merupakan gula tersembunyi atau pengawet. Bagi penderita diabetes, penderita alergi, atau orang tua yang memilih jajanan anak, salah membaca label dapat berdampak pada kesehatan.

### 2.2 Rumusan Masalah

| # | Masalah | Implikasi bagi Produk |
|---|---|---|
| P1 | Bagaimana membaca label dari foto secara otomatis, termasuk pada kemasan melengkung atau mengilap? | Perlu pipeline OCR yang tangguh dengan pra-pemrosesan citra dan koreksi manual |
| P2 | Bagaimana mengenali alergen, gula tersembunyi, dan bahan tambahan yang memiliki banyak nama? | Perlu NER (IndoBERT) dan kamus sinonim, bukan sekadar pencocokan kata |
| P3 | Bagaimana menilai produk secara personal sesuai kondisi pengguna? | Perlu profil pengguna dan mesin skor berbasis aturan yang transparan |
| P4 | Bagaimana memberi penjelasan dan menjawab pertanyaan yang dapat dipertanggungjawabkan sumbernya? | Perlu RAG dengan kutipan dan mekanisme menolak menjawab |

---

## 3. Tujuan, Non-Tujuan, dan Metrik Keberhasilan

### 3.1 Tujuan (Goals)

| ID | Tujuan |
|---|---|
| G1 | Menyediakan aplikasi web yang menerima foto label dan mengekstrak komposisi serta nilai gizi per sajian |
| G2 | Menandai alergen, gula tersembunyi, dan pengawet dengan NER |
| G3 | Memberikan skor personal beserta alasan yang mudah dipahami |
| G4 | Merekomendasikan alternatif produk sejenis dengan skor lebih baik |
| G5 | Menyediakan chatbot berbasis pedoman resmi yang selalu menyertakan kutipan sumber |
| G6 | Menyediakan dashboard analitik dan halaman evaluasi model |
| G7 | Ter-deploy dan dapat didemokan secara publik |

### 3.2 Non-Tujuan (Non-Goals)

- Mendiagnosis penyakit atau memberi anjuran medis/terapi.
- Menggantikan konsultasi dengan dokter, ahli gizi, atau tenaga kesehatan.
- Mendukung seluruh kategori pangan pada rilis awal (dibatasi ke **minuman kemasan** dan **camilan**).
- Aplikasi mobile native (cukup web responsif).
- Pemindaian barcode real-time dan integrasi toko online (di luar lingkup v1.0).
- Menjamin akurasi 100% OCR (pengguna disediakan opsi koreksi manual).

### 3.3 Metrik Keberhasilan

| Area | Metrik | Cara Ukur | Target Awal (usulan) |
|---|---|---|---|
| OCR | Character Error Rate (CER) dan Word Error Rate (WER) | Foto uji 100-200 foto dengan ground truth manual | CER ≤ 10% pada foto kondisi baik |
| NER | F1-score per jenis entitas | Dataset anotasi, split train/val/test | F1 makro ≥ 0,80 |
| Ekstraksi JSON | Persentase field yang cocok dengan hasil OCR dan ground truth | Validasi otomatis | ≥ 90% field valid |
| Clustering | Silhouette score + penilaian kewajaran rekomendasi | Perhitungan metrik + kuesioner pengguna | Silhouette > 0,25; kewajaran ≥ 3,5/5 |
| RAG | Persentase jawaban yang sesuai sumber | 30-50 pertanyaan uji dinilai manual | ≥ 80% sesuai sumber; 100% menolak bila sumber tidak ada pada kasus uji penolakan |
| Dampak | Waktu memahami sebuah label sebelum vs sesudah memakai aplikasi | Uji ke 10-20 orang | Penurunan waktu ≥ 40% |
| Kinerja | Waktu proses foto sampai hasil tampil | Pengukuran server | p95 ≤ 15 detik |

> Catatan: angka target bersifat usulan dan dapat disesuaikan setelah baseline pertama diukur.

---

## 4. Pengguna Sasaran dan Persona

### 4.1 Segmen Pengguna
- Penderita diabetes atau prediabetes
- Penderita alergi makanan (kacang, susu, telur, gluten)
- Orang tua yang memilih produk untuk anak
- Mahasiswa dan masyarakat umum yang ingin pola makan lebih sehat

### 4.2 Persona

**Persona 1: Bu Rina, 45 tahun, penderita diabetes tipe 2**
- Kebutuhan: tahu apakah minuman/camilan aman dan berapa gula per sajian, termasuk gula tersembunyi.
- Kendala: istilah teknis pada komposisi, tulisan kecil.
- Harapan: hasil jelas dengan warna dan alasan singkat.

**Persona 2: Dimas, 22 tahun, alergi kacang**
- Kebutuhan: peringatan cepat dan akurat tentang kacang, termasuk bentuk turunan dan peringatan "dapat mengandung".
- Kendala: label berbahasa campuran dan nama bahan beragam.
- Harapan: peringatan alergen yang tidak terlewat.

**Persona 3: Ibu Sari, 34 tahun, ibu dari anak usia 5 tahun**
- Kebutuhan: menilai jajanan anak, bertanya "aman diminum tiap hari?".
- Kendala: bingung dengan pengawet dan pemanis buatan.
- Harapan: jawaban yang disertai sumber yang bisa dipercaya.

**Persona 4: Raka, 20 tahun, mahasiswa**
- Kebutuhan: membandingkan dua produk dan membuat pilihan lebih sehat.
- Harapan: tampilan perbandingan berdampingan dan visual menarik.

---

## 5. Ruang Lingkup

### 5.1 Dalam Lingkup (In Scope) v1.0
- Autentikasi dasar dan profil kesehatan pengguna
- Unggah/pengambilan foto label (komposisi dan tabel gizi)
- OCR, NER, ekstraksi terstruktur, dan koreksi manual
- Skor personal dan penjelasan
- Rekomendasi alternatif berbasis clustering
- Perbandingan dua produk
- Chatbot RAG bersumber
- Dashboard analitik dan halaman evaluasi model
- Riwayat scan
- REST API internal
- Kategori: minuman kemasan dan camilan

### 5.2 Di Luar Lingkup (Out of Scope) v1.0
- Kategori pangan lain (makanan beku, bumbu, bayi/MPASI, suplemen)
- Barcode scanner dan sinkronisasi toko online
- Pelacakan asupan harian (food diary)
- Integrasi perangkat kesehatan
- Mode multi-bahasa selain Indonesia (Inggris sebagai stretch goal)

### 5.3 Stretch Goals
- Deteksi area tabel gizi dengan YOLO
- Mode offline/PWA
- Ekspor riwayat ke PDF/CSV
- Dukungan label berbahasa Inggris

---

## 6. User Journey dan User Stories

### 6.1 Alur Utama

```
Buat profil -> Foto label -> Lihat hasil (bahan, gizi, flag, skor)
   -> Lihat alternatif -> Tanya chatbot (jawaban + kutipan)
```

### 6.2 User Stories

| ID | Sebagai... | Saya ingin... | Agar... | Prioritas |
|---|---|---|---|---|
| US-01 | Pengguna baru | membuat profil singkat (alergi, batas gula, usia anak) | penilaian sesuai kondisi saya | Must |
| US-02 | Pengguna | memotret/mengunggah foto label | tidak perlu mengetik komposisi | Must |
| US-03 | Pengguna | melihat teks hasil OCR dan mengoreksinya | hasil akhir akurat meski OCR salah | Must |
| US-04 | Penderita alergi | melihat peringatan alergen yang jelas | terhindar dari reaksi alergi | Must |
| US-05 | Penderita diabetes | melihat gula tersembunyi dan total gula per sajian | mengontrol asupan gula | Must |
| US-06 | Pengguna | melihat skor personal beserta alasannya | memahami mengapa produk dinilai demikian | Must |
| US-07 | Pengguna | mendapat saran produk alternatif | memilih opsi yang lebih baik | Should |
| US-08 | Pengguna | bertanya ke chatbot dan melihat kutipan sumber | yakin jawabannya dapat dipertanggungjawabkan | Must |
| US-09 | Pengguna | membandingkan dua produk berdampingan | memutuskan pilihan lebih mudah | Should |
| US-10 | Pengguna | melihat riwayat scan | meninjau kembali produk sebelumnya | Should |
| US-11 | Pengguna | melihat disclaimer yang jelas | memahami batas penggunaan aplikasi | Must |
| US-12 | Admin/Dosen penilai | melihat halaman evaluasi model | menilai kualitas tiap tahap pipeline | Should |
| US-13 | Pengguna | melihat visualisasi (UMAP, radar, distribusi gula) | memahami posisi produk dibanding lainnya | Could |

---

## 7. Kebutuhan Fungsional

Prioritas memakai skema MoSCoW (Must / Should / Could).

### 7.1 Manajemen Pengguna dan Profil

| ID | Kebutuhan | Prioritas |
|---|---|---|
| FR-001 | Sistem menyediakan registrasi, login, dan logout (email + password ter-hash). | Must |
| FR-002 | Pengguna dapat membuat dan mengubah profil kesehatan: alergen (kacang, susu, telur, gluten, lainnya), kondisi (diabetes/prediabetes, hipertensi), batas gula/garam harian opsional, dan profil anak (usia). | Must |
| FR-003 | Tersedia mode tamu (guest) dengan profil sementara tanpa registrasi. | Should |
| FR-004 | Pengguna dapat menghapus akun beserta seluruh data dan foto miliknya. | Must |

### 7.2 Pengambilan dan Pemrosesan Foto

| ID | Kebutuhan | Prioritas |
|---|---|---|
| FR-010 | Pengguna dapat mengunggah 1-3 foto per produk (komposisi dan tabel gizi) lewat unggah file atau kamera perangkat. | Must |
| FR-011 | Sistem memvalidasi tipe file (JPG/PNG/WEBP), ukuran maksimum (usulan 8 MB), dan resolusi minimum. | Must |
| FR-012 | Sistem melakukan pra-pemrosesan citra: koreksi rotasi, perbaikan kontras, pengurangan silau, dan binarisasi adaptif. | Must |
| FR-013 | Sistem menjalankan OCR dan menghasilkan teks beserta skor kepercayaan per baris/kata. | Must |
| FR-014 | (Opsional) Sistem mendeteksi area tabel gizi dengan YOLO sebelum OCR. | Could |
| FR-015 | Sistem memberi umpan balik kualitas foto (terlalu gelap, buram, silau) dan meminta foto ulang bila kepercayaan OCR rendah. | Should |

### 7.3 Koreksi dan Ekstraksi Terstruktur

| ID | Kebutuhan | Prioritas |
|---|---|---|
| FR-020 | Pengguna dapat mengedit teks komposisi dan angka gizi hasil OCR sebelum penilaian dilakukan. | Must |
| FR-021 | Sistem mengenali entitas bahan dengan NER IndoBERT, dengan label minimal: `ALERGEN`, `GULA`, `PEMANIS`, `PENGAWET`, `PEWARNA`, `PENGENTAL/PENSTABIL`, `PERISA`, `BAHAN_UTAMA`. | Must |
| FR-022 | Sistem menormalisasi sinonim bahan (misalnya sirup fruktosa, glukosa, maltodekstrin → kelompok gula) menggunakan kamus bahan. | Must |
| FR-023 | LLM menghasilkan JSON terstruktur (bahan, nilai gizi per sajian, ukuran sajian, peringatan alergen). | Must |
| FR-024 | Output LLM divalidasi terhadap hasil OCR (nilai gizi dan bahan harus ditemukan di teks sumber); ketidakcocokan ditandai dan tidak dipakai begitu saja. | Must |
| FR-025 | Sistem mengenali peringatan alergen pada label (misalnya "mengandung...", "dapat mengandung..."). | Must |
| FR-026 | Sistem mengekstrak nilai gizi per sajian: energi, lemak, lemak jenuh, protein, karbohidrat, gula, natrium/garam, serat (bila ada), beserta ukuran sajian dan jumlah sajian per kemasan. | Must |

### 7.4 Penilaian dan Rekomendasi

| ID | Kebutuhan | Prioritas |
|---|---|---|
| FR-030 | Sistem menghitung skor personal (0-100) dan kategori (Aman / Hati-hati / Sebaiknya dihindari) berdasarkan profil dan data produk. | Must |
| FR-031 | Setiap skor disertai daftar alasan (faktor yang menaikkan/menurunkan skor) dan referensi aturan. | Must |
| FR-032 | Alergen yang cocok dengan profil pengguna selalu memicu peringatan utama, terlepas dari skor lain. | Must |
| FR-033 | Sistem mengelompokkan produk dengan clustering (K-Means, HDBSCAN) berdasarkan fitur gizi dan embedding komposisi. | Must |
| FR-034 | Sistem menyarankan 3-5 alternatif dari klaster yang sama atau terdekat dengan skor personal lebih baik. | Should |
| FR-035 | Sistem menampilkan perbandingan dua produk berdampingan (gizi, flag, skor). | Should |

### 7.5 Chatbot RAG

| ID | Kebutuhan | Prioritas |
|---|---|---|
| FR-040 | Pengguna dapat bertanya bebas terkait produk yang baru dipindai atau topik gizi umum. | Must |
| FR-041 | Sistem mengambil konteks dari korpus pedoman resmi (Kemenkes, BPOM) dengan hybrid retrieval (BM25 + vektor) dan reranking. | Must |
| FR-042 | Setiap jawaban menyertakan kutipan: nama dokumen, bagian/halaman, dan versi/tahun. | Must |
| FR-043 | Bila sumber tidak ditemukan atau relevansi di bawah ambang batas, chatbot menolak menjawab dan menyampaikan alasannya. | Must |
| FR-044 | Chatbot menyertakan konteks profil pengguna dan data produk terakhir pada prompt. | Should |
| FR-045 | Chatbot tidak memberi diagnosis atau dosis; pertanyaan medis diarahkan ke tenaga kesehatan. | Must |
| FR-046 | Riwayat percakapan tersimpan per sesi scan. | Should |

### 7.6 Dashboard dan Analitik

| ID | Kebutuhan | Prioritas |
|---|---|---|
| FR-050 | Peta UMAP interaktif untuk seluruh produk, berwarna menurut klaster/skor. | Should |
| FR-051 | Radar chart perbandingan profil gizi antarproduk. | Should |
| FR-052 | Distribusi kandungan gula per kategori produk. | Should |
| FR-053 | Riwayat scan pengguna dengan filter dan pencarian. | Should |
| FR-054 | Halaman evaluasi model: CER/WER OCR, F1 NER per entitas, silhouette clustering, dan hasil uji RAG. | Should |

### 7.7 Umum

| ID | Kebutuhan | Prioritas |
|---|---|---|
| FR-060 | Disclaimer "alat edukasi, bukan pengganti saran tenaga kesehatan" tampil jelas di halaman hasil, chatbot, dan footer. | Must |
| FR-061 | Antarmuka berbahasa Indonesia dan responsif (mobile-first). | Must |
| FR-062 | Pengguna dapat mengirim umpan balik atas hasil (benar/salah) untuk perbaikan. | Could |

---

## 8. Kebutuhan Non-Fungsional

| ID | Kategori | Kebutuhan |
|---|---|---|
| NFR-01 | Kinerja | Waktu dari unggah sampai hasil tampil p95 ≤ 15 detik untuk 1 foto; proses berat dijalankan asinkron dengan indikator progres. |
| NFR-02 | Kinerja | Halaman non-AI memuat ≤ 3 detik pada koneksi 4G. |
| NFR-03 | Ketersediaan | Target uptime demo ≥ 95% selama periode penilaian. |
| NFR-04 | Skalabilitas | Mendukung minimal 20 pengguna bersamaan pada lingkungan demo. |
| NFR-05 | Keamanan | Password di-hash (bcrypt/argon2), proteksi CSRF, validasi input, pembatasan laju (rate limiting), dan HTTPS. |
| NFR-06 | Privasi | Foto dan data profil kesehatan diperlakukan sebagai data sensitif; ada kebijakan retensi dan hapus akun. |
| NFR-07 | Aksesibilitas | Kontras warna memadai, ukuran teks dapat dibesarkan, dan label ARIA dasar. |
| NFR-08 | Keterlacakan | Setiap skor dan jawaban chatbot dapat ditelusuri ke aturan atau dokumen sumber. |
| NFR-09 | Reprodusibilitas | Eksperimen model punya skrip, seed, dan versi data yang tercatat. |
| NFR-10 | Maintainability | Kode terstruktur (blueprint, service layer), terdokumentasi, dan memiliki pengujian otomatis. |
| NFR-11 | Portabilitas | Aplikasi dapat dijalankan dengan Docker/Docker Compose. |
| NFR-12 | Kompatibilitas | Mendukung versi terbaru Chrome, Firefox, Safari, dan Edge (desktop dan mobile). |

---

## 9. Arsitektur Sistem (Flask)

### 9.1 Gambaran Arsitektur

```
+--------------------+       +-----------------------------------------+
|  Browser (Jinja2   | <---> |  Flask App (App Factory + Blueprints)   |
|  + JS + Plotly)    |  HTTP |  - auth, profile, scan, result, chat,   |
+--------------------+       |    dashboard, api                       |
                             +---------+---------------+---------------+
                                       |               |
                          enqueue job  |               | SQL
                                       v               v
                             +-----------------+   +---------------+
                             | Task Queue      |   | PostgreSQL /  |
                             | (Celery + Redis)|   | SQLite (dev)  |
                             +--------+--------+   +---------------+
                                      |
        +-----------------------------+-----------------------------+
        v                v                  v                       v
  [OCR service]   [NER service]      [LLM extraction]        [RAG service]
  EasyOCR/Tess.   IndoBERT           JSON + validasi         Vector store
  (+YOLO opsional)                                           + BM25 + rerank
```

### 9.2 Pilihan Teknologi

| Lapisan | Teknologi | Catatan |
|---|---|---|
| Web framework | **Flask 3.x** | App factory, Blueprint, Jinja2 |
| ORM dan migrasi | Flask-SQLAlchemy, Flask-Migrate (Alembic) | |
| Autentikasi | Flask-Login, Flask-WTF (CSRF), Werkzeug/bcrypt | |
| API dan validasi | Flask Blueprint REST, Marshmallow/Pydantic | Dokumentasi OpenAPI (Flasgger/apispec) |
| Task asinkron | Celery + Redis (alternatif ringan: RQ) | Untuk OCR/NER/LLM yang berat |
| Database | PostgreSQL (produksi), SQLite (dev) | |
| Vector store | FAISS atau Chroma | Untuk RAG dan embedding produk |
| OCR | EasyOCR / Tesseract, OpenCV untuk pra-pemrosesan | YOLO (Ultralytics) opsional |
| NER | HuggingFace Transformers, IndoBERT (fine-tuned) | |
| LLM | API LLM (misalnya Claude API) atau model lokal | Dikonfigurasi lewat environment variable |
| Embedding | Sentence-Transformers multibahasa/IndoBERT | |
| ML klasik | scikit-learn, hdbscan, umap-learn | |
| Visualisasi | Plotly (server-side JSON) + Chart.js/Plotly.js | |
| Frontend | Jinja2, Bootstrap/Tailwind, JavaScript | |
| Server | Gunicorn + Nginx | |
| Kontainer | Docker, Docker Compose | |
| Pengujian | pytest, pytest-flask, coverage | |

### 9.3 Struktur Folder Proyek

```
ceklabel/
├── app/
│   ├── __init__.py              # create_app() - app factory
│   ├── config.py                # Dev/Test/Prod config
│   ├── extensions.py            # db, migrate, login_manager, csrf, celery
│   ├── models/
│   │   ├── user.py              # User, HealthProfile
│   │   ├── product.py           # Product, Ingredient, NutritionFact
│   │   ├── scan.py              # Scan, ScanImage, ScanResult
│   │   └── chat.py              # ChatSession, ChatMessage, Citation
│   ├── blueprints/
│   │   ├── auth/                # routes.py, forms.py
│   │   ├── profile/
│   │   ├── scan/                # upload, koreksi, hasil
│   │   ├── compare/
│   │   ├── chat/
│   │   ├── dashboard/
│   │   └── api/                 # REST API v1
│   ├── services/
│   │   ├── ocr_service.py
│   │   ├── ner_service.py
│   │   ├── extraction_service.py   # LLM -> JSON + validasi
│   │   ├── scoring_service.py      # skor personal berbasis aturan
│   │   ├── cluster_service.py
│   │   ├── recommend_service.py
│   │   └── rag_service.py
│   ├── tasks/                   # Celery tasks (pipeline asinkron)
│   ├── ml/
│   │   ├── models/              # bobot NER, artefak clustering
│   │   ├── dictionaries/        # kamus gula, alergen, pengawet
│   │   └── prompts/             # template prompt LLM/RAG
│   ├── templates/               # Jinja2 (base, scan, result, chat, dashboard)
│   ├── static/                  # css, js, img
│   └── utils/                   # validators, image_utils, logging
├── data/
│   ├── raw/                     # Open Food Facts, foto uji
│   ├── processed/
│   ├── annotations/             # anotasi NER
│   └── corpus/                  # dokumen pedoman (PDF resmi) + indeks
├── notebooks/                   # eksplorasi, pelatihan NER, clustering
├── scripts/                     # ingest_off.py, build_index.py, evaluate_*.py
├── migrations/
├── tests/
│   ├── unit/
│   ├── integration/
│   └── eval/                    # set uji OCR, NER, RAG
├── docker/
├── .env.example
├── requirements.txt
├── docker-compose.yml
├── wsgi.py
└── README.md
```

### 9.4 Rancangan Blueprint dan Route (Halaman Web)

| Blueprint | Route | Fungsi |
|---|---|---|
| `auth` | `/register`, `/login`, `/logout` | Autentikasi |
| `profile` | `/profile`, `/profile/edit` | Kelola profil kesehatan |
| `scan` | `/scan/new` | Form unggah/kamera |
| `scan` | `/scan/<id>/correct` | Koreksi teks OCR |
| `scan` | `/scan/<id>` | Halaman hasil (bahan, gizi, flag, skor, alternatif) |
| `scan` | `/history` | Riwayat scan |
| `compare` | `/compare?a=<id>&b=<id>` | Perbandingan dua produk |
| `chat` | `/scan/<id>/chat` | Chatbot kontekstual produk |
| `dashboard` | `/dashboard`, `/dashboard/evaluation` | Visualisasi dan evaluasi model |
| `main` | `/`, `/about`, `/disclaimer` | Halaman statis |

### 9.5 Alur Pemrosesan Asinkron

1. Pengguna mengunggah foto → Flask menyimpan file, membuat record `Scan` berstatus `queued`, mengantrekan task Celery, dan mengembalikan `scan_id`.
2. Task menjalankan: pra-pemrosesan → OCR → NER → ekstraksi JSON + validasi → skor → rekomendasi, lalu memperbarui status (`processing`, `needs_review`, `done`, `failed`).
3. Frontend melakukan polling (`GET /api/v1/scans/<id>/status`) atau memakai Server-Sent Events untuk menampilkan progres.
4. Bila kepercayaan OCR rendah, status `needs_review` mengarahkan pengguna ke halaman koreksi.

---

## 10. Desain Pipeline AI/ML

### Tahap 1: OCR
- **Pra-pemrosesan (OpenCV):** koreksi orientasi, resize, CLAHE untuk kontras, denoise, pengurangan silau (inpainting/thresholding), dan perataan kelengkungan sederhana (opsional).
- **OCR:** EasyOCR (utama) dan Tesseract (pembanding), dievaluasi pada foto uji sendiri. Output: teks, bounding box, dan confidence.
- **Deteksi area (opsional):** YOLO untuk mendeteksi region "Informasi Nilai Gizi" dan "Komposisi" agar OCR lebih terarah.
- **Keluaran:** teks mentah per region + confidence + flag kualitas.

### Tahap 2: NER dengan IndoBERT
- **Model:** fine-tuning IndoBERT untuk token classification.
- **Label:** `ALERGEN`, `GULA`, `PEMANIS`, `PENGAWET`, `PEWARNA`, `PENGENTAL`, `PERISA`, `BAHAN_UTAMA`, `O`.
- **Data latih:** komposisi dari Open Food Facts (berbahasa Indonesia), dianotasi sebagian secara manual dan dibantu weak labeling dari kamus, lalu diverifikasi manual. Skema anotasi: BIO.
- **Penanganan variasi tulisan:** normalisasi huruf kapital, kesalahan OCR umum (misalnya `l`/`1`, `O`/`0`), dan tanda baca; pencocokan fuzzy sebagai cadangan.
- **Keluaran:** daftar entitas dengan label, span, dan confidence.

### Tahap 3: Ekstraksi Terstruktur dengan LLM
- LLM menerima teks OCR + entitas NER, lalu menghasilkan JSON sesuai skema (lihat Lampiran A).
- **Validasi:** (a) skema JSON valid; (b) setiap bahan harus ditemukan di teks OCR (pencocokan fuzzy); (c) angka gizi harus muncul di teks OCR; (d) konsistensi satuan. Elemen yang gagal validasi ditandai `unverified` dan ditampilkan ke pengguna untuk dikoreksi.
- Temperatur rendah dan mode keluaran terstruktur untuk mengurangi halusinasi.

### Tahap 4: Clustering Produk
- **Fitur:** nilai gizi per 100 g/ml (dinormalisasi per sajian), proporsi flag bahan, dan embedding komposisi.
- **Algoritma:** K-Means (jumlah klaster dipilih lewat silhouette/elbow) dan HDBSCAN sebagai pembanding; reduksi dimensi dengan UMAP untuk visualisasi.
- **Keluaran:** label klaster per produk, centroid/profil klaster, dan koordinat UMAP.

### Tahap 5: Skor Personal dan Alternatif
- Skor berbasis aturan (lihat bagian 11) dengan input profil dan data produk.
- Alternatif: kandidat dari klaster yang sama atau klaster terdekat, diurutkan menurut skor personal untuk pengguna tersebut, dengan filter kategori yang sama dan alergen aman.

### Tahap 6: RAG
Lihat bagian 12.

### Tahap 7: Presentasi
Hasil dirender di Flask (Jinja2) dengan grafik Plotly.

---

## 11. Desain Skor Personal

### 11.1 Prinsip
- **Transparan:** berbasis aturan yang dapat dijelaskan, bukan kotak hitam.
- **Aman terlebih dahulu:** alergen yang cocok profil mengalahkan semua faktor lain.
- **Berbasis pedoman:** ambang batas merujuk pedoman resmi (misalnya anjuran batas harian gula, garam, dan lemak dari Kemenkes dan label BPOM) yang **harus diverifikasi terhadap dokumen resmi terbaru** sebelum dikodekan.
- **Dapat dikonfigurasi:** ambang batas disimpan di file konfigurasi/tabel, bukan hardcode.

### 11.2 Struktur Skor (usulan)

```
skor_awal = 100
untuk setiap aturan yang terpicu: skor -= penalti (atau += bonus), dengan batas 0-100
override: jika alergen_profil ∈ bahan atau ada peringatan "dapat mengandung" alergen profil
          -> kategori = "Sebaiknya dihindari" + peringatan utama
```

### 11.3 Contoh Aturan

| Faktor | Kondisi | Efek | Profil Terkait |
|---|---|---|---|
| Alergen cocok | Bahan/turunan alergen profil terdeteksi | Override: Hindari | Alergi |
| Jejak alergen | Pernyataan "dapat mengandung" alergen profil | Override: Hati-hati/Hindari (konfigurabel) | Alergi |
| Gula per sajian | Proporsi terhadap batas gula harian profil | Penalti bertingkat | Diabetes/prediabetes, anak |
| Gula tersembunyi | Jumlah bahan dari kelompok gula | Penalti tambahan | Diabetes, anak |
| Pemanis buatan | Terdeteksi (aspartam, sukralosa, dsb.) | Penalti/peringatan informatif sesuai profil anak | Anak |
| Pengawet/pewarna | Terdeteksi pada kelompok tertentu | Penalti ringan, informatif | Anak, umum |
| Natrium | Proporsi terhadap batas natrium harian | Penalti bertingkat | Hipertensi, umum |
| Lemak jenuh | Proporsi terhadap batas lemak | Penalti bertingkat | Umum |
| Serat/protein | Nilai relatif baik | Bonus ringan | Umum |

### 11.3.1 Kategori Skor

| Rentang | Kategori | Warna |
|---|---|---|
| 70-100 | Aman | Hijau |
| 40-69 | Hati-hati | Kuning |
| 0-39 | Sebaiknya dihindari | Merah |

### 11.4 Keluaran Penjelasan
Setiap skor menyertakan daftar alasan terurut menurut dampak, contoh:
> "Mengandung 18 g gula per sajian (± X% dari batas gula harian Anda) dan sirup fruktosa sebagai gula tambahan. Terdeteksi pemanis buatan."

---

## 12. Desain RAG Chatbot

### 12.1 Korpus
- Pedoman gizi Kemenkes (misalnya pedoman gizi seimbang, anjuran konsumsi gula, garam, lemak).
- Peraturan BPOM tentang label pangan olahan dan informasi nilai gizi.
- Dokumen tambahan yang relevan (misalnya pedoman alergen, bila tersedia dari sumber resmi).
- **Wajib:** gunakan versi terbaru dan unduh dari sumber resmi; catat metadata (judul, nomor/tahun, URL, tanggal unduh).

### 12.2 Pipeline

1. **Ingest:** ekstraksi teks PDF → pembersihan → pemecahan (chunking) per pasal/bagian dengan overlap, menyimpan metadata (dokumen, bab/pasal, halaman).
2. **Indeks:** embedding + FAISS/Chroma, plus indeks BM25.
3. **Retrieval hibrida:** gabungkan skor BM25 dan vektor (misalnya Reciprocal Rank Fusion), ambil top-k.
4. **Reranking:** cross-encoder pada top-k kandidat.
5. **Gerbang relevansi:** bila skor tertinggi di bawah ambang batas → **tolak menjawab** ("Saya tidak menemukan sumber yang mendukung jawaban ini").
6. **Generasi:** LLM menjawab **hanya** dari konteks terambil, dengan instruksi tegas untuk menyertakan kutipan `[n]` dan tidak menambahkan klaim di luar konteks.
7. **Pasca-validasi:** setiap kutipan `[n]` harus merujuk ke chunk yang benar-benar diambil; jawaban tanpa kutipan valid ditolak/diulang.
8. **Keluaran:** jawaban + daftar sumber (dokumen, bagian, halaman, tautan).

### 12.3 Kebijakan Keamanan Jawaban
- Tidak memberi diagnosis, dosis obat, atau anjuran terapi.
- Pertanyaan di luar domain (gizi/label pangan) ditolak dengan sopan.
- Penguatan prompt terhadap prompt injection (konteks dokumen diperlakukan sebagai data, bukan instruksi).
- Disclaimer ditampilkan di antarmuka chatbot.

### 12.4 Set Uji RAG
- 30-50 pertanyaan uji, mencakup: pertanyaan yang jawabannya ada di korpus, pertanyaan yang tidak ada (harus ditolak), pertanyaan ambigu, dan pertanyaan dengan konteks profil.
- Penilaian: kesesuaian dengan sumber, ketepatan kutipan, dan ketepatan penolakan.

---

## 13. Desain Database

### 13.1 Entitas Utama

```
User(id, email, password_hash, display_name, is_guest, created_at)
HealthProfile(id, user_id, allergens JSON, conditions JSON,
              daily_sugar_limit_g, daily_sodium_limit_mg,
              child_age_years, notes, updated_at)

Product(id, name, brand, category, barcode NULL, source{user|off},
        cluster_id NULL, umap_x NULL, umap_y NULL, created_at)
Ingredient(id, canonical_name, group{gula|pemanis|pengawet|pewarna|alergen|lain},
           aliases JSON, allergen_type NULL)
ProductIngredient(product_id, ingredient_id, raw_text, position, confidence)
NutritionFact(id, product_id, serving_size, serving_unit, servings_per_pack,
              energy_kcal, fat_g, sat_fat_g, protein_g, carbs_g,
              sugar_g, sodium_mg, fiber_g)

Scan(id, user_id, product_id, status{queued|processing|needs_review|done|failed},
     ocr_confidence, created_at, completed_at)
ScanImage(id, scan_id, file_path, type{composition|nutrition|other})
ScanResult(id, scan_id, ocr_text_raw, ocr_text_corrected, extracted_json,
           flags JSON, score, category, reasons JSON, model_versions JSON)
Recommendation(id, scan_id, alt_product_id, alt_score, rank, reason)

ChatSession(id, scan_id NULL, user_id, created_at)
ChatMessage(id, session_id, role{user|assistant}, content, refused BOOL, created_at)
Citation(id, message_id, document_title, section, page, url, chunk_id, score)

CorpusDocument(id, title, regulator, number_year, source_url, downloaded_at, version)
CorpusChunk(id, document_id, section, page, text, embedding_ref)

EvalRun(id, component{ocr|ner|rag|cluster}, metrics JSON, dataset_version, created_at)
Feedback(id, scan_id, user_id, rating, comment, created_at)
```

### 13.2 Catatan Desain
- Foto disimpan di penyimpanan privat dengan nama acak; path disimpan di database.
- `model_versions` pada `ScanResult` mencatat versi OCR/NER/LLM agar hasil dapat direproduksi.
- Indeks pada `Scan.user_id`, `Product.cluster_id`, dan `ProductIngredient.ingredient_id`.

---

## 14. Spesifikasi REST API

Basis: `/api/v1`. Format: JSON. Autentikasi: sesi Flask-Login (web) atau token (opsional untuk klien lain).

### 14.1 Daftar Endpoint

| Metode | Endpoint | Deskripsi |
|---|---|---|
| POST | `/auth/register` | Registrasi |
| POST | `/auth/login` | Login |
| GET/PUT | `/profile` | Ambil/ubah profil kesehatan |
| POST | `/scans` | Unggah foto (multipart) dan mulai pemrosesan |
| GET | `/scans` | Riwayat scan (paginasi, filter) |
| GET | `/scans/{id}` | Detail hasil scan |
| GET | `/scans/{id}/status` | Status dan progres pemrosesan |
| PUT | `/scans/{id}/correction` | Kirim koreksi teks/angka, memicu penilaian ulang |
| DELETE | `/scans/{id}` | Hapus scan dan foto |
| GET | `/scans/{id}/alternatives` | Rekomendasi alternatif |
| GET | `/compare?a={id}&b={id}` | Data perbandingan dua produk |
| POST | `/chat/sessions` | Buat sesi chat (opsional `scan_id`) |
| POST | `/chat/sessions/{id}/messages` | Kirim pertanyaan, terima jawaban + kutipan |
| GET | `/dashboard/umap` | Data peta UMAP |
| GET | `/dashboard/sugar-distribution` | Distribusi gula per kategori |
| GET | `/dashboard/radar?ids=1,2,3` | Data radar chart |
| GET | `/evaluation` | Ringkasan metrik evaluasi model |
| GET | `/health` | Health check |

### 14.2 Contoh Request/Response

**POST `/api/v1/scans`** (multipart: `composition_image`, `nutrition_image`, `category`)
```json
{ "scan_id": 128, "status": "queued" }
```

**GET `/api/v1/scans/128`**
```json
{
  "scan_id": 128,
  "status": "done",
  "product": { "name": "Teh Botol Contoh", "category": "minuman" },
  "ingredients": [
    { "name": "air", "group": "bahan_utama", "confidence": 0.98 },
    { "name": "gula", "group": "gula", "confidence": 0.97 },
    { "name": "natrium benzoat", "group": "pengawet", "confidence": 0.91 }
  ],
  "nutrition_per_serving": {
    "serving_size": "250 ml", "energy_kcal": 90, "sugar_g": 20, "sodium_mg": 35
  },
  "flags": [
    { "type": "gula_tersembunyi", "items": ["sirup fruktosa"] },
    { "type": "pengawet", "items": ["natrium benzoat"] }
  ],
  "personal_score": {
    "value": 38, "category": "Sebaiknya dihindari",
    "reasons": [
      { "factor": "gula_per_sajian", "impact": -35, "detail": "20 g per sajian" }
    ]
  },
  "disclaimer": "Alat edukasi, bukan pengganti saran tenaga kesehatan."
}
```

> Seluruh nilai pada contoh adalah ilustrasi, bukan data produk nyata.

**POST `/api/v1/chat/sessions/{id}/messages`**
```json
// request
{ "question": "Aman diminum tiap hari untuk anak 5 tahun?" }

// response (ada sumber)
{
  "answer": "…jawaban ringkas berdasarkan pedoman… [1][2]",
  "refused": false,
  "citations": [
    { "n": 1, "document": "Judul Dokumen Resmi", "section": "Bab/Pasal", "page": 12, "url": "…" }
  ]
}

// response (tanpa sumber)
{
  "answer": "Saya tidak menemukan sumber resmi yang mendukung jawaban atas pertanyaan ini.",
  "refused": true,
  "citations": []
}
```

### 14.3 Konvensi Error

```json
{ "error": { "code": "INVALID_IMAGE", "message": "Format gambar tidak didukung", "details": {} } }
```
Kode HTTP: 400 (validasi), 401/403 (autentikasi/otorisasi), 404, 413 (file terlalu besar), 429 (rate limit), 500.

---

## 15. Desain Antarmuka (UI/UX)

### 15.1 Prinsip
Mobile-first, bahasa sederhana, hasil dapat dipahami dalam beberapa detik, warna sebagai penanda utama (disertai teks/ikon agar ramah buta warna).

### 15.2 Halaman dan Komponen

| Halaman | Isi Utama |
|---|---|
| Beranda | Penjelasan singkat, tombol "Mulai Scan", disclaimer |
| Profil | Form alergi (checkbox), kondisi, batas gula/garam, profil anak |
| Scan Baru | Unggah/kamera, panduan memotret (pencahayaan, hindari silau), pratinjau |
| Koreksi OCR | Teks hasil OCR berdampingan dengan foto; sorot baris berkepercayaan rendah; tombol "Simpan & Nilai" |
| Hasil | Kartu skor (warna + angka), peringatan alergen di bagian atas, daftar bahan bertanda, tabel gizi per sajian, alasan skor, tombol alternatif dan chatbot |
| Alternatif | Kartu 3-5 produk dengan skor dan alasan lebih baik |
| Perbandingan | Dua kolom berdampingan + radar chart |
| Chatbot | Antarmuka percakapan, setiap jawaban dengan kutipan dapat diklik, label "ditolak: tidak ada sumber" |
| Riwayat | Daftar scan, pencarian, filter skor/kategori |
| Dashboard | Peta UMAP, radar chart, distribusi gula, ringkasan penggunaan |
| Evaluasi Model | Tabel/grafik CER/WER, F1 NER per entitas, silhouette, hasil uji RAG |

### 15.3 Wireframe Teks: Halaman Hasil

```
+--------------------------------------------------+
| [!] PERINGATAN: Mengandung susu (sesuai profil)  |
+--------------------------------------------------+
|  Skor Personal:  38 / 100   [MERAH] Hindari      |
|  Alasan: gula 20 g/sajian; sirup fruktosa; ...   |
+--------------------------------------------------+
|  Bahan Terbaca      | Informasi Gizi / Sajian    |
|  - gula [GULA]      | Energi 90 kkal             |
|  - natrium benzoat  | Gula 20 g                  |
|    [PENGAWET]       | Natrium 35 mg              |
+--------------------------------------------------+
|  [Lihat Alternatif] [Tanya Chatbot] [Bandingkan] |
|  Disclaimer: alat edukasi, bukan saran medis     |
+--------------------------------------------------+
```

### 15.4 Aksesibilitas
Kontras sesuai pedoman WCAG AA, label form yang jelas, navigasi keyboard, dan teks alternatif untuk grafik.

---

## 16. Data dan Dataset

| Sumber | Isi | Kegunaan | Catatan |
|---|---|---|---|
| Open Food Facts | Data gizi dan komposisi produk | Clustering, data latih NER, basis katalog produk alternatif | Periksa lisensi (ODbL) dan atribusi; filter produk Indonesia dan kategori target |
| Foto kemasan sendiri | 100-200 foto dari warung dan minimarket | Data uji OCR dan demo | Sertakan variasi: melengkung, mengilap, cahaya rendah; buat ground truth manual |
| Dokumen pedoman resmi | Kemenkes dan BPOM | Korpus RAG | Gunakan versi terbaru dari situs resmi; catat metadata versi |
| Kamus bahan | Daftar gula tersembunyi, alergen, pengawet, pemanis + sinonim | NER, normalisasi, skor | Disusun manual berdasarkan sumber resmi dan literatur gizi |

### 16.1 Pembagian Data
- **NER:** train/validation/test (misalnya 70/15/15), dengan stratifikasi per label.
- **OCR:** seluruh foto sendiri sebagai test set; sebagian kecil untuk tuning pra-pemrosesan.
- **Clustering:** seluruh data produk; evaluasi internal (silhouette) + penilaian pengguna.

### 16.2 Kualitas dan Etika Data
- Dokumentasikan proses anotasi (pedoman, jumlah anotator, kesepakatan antar-anotator bila memungkinkan).
- Foto tidak boleh memuat wajah atau data pribadi; jika ada, dipotong/dihapus.

---

## 17. Rencana Evaluasi dan Pengujian

### 17.1 Evaluasi Model

| Komponen | Metrik | Metode |
|---|---|---|
| OCR | CER, WER; perbandingan EasyOCR vs Tesseract; dampak pra-pemrosesan | Ground truth manual, laporan per kondisi foto |
| NER | Precision, Recall, F1 per entitas (seqeval) | Test set beranotasi |
| Ekstraksi LLM | Persentase field valid dan cocok | Validasi otomatis + sampel manual |
| Clustering | Silhouette, Davies-Bouldin; stabilitas klaster; penilaian kewajaran rekomendasi (skala 1-5) | Metrik + kuesioner |
| RAG | % jawaban sesuai sumber, ketepatan kutipan, ketepatan penolakan | 30-50 pertanyaan uji dinilai manual |
| Dampak | Waktu memahami label sebelum vs sesudah | Uji pengguna 10-20 orang, usulan desain within-subject |

### 17.2 Pengujian Perangkat Lunak

| Jenis | Cakupan |
|---|---|
| Unit | Service skor, normalisasi bahan, validator JSON, parser angka gizi |
| Integrasi | Alur unggah → pipeline → hasil; endpoint API; autentikasi |
| End-to-end | Skenario utama pengguna (profil → scan → hasil → chat) |
| Keamanan | Uji unggah file berbahaya, CSRF, akses lintas pengguna |
| Beban ringan | 20 pengguna bersamaan pada lingkungan demo |
| Usability | Uji dengan 10-20 pengguna dari persona berbeda |

### 17.3 Kriteria Lulus Rilis
Semua requirement berprioritas **Must** terpenuhi, tidak ada bug kritis terbuka, dan metrik evaluasi telah diukur serta dilaporkan (terlepas dari tercapai atau tidaknya target, disertai analisis).

---

## 18. Keamanan, Privasi, dan Etika

### 18.1 Keamanan Aplikasi
- Hash password (bcrypt/argon2), cookie sesi aman (`HttpOnly`, `Secure`, `SameSite`).
- Proteksi CSRF (Flask-WTF), validasi dan sanitasi input, batas ukuran unggahan.
- Validasi file gambar secara konten (bukan hanya ekstensi), nama file diacak, penyimpanan di luar direktori publik.
- Rate limiting (Flask-Limiter) pada login, unggah, dan chat.
- Otorisasi per objek: pengguna hanya dapat mengakses scan dan chat miliknya.
- Rahasia (API key LLM, kredensial DB) di environment variable, bukan di repositori.
- Pertahanan prompt injection pada ekstraksi LLM dan RAG.

### 18.2 Privasi
- Profil kesehatan (alergi, kondisi) adalah data sensitif: kumpulkan seminimal mungkin, simpan terenkripsi bila memungkinkan, dan jelaskan tujuan penggunaan.
- Persetujuan eksplisit sebelum menyimpan data; fitur hapus akun dan data.
- Kebijakan retensi foto (usulan: foto asli dihapus otomatis setelah N hari; hasil terstruktur dipertahankan).
- Bila memakai API LLM pihak ketiga, informasikan kepada pengguna bahwa teks produk diproses layanan eksternal, dan jangan mengirim data identitas pengguna.
- Selaraskan dengan prinsip pelindungan data pribadi yang berlaku di Indonesia (UU PDP); tinjau ulang kepatuhan sebelum peluncuran publik.

### 18.3 Etika dan Tanggung Jawab
- Disclaimer yang jelas: bukan diagnosis, bukan pengganti tenaga kesehatan.
- Untuk alergi berat, anjurkan pengguna **selalu memeriksa label fisik** karena OCR dapat salah.
- Tampilkan tingkat kepercayaan OCR dan tandai data yang belum terverifikasi.
- Hindari klaim berlebihan ("pasti aman"); gunakan bahasa hati-hati.
- Evaluasi potensi bias: dataset berasal dari produk tertentu dan mungkin tidak mewakili seluruh pasar.

---

## 19. Deployment dan DevOps

### 19.1 Lingkungan
| Lingkungan | Tujuan | Konfigurasi |
|---|---|---|
| Dev | Pengembangan lokal | SQLite, Flask debug, model kecil |
| Staging/Demo | Uji dan demo | Docker Compose: web, worker, redis, postgres |
| Produksi demo | Akses publik untuk penilaian | Gunicorn + Nginx, HTTPS |

### 19.2 Komponen Docker Compose
- `web` (Flask + Gunicorn)
- `worker` (Celery, memuat model OCR/NER)
- `redis` (broker/cache)
- `db` (PostgreSQL)
- `nginx` (reverse proxy, TLS)

### 19.3 Pertimbangan
- Model NER dan OCR dimuat sekali per worker (lazy loading) untuk menghemat waktu.
- Bila sumber daya terbatas: gunakan Tesseract/EasyOCR CPU, kuantisasi model NER, dan API LLM eksternal.
- Opsi hosting: VPS, Railway/Render, atau kampus; pastikan RAM memadai (usulan ≥ 4-8 GB untuk worker).
- CI sederhana (GitHub Actions): lint (ruff/flake8), pytest, build image.
- Logging terstruktur, pemantauan error (misalnya Sentry), dan backup database berkala.

### 19.4 Konfigurasi (`.env.example`)
```
FLASK_ENV=production
SECRET_KEY=...
DATABASE_URL=postgresql://...
REDIS_URL=redis://...
LLM_API_KEY=...
LLM_MODEL=...
UPLOAD_FOLDER=/data/uploads
MAX_CONTENT_LENGTH=8388608
```

---

## 20. Rencana Kerja dan Milestone

Asumsi: durasi proyek sekitar 12 minggu (sesuaikan dengan kalender akademik).

| Fase | Minggu | Aktivitas | Keluaran |
|---|---|---|---|
| 0. Persiapan | 1 | Finalisasi PRD, pembagian peran, setup repo, Docker dasar | Repo + PRD v1.0 |
| 1. Data | 2-3 | Unduh Open Food Facts, kumpulkan 100-200 foto, anotasi awal NER, kumpulkan dokumen pedoman | Dataset v1, korpus awal |
| 2. OCR | 3-4 | Pra-pemrosesan, EasyOCR vs Tesseract, evaluasi CER/WER | Pipeline OCR + laporan |
| 3. NER dan Ekstraksi | 4-6 | Fine-tuning IndoBERT, kamus bahan, ekstraksi JSON + validasi | Model NER + evaluasi F1 |
| 4. Clustering dan Skor | 6-7 | Clustering, UMAP, mesin skor, rekomendasi | Modul skor + klaster |
| 5. RAG | 7-8 | Ingest korpus, hybrid retrieval, reranking, kutipan, uji 30-50 pertanyaan | Chatbot RAG + evaluasi |
| 6. Aplikasi Flask | 5-9 (paralel) | Auth, profil, scan, hasil, chat, dashboard, API | Aplikasi berjalan |
| 7. Integrasi dan Uji | 9-10 | Integrasi pipeline, pengujian, perbaikan, uji pengguna | Laporan uji |
| 8. Deploy dan Dokumentasi | 11 | Deploy, dokumentasi, video demo | App ter-deploy |
| 9. Finalisasi | 12 | Laporan akhir, presentasi | Laporan + demo |

### 20.1 Pembagian Peran (usulan bila tim)
- **AI/ML:** OCR, NER, clustering, evaluasi
- **Backend Flask:** API, database, pipeline asinkron, keamanan
- **RAG/LLM:** korpus, retrieval, prompt, evaluasi jawaban
- **Frontend/UX:** template, dashboard, uji pengguna
- **Dokumentasi/QA:** laporan, pengujian, demo

---

## 21. Risiko dan Mitigasi

| ID | Risiko | Dampak | Kemungkinan | Mitigasi |
|---|---|---|---|---|
| R1 | OCR buruk pada kemasan melengkung/mengilap | Tinggi | Tinggi | Pra-pemrosesan, panduan memotret, koreksi manual, multi-foto, YOLO opsional |
| R2 | Data anotasi NER terlalu sedikit | Tinggi | Sedang | Weak labeling dengan kamus, augmentasi, anotasi bertahap, transfer learning |
| R3 | LLM berhalusinasi pada ekstraksi | Tinggi | Sedang | Validasi terhadap teks OCR, temperatur rendah, tandai `unverified` |
| R4 | Chatbot memberi jawaban tanpa dasar | Tinggi | Sedang | Gerbang relevansi, validasi kutipan, penolakan, set uji penolakan |
| R5 | Salah deteksi alergen yang membahayakan | Sangat tinggi | Rendah-Sedang | Prinsip aman-dahulu, pencocokan ganda NER + kamus, disclaimer, anjuran cek label fisik |
| R6 | Dokumen pedoman berubah/tidak lengkap | Sedang | Sedang | Catat versi, jadwal pembaruan korpus, tampilkan tahun dokumen |
| R7 | Sumber daya komputasi terbatas | Sedang | Tinggi | Model ringan, antrean asinkron, API LLM eksternal, caching |
| R8 | Cakupan terlalu luas | Sedang | Tinggi | Batasi kategori (minuman dan camilan), terapkan prioritas MoSCoW |
| R9 | Kebocoran data sensitif | Tinggi | Rendah | Minimasi data, otorisasi ketat, retensi, hapus akun |
| R10 | Hasil clustering tidak bermakna | Sedang | Sedang | Eksperimen fitur dan algoritma, evaluasi pengguna, fallback aturan kemiripan |
| R11 | Waktu tidak cukup | Tinggi | Sedang | Fokus pada Must lebih dulu, stretch goal opsional, milestone mingguan |

---

## 22. Asumsi, Dependensi, dan Pertanyaan Terbuka

### 22.1 Asumsi
- Pengguna memotret label dengan kualitas yang memadai dan dapat memotret ulang.
- Label produk berbahasa Indonesia (sebagian dapat bercampur Inggris).
- Open Food Facts memiliki cakupan produk Indonesia yang cukup untuk kategori terpilih.
- Akses ke API LLM atau sumber daya untuk menjalankan model lokal tersedia.

### 22.2 Dependensi
- Dokumen resmi Kemenkes/BPOM dapat diakses dan boleh digunakan sebagai korpus.
- Ketersediaan GPU (opsional) untuk fine-tuning IndoBERT; alternatif: Google Colab.
- Layanan hosting untuk deployment.

### 22.3 Pertanyaan Terbuka

| # | Pertanyaan | Pemilik | Status |
|---|---|---|---|
| Q1 | LLM yang dipakai: API eksternal atau model lokal? | Tim | Terbuka |
| Q2 | Kategori awal: hanya minuman, atau minuman + camilan sejak awal? | Tim/Dosen | Terbuka |
| Q3 | Dokumen pedoman spesifik mana yang dimasukkan ke korpus (daftar final)? | Tim | Terbuka |
| Q4 | Basis data produk alternatif: hanya dari Open Food Facts atau juga dari hasil scan pengguna? | Tim | Terbuka |
| Q5 | Apakah perlu mode tamu tanpa registrasi? | Tim/Dosen | Terbuka |
| Q6 | Kebijakan retensi foto (berapa hari)? | Tim | Terbuka |
| Q7 | Platform hosting untuk deployment? | Tim | Terbuka |

---

## 23. Luaran dan Kriteria Penerimaan

### 23.1 Luaran

| # | Luaran | Kriteria Penerimaan |
|---|---|---|
| 1 | Aplikasi web CekLabel ter-deploy | Dapat diakses publik; alur utama (profil → scan → hasil → alternatif → chat) berjalan end-to-end |
| 2 | Model NER dan pipeline OCR + evaluasi | Kode, bobot/artefak, dan laporan CER/WER serta F1 per entitas tersedia |
| 3 | Basis pengetahuan RAG + pengujian | Korpus terindeks dengan metadata versi; laporan 30-50 pertanyaan uji; penolakan berfungsi |
| 4 | Dashboard visualisasi dan clustering | UMAP, radar chart, distribusi gula, riwayat, dan halaman evaluasi berfungsi |
| 5 | Laporan, dokumentasi, demo | Laporan akhir, README/dokumentasi API, video demo |

### 23.2 Definition of Done (per fitur)
- Requirement terkait terpenuhi dan terdemonstrasi.
- Pengujian unit/integrasi lulus.
- Kode ditinjau (code review) dan digabung ke branch utama.
- Dokumentasi diperbarui.
- Disclaimer dan penanganan error tampil sesuai desain.

### 23.3 Matriks Keterlacakan Ringkas

| Masalah | Tujuan | Requirement Kunci | Metrik |
|---|---|---|---|
| P1 | G1 | FR-010 s.d. FR-015, FR-020 | CER/WER, waktu proses |
| P2 | G2 | FR-021, FR-022, FR-025 | F1 NER |
| P3 | G3, G4 | FR-030 s.d. FR-035 | Kewajaran rekomendasi, silhouette |
| P4 | G5 | FR-040 s.d. FR-046 | % jawaban sesuai sumber |
| (semua) | G6, G7 | FR-050 s.d. FR-054, NFR | Dampak waktu pemahaman label |

---

## 24. Lampiran

### Lampiran A: Contoh Skema JSON Ekstraksi

```json
{
  "product_name": "string | null",
  "category": "minuman | camilan | lainnya",
  "serving": { "size": 250, "unit": "ml", "servings_per_pack": 1 },
  "ingredients": [
    {
      "raw": "string (teks asli di label)",
      "canonical": "string (nama baku)",
      "group": "bahan_utama | gula | pemanis | pengawet | pewarna | pengental | perisa | alergen | lain",
      "verified": true
    }
  ],
  "allergen_statements": [
    { "type": "mengandung | dapat_mengandung", "allergen": "susu" }
  ],
  "nutrition_per_serving": {
    "energy_kcal": null, "fat_g": null, "sat_fat_g": null, "protein_g": null,
    "carbs_g": null, "sugar_g": null, "sodium_mg": null, "fiber_g": null
  },
  "ocr_confidence": 0.0,
  "warnings": ["string"]
}
```

### Lampiran B: Contoh Kerangka Kode Flask (App Factory)

```python
# app/__init__.py
from flask import Flask
from .config import config_by_name
from .extensions import db, migrate, login_manager, csrf

def create_app(env="development"):
    app = Flask(__name__)
    app.config.from_object(config_by_name[env])

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    from .blueprints.auth import bp as auth_bp
    from .blueprints.scan import bp as scan_bp
    from .blueprints.chat import bp as chat_bp
    from .blueprints.dashboard import bp as dash_bp
    from .blueprints.api import bp as api_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(scan_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(dash_bp)
    app.register_blueprint(api_bp, url_prefix="/api/v1")
    return app
```

### Lampiran C: Daftar Awal Kelompok Bahan untuk Kamus (contoh, perlu dilengkapi)

| Kelompok | Contoh |
|---|---|
| Gula tersembunyi | sukrosa, glukosa, fruktosa, sirup fruktosa, sirup jagung fruktosa tinggi, maltodekstrin, dekstrosa, maltosa, gula invert, molase, madu, sari buah pekat |
| Pemanis buatan | aspartam, sukralosa, asesulfam-K, siklamat, sakarin |
| Pengawet | natrium benzoat, kalium sorbat, asam sorbat, natrium nitrit |
| Pewarna | tartrazin, karmoisin, kuning FCF, pewarna karamel |
| Alergen umum | kacang tanah, kedelai, susu/laktosa/kasein, telur, gandum/gluten, ikan, krustasea, kacang pohon, wijen |

> Daftar ini adalah contoh awal; verifikasi dan lengkapi dengan sumber resmi (BPOM, Kemenkes) sebelum dipakai sebagai acuan skor.

### Lampiran D: Glosarium

| Istilah | Arti |
|---|---|
| OCR | Optical Character Recognition, pengenalan teks pada gambar |
| NER | Named Entity Recognition, pengenalan entitas bernama (di sini: jenis bahan) |
| RAG | Retrieval-Augmented Generation, jawaban LLM yang didasarkan pada dokumen terambil |
| CER/WER | Character/Word Error Rate |
| UMAP | Teknik reduksi dimensi untuk visualisasi |
| HDBSCAN | Algoritma clustering berbasis kepadatan |
| BM25 | Algoritma pencarian berbasis kata kunci |
| Silhouette score | Ukuran kualitas pemisahan klaster |
| MoSCoW | Skema prioritas: Must, Should, Could, Won't |

### Lampiran E: Riwayat Revisi

| Versi | Tanggal | Perubahan |
|---|---|---|
| 1.0 (Draft) | 22 Nov 2026 | Draf awal PRD berdasarkan dokumen ide proyek |

---

*Dokumen ini adalah draf untuk keperluan akademik. Seluruh target metrik, ambang batas gizi, dan daftar dokumen sumber perlu diverifikasi dan disesuaikan oleh tim sebelum implementasi.*
