"""
app/services/ocr_service.py
----------------------------
Layanan OCR untuk membaca teks dari gambar label makanan kemasan.

Pipeline preprocessing:
  1. Resize agar lebar minimal 1024px (memperbesar detail teks kecil)
  2. Konversi ke grayscale
  3. CLAHE  – penyetaraan histogram adaptif (kontra lokal)
  4. Gaussian denoise – mengurangi noise kamera / scan
  5. Deskew – mengoreksi kemiringan halaman
  6. Adaptive binarization (Otsu / adaptive threshold) – kontras biner
  7. Morphological dilation – menebalkan goresan teks tipis

Ekstraksi teks dilakukan dengan EasyOCR (multi-bahasa: id + en).
Teks mentah disatukan menjadi satu string; confidence rata-rata dihitung
dan dikembalikan bersama bounding box setiap token.
"""

from __future__ import annotations

import logging
import math
import os
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Lazy-load EasyOCR agar tidak memperlambat startup Flask
# ---------------------------------------------------------------------------
_easyocr_reader = None


def _get_reader(languages: list[str] | None = None):
    """Mengembalikan instance EasyOCR Reader (singleton per proses)."""
    global _easyocr_reader
    if _easyocr_reader is None:
        try:
            import easyocr  # noqa: PLC0415

            langs = languages or ["id", "en"]
            gpu = os.environ.get("EASYOCR_GPU", "false").lower() == "true"
            logger.info("Memuat EasyOCR model (gpu=%s, lang=%s)…", gpu, langs)
            _easyocr_reader = easyocr.Reader(langs, gpu=gpu)
            logger.info("EasyOCR berhasil dimuat.")
        except ImportError as exc:
            logger.error("EasyOCR tidak terinstal: %s", exc)
            raise RuntimeError(
                "EasyOCR tidak tersedia. Jalankan: pip install easyocr"
            ) from exc
    return _easyocr_reader


# ---------------------------------------------------------------------------
# Data-class hasil OCR
# ---------------------------------------------------------------------------


@dataclass
class OCRToken:
    """Satu token (kotak teks) hasil EasyOCR."""

    text: str
    confidence: float
    bbox: list  # [[x1,y1],[x2,y1],[x2,y2],[x1,y2]]


@dataclass
class OCRResult:
    """Kumpulan hasil dari satu gambar."""

    raw_text: str                        # seluruh teks dirangkai jadi satu
    corrected_text: str                  # sama dengan raw_text (koreksi dipisah)
    tokens: List[OCRToken] = field(default_factory=list)
    confidence: float = 0.0             # rata-rata confidence semua token
    preprocessing_steps: List[str] = field(default_factory=list)
    duration_seconds: float = 0.0
    error: Optional[str] = None

    @property
    def text(self) -> str:
        """Alias untuk ``raw_text`` (dipakai pipeline & API)."""
        return self.raw_text

    def to_dict(self) -> dict:
        return {
            "text": self.raw_text,
            "raw_text": self.raw_text,
            "confidence": round(self.confidence, 4),
            "tokens": [
                {"text": token.text, "confidence": token.confidence, "bbox": token.bbox}
                for token in self.tokens
            ],
            "preprocessing_steps": self.preprocessing_steps,
            "duration_seconds": round(self.duration_seconds, 3),
            "error": self.error,
        }


# ---------------------------------------------------------------------------
# Fungsi-fungsi preprocessing OpenCV
# ---------------------------------------------------------------------------


def _resize_if_small(img: np.ndarray, min_width: int = 1024) -> Tuple[np.ndarray, str]:
    """
    Perbesar gambar jika lebar < min_width agar teks kecil lebih mudah dibaca.
    Mempertahankan aspek rasio.
    """
    h, w = img.shape[:2]
    if w < min_width:
        scale = min_width / w
        new_w = int(w * scale)
        new_h = int(h * scale)
        img = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_CUBIC)
        return img, f"resize {w}x{h}→{new_w}x{new_h}"
    return img, f"ukuran asli {w}x{h}"


def _to_grayscale(img: np.ndarray) -> Tuple[np.ndarray, str]:
    """Konversi BGR ke grayscale. Jika sudah grayscale, langsung kembalikan."""
    if len(img.shape) == 3 and img.shape[2] == 3:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        return gray, "grayscale"
    if len(img.shape) == 3 and img.shape[2] == 4:
        gray = cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)
        return gray, "grayscale (BGRA)"
    return img, "sudah grayscale"


def _apply_clahe(gray: np.ndarray, clip_limit: float = 2.0, tile_grid: int = 8) -> Tuple[np.ndarray, str]:
    """
    CLAHE (Contrast Limited Adaptive Histogram Equalization).
    Meningkatkan kontras lokal sehingga teks di area gelap/terang menjadi lebih jelas.
    """
    clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=(tile_grid, tile_grid))
    enhanced = clahe.apply(gray)
    return enhanced, f"CLAHE clip={clip_limit} tile={tile_grid}"


def _denoise(gray: np.ndarray) -> Tuple[np.ndarray, str]:
    """
    Gaussian blur ringan untuk mengurangi noise sensor kamera.
    Kernel 3×3 menjaga ketajaman tepi huruf.
    """
    denoised = cv2.GaussianBlur(gray, (3, 3), 0)
    return denoised, "gaussian denoise (3×3)"


def _deskew(gray: np.ndarray, max_angle_deg: float = 10.0) -> Tuple[np.ndarray, str]:
    """
    Mengoreksi kemiringan dokumen menggunakan Hough Line Transform.

    Langkah:
      1. Binarisasi cepat untuk menemukan tepi
      2. HoughLinesP untuk mendapatkan garis dominan
      3. Hitung sudut median garis-garis tersebut
      4. Rotasi gambar agar tegak lurus

    Hanya koreksi sudut antara -max_angle_deg dan +max_angle_deg
    untuk menghindari rotasi palsu pada gambar condong.
    """
    # Ambang biner cepat
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    # Canny edge detection
    edges = cv2.Canny(binary, 50, 150, apertureSize=3)

    lines = cv2.HoughLinesP(
        edges,
        rho=1,
        theta=np.pi / 180,
        threshold=80,
        minLineLength=gray.shape[1] // 4,
        maxLineGap=20,
    )

    if lines is None:
        return gray, "deskew skip (tidak ada garis)"

    angles = []
    for line in lines:
        x1, y1, x2, y2 = line[0]
        if x2 - x1 == 0:
            continue
        angle = math.degrees(math.atan2(y2 - y1, x2 - x1))
        # Normalisasi ke [-90, 90]
        while angle < -90:
            angle += 180
        while angle > 90:
            angle -= 180
        if abs(angle) < max_angle_deg:
            angles.append(angle)

    if not angles:
        return gray, "deskew skip (sudut di luar batas)"

    median_angle = float(np.median(angles))
    if abs(median_angle) < 0.3:
        return gray, f"deskew skip (sudut={median_angle:.2f}° terlalu kecil)"

    h, w = gray.shape
    center = (w // 2, h // 2)
    M = cv2.getRotationMatrix2D(center, median_angle, 1.0)
    rotated = cv2.warpAffine(
        gray, M, (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    return rotated, f"deskew sudut={median_angle:.2f}°"


def _binarize(gray: np.ndarray, method: str = "adaptive") -> Tuple[np.ndarray, str]:
    """
    Binarisasi gambar untuk memaksimalkan kontras teks-latar.

    method='adaptive'  → cv2.adaptiveThreshold (terbaik untuk pencahayaan tidak rata)
    method='otsu'      → cv2.threshold + OTSU
    method='combined'  → Otsu lalu adaptive digabungkan dengan bitwise_and
    """
    if method == "otsu":
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        return binary, "binarize Otsu"

    if method == "adaptive":
        binary = cv2.adaptiveThreshold(
            gray, 255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            blockSize=11,
            C=2,
        )
        return binary, "binarize adaptive Gaussian"

    # combined: irisan Otsu dan adaptive
    _, otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    adaptive = cv2.adaptiveThreshold(
        gray, 255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        blockSize=11,
        C=2,
    )
    binary = cv2.bitwise_and(otsu, adaptive)
    return binary, "binarize combined (Otsu & adaptive)"


def _dilate(binary: np.ndarray, iterations: int = 1) -> Tuple[np.ndarray, str]:
    """
    Morphological dilation untuk menebalkan stroke tipis.
    Membantu EasyOCR mengenali huruf yang tipis atau terpotong.
    """
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
    dilated = cv2.dilate(binary, kernel, iterations=iterations)
    return dilated, f"dilate iter={iterations}"


# ---------------------------------------------------------------------------
# Preprocessing pipeline utama
# ---------------------------------------------------------------------------


def preprocess_image(
    img: np.ndarray,
    binarize_method: str = "adaptive",
    enable_deskew: bool = True,
    enable_dilate: bool = False,
) -> Tuple[np.ndarray, List[str]]:
    """
    Menjalankan seluruh pipeline preprocessing secara berurutan.

    Returns:
        processed_img: ndarray gambar hasil preprocessing (grayscale)
        steps: daftar string deskripsi langkah yang dilakukan
    """
    steps: List[str] = []

    img, step = _resize_if_small(img)
    steps.append(step)

    img, step = _to_grayscale(img)
    steps.append(step)

    img, step = _apply_clahe(img)
    steps.append(step)

    img, step = _denoise(img)
    steps.append(step)

    if enable_deskew:
        img, step = _deskew(img)
        steps.append(step)

    img, step = _binarize(img, method=binarize_method)
    steps.append(step)

    if enable_dilate:
        img, step = _dilate(img)
        steps.append(step)

    return img, steps


# ---------------------------------------------------------------------------
# Fungsi-fungsi input (dari file path / bytes / numpy array)
# ---------------------------------------------------------------------------


def load_image_from_path(path: str | Path) -> np.ndarray:
    """Baca gambar dari file path, kembalikan numpy array BGR."""
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"Tidak bisa membaca gambar dari: {path}")
    return img


def load_image_from_bytes(data: bytes) -> np.ndarray:
    """Dekode gambar dari bytes mentah (misal: request.files)."""
    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Tidak bisa mendekode bytes sebagai gambar")
    return img


# ---------------------------------------------------------------------------
# Fungsi utama OCR
# ---------------------------------------------------------------------------


def _run_easyocr(processed_img: np.ndarray) -> Tuple[List[OCRToken], float]:
    """
    Jalankan EasyOCR pada gambar yang sudah diproses.

    EasyOCR menerima:
    - path file  (str)
    - numpy array BGR atau grayscale

    Returns:
        tokens: daftar OCRToken
        avg_confidence: rata-rata confidence (0–1)
    """
    reader = _get_reader()

    # EasyOCR readtext: detail=1 → list of [bbox, text, prob]
    raw_results = reader.readtext(
        processed_img,
        detail=1,
        paragraph=False,
        batch_size=4,
        min_size=10,
        contrast_ths=0.1,
        adjust_contrast=0.5,
        text_threshold=0.5,
        low_text=0.3,
        link_threshold=0.3,
    )

    tokens: List[OCRToken] = []
    confidences: List[float] = []

    for item in raw_results:
        bbox, text, prob = item
        text = text.strip()
        if not text:
            continue
        tokens.append(OCRToken(text=text, confidence=float(prob), bbox=bbox))
        confidences.append(float(prob))

    avg_confidence = float(np.mean(confidences)) if confidences else 0.0
    return tokens, avg_confidence


def _assemble_text(tokens: List[OCRToken]) -> str:
    """
    Susun semua token menjadi teks yang bisa dibaca.

    Strategi sederhana: urutkan token berdasarkan koordinat Y lalu X
    (atas-ke-bawah, kiri-ke-kanan), pisahkan baris dengan newline
    jika jarak Y antar token cukup besar.
    """
    if not tokens:
        return ""

    # Ambil koordinat centroid setiap bbox
    def centroid(bbox):
        xs = [pt[0] for pt in bbox]
        ys = [pt[1] for pt in bbox]
        return sum(xs) / 4, sum(ys) / 4

    sorted_tokens = sorted(tokens, key=lambda t: (centroid(t.bbox)[1], centroid(t.bbox)[0]))

    if not sorted_tokens:
        return ""

    lines: List[List[OCRToken]] = []
    current_line: List[OCRToken] = [sorted_tokens[0]]
    _, prev_y = centroid(sorted_tokens[0].bbox)

    # Ambil tinggi rata-rata token untuk menentukan threshold baris baru
    avg_height = 20  # fallback
    heights = []
    for t in sorted_tokens:
        ys = [pt[1] for pt in t.bbox]
        heights.append(max(ys) - min(ys))
    if heights:
        avg_height = max(10, float(np.median(heights)))

    for token in sorted_tokens[1:]:
        _, cy = centroid(token.bbox)
        if abs(cy - prev_y) > avg_height * 0.6:
            lines.append(current_line)
            current_line = [token]
        else:
            current_line.append(token)
        prev_y = cy

    if current_line:
        lines.append(current_line)

    text_lines = []
    for line_tokens in lines:
        # Urutkan dalam satu baris berdasarkan X
        line_tokens.sort(key=lambda t: centroid(t.bbox)[0])
        text_lines.append(" ".join(t.text for t in line_tokens))

    return "\n".join(text_lines)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def run_ocr_from_path(
    file_path: str | Path,
    binarize_method: str = "adaptive",
    enable_deskew: bool = True,
    enable_dilate: bool = False,
) -> OCRResult:
    """
    Jalankan OCR lengkap dari file path.

    Args:
        file_path: lokasi file gambar (jpg/png/bmp/webp)
        binarize_method: 'adaptive' | 'otsu' | 'combined'
        enable_deskew: aktifkan koreksi kemiringan
        enable_dilate: aktifkan penebalan stroke

    Returns:
        OCRResult dengan raw_text, confidence, dan metadata preprocessing
    """
    t0 = time.monotonic()
    try:
        img = load_image_from_path(file_path)
        return _process_image_array(img, binarize_method, enable_deskew, enable_dilate, t0)
    except Exception as exc:
        logger.exception("OCR gagal untuk file %s", file_path)
        return OCRResult(
            raw_text="",
            corrected_text="",
            error=str(exc),
            duration_seconds=time.monotonic() - t0,
        )


def run_ocr_from_bytes(
    image_bytes: bytes,
    binarize_method: str = "adaptive",
    enable_deskew: bool = True,
    enable_dilate: bool = False,
) -> OCRResult:
    """
    Jalankan OCR lengkap dari bytes gambar (cocok untuk request.files.read()).

    Returns:
        OCRResult
    """
    t0 = time.monotonic()
    try:
        img = load_image_from_bytes(image_bytes)
        return _process_image_array(img, binarize_method, enable_deskew, enable_dilate, t0)
    except Exception as exc:
        logger.exception("OCR gagal dari bytes")
        return OCRResult(
            raw_text="",
            corrected_text="",
            error=str(exc),
            duration_seconds=time.monotonic() - t0,
        )


def run_ocr_from_array(
    img: np.ndarray,
    binarize_method: str = "adaptive",
    enable_deskew: bool = True,
    enable_dilate: bool = False,
) -> OCRResult:
    """
    Jalankan OCR dari numpy array BGR.

    Returns:
        OCRResult
    """
    t0 = time.monotonic()
    try:
        return _process_image_array(img, binarize_method, enable_deskew, enable_dilate, t0)
    except Exception as exc:
        logger.exception("OCR gagal dari array")
        return OCRResult(
            raw_text="",
            corrected_text="",
            error=str(exc),
            duration_seconds=time.monotonic() - t0,
        )


def _process_image_array(
    img: np.ndarray,
    binarize_method: str,
    enable_deskew: bool,
    enable_dilate: bool,
    t0: float,
) -> OCRResult:
    """
    Fungsi internal: preprocessing + OCR + assembling teks.
    Dipanggil oleh semua fungsi run_ocr_from_*.
    """
    # Simpan salinan BGR asli sebelum preprocessing
    original_bgr = img.copy()

    # --- Preprocessing ---
    processed, steps = preprocess_image(
        img,
        binarize_method=binarize_method,
        enable_deskew=enable_deskew,
        enable_dilate=enable_dilate,
    )
    logger.debug("Preprocessing selesai: %s", " → ".join(steps))

    # --- OCR ---
    tokens, avg_conf = _run_easyocr(processed)
    logger.info(
        "EasyOCR: %d token, confidence=%.3f",
        len(tokens),
        avg_conf,
    )

    # --- Fallback: jika confidence rendah, coba ulang dengan gambar asli ---
    if avg_conf < 0.4 and len(tokens) < 5:
        logger.warning(
            "Confidence OCR rendah (%.3f), mencoba ulang dengan preprocessing berbeda…",
            avg_conf,
        )
        processed_alt, steps_alt = preprocess_image(
            original_bgr,
            binarize_method="otsu" if binarize_method != "otsu" else "adaptive",
            enable_deskew=False,
            enable_dilate=True,
        )
        tokens_alt, avg_conf_alt = _run_easyocr(processed_alt)
        if avg_conf_alt > avg_conf:
            tokens = tokens_alt
            avg_conf = avg_conf_alt
            steps = steps + ["[fallback] " + s for s in steps_alt]
            logger.info("Fallback OCR lebih baik: confidence=%.3f", avg_conf_alt)

    raw_text = _assemble_text(tokens)

    return OCRResult(
        raw_text=raw_text,
        corrected_text=raw_text,  # koreksi ejaan dilakukan di tahap lain jika perlu
        tokens=tokens,
        confidence=avg_conf,
        preprocessing_steps=steps,
        duration_seconds=time.monotonic() - t0,
    )


# ---------------------------------------------------------------------------
# Utilitas: simpan gambar debug
# ---------------------------------------------------------------------------


def save_debug_image(processed: np.ndarray, prefix: str = "debug") -> str:
    """
    Simpan gambar hasil preprocessing ke temp file untuk keperluan debug/inspeksi.

    Returns:
        path file yang disimpan
    """
    fd, path = tempfile.mkstemp(prefix=f"{prefix}_", suffix=".png")
    os.close(fd)
    cv2.imwrite(path, processed)
    logger.debug("Debug image disimpan: %s", path)
    return path


# ---------------------------------------------------------------------------
# Heuristik: apakah OCR text ini berisi informasi label makanan?
# ---------------------------------------------------------------------------

_LABEL_KEYWORDS = {
    # Indonesia
    "komposisi", "bahan", "kandungan", "informasi nilai gizi",
    "nilai gizi", "takaran saji", "energi", "lemak", "protein",
    "karbohidrat", "gula", "natrium", "serat", "bpom", "halal",
    "expired", "kadaluarsa", "baik digunakan", "berat bersih",
    "netto", "diproduksi", "distributor",
    # English (sering muncul di produk impor)
    "nutrition facts", "serving size", "calories", "total fat",
    "sodium", "carbohydrate", "sugars", "protein", "ingredients",
    "contains", "allergen",
}


def is_food_label_text(text: str, min_matches: int = 2) -> bool:
    """
    Heuristik cepat: apakah teks hasil OCR kemungkinan berasal dari label makanan?

    Args:
        text: teks OCR gabungan
        min_matches: jumlah minimum kata kunci yang harus ditemukan

    Returns:
        True jika teks kemungkinan merupakan label makanan
    """
    lower = text.lower()
    matches = sum(1 for kw in _LABEL_KEYWORDS if kw in lower)
    return matches >= min_matches
