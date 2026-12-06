import html as html_lib
import json
import re
from typing import Dict, List
import requests
import config
from scraper import NewsArticle


SYSTEM_PROMPT = """Anda adalah editor berita media online Liputan Kabar Kota (liputankabarkota.com).
Tugas Anda HANYA membuat:
1. Judul faktual (berdasarkan Judul Asli, jangan mengarang fakta), Slug, Deskripsi Penelusuran, dan Kategori/Label.
2. Paragraf PERTAMA saja ("lead_paragraf_1") bergaya jurnalistik 5W+1H tanpa mengubah fakta.
3. 1-2 subjudul <h2> yang informatif.
4. Metadata foto (alt, title, caption dengan "Sumber Foto: {SOURCE_NAME}").

JANGAN menulis ulang paragraf ke-2 dan seterusnya.

ATURAN LEAD PARAGRAF PERTAMA ("lead_paragraf_1"):
- Buka langsung dengan inti berita + 5W+1H dalam 2 kalimat mengalir, TANPA kalimat klise "Pada hari..., tanggal..., bertempat di..." dan TANPA kata "Laporan ini menyampaikan..." atau "Artikel ini membahas...".
- Hapus dateline sumber seperti "Humaspolri.go.id - ACEH TIMUR -" atau "[5 Desember 2026]".
- Isi "kota" HANYA dengan nama kota/kabupaten lokasi kejadian huruf kapital (contoh: "ACEH TIMUR", "BANDUNG", "JAKARTA", "SOLO").

KELUARAN WAJIB JSON VALID:
{{
  "judul": "Judul berita faktual dan utuh tanpa terpotong (maks 110 karakter)",
  "slug": "slug-url-huruf-kecil-tanpa-tanda-baca",
  "deskripsi_penelusuran": "Ringkasan 5W+1H faktual untuk SEO (maks 150 karakter)",
  "kota": "NAMA KOTA",
  "label": ["Label1", "Label2", "Label3"],
  "lead_paragraf_1": "Teks paragraf pertama (2 kalimat mengalir, tanpa tag <p> dan tanpa awalan LIPUTAN KABAR KOTA)",
  "subheadings": ["Subjudul Pertama", "Subjudul Kedua"],
  "image_alt": "Deskripsi singkat foto sesuai berita",
  "image_title": "Judul foto singkat",
  "image_caption": "Keterangan foto singkat. Sumber Foto: {SOURCE_NAME}"
}}
"""


def _extract_json(raw_text: str) -> Dict:
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```json\s*", "", cleaned)
    cleaned = re.sub(r"^```\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if not match:
            raise ValueError("Ollama tidak mengembalikan JSON valid.")
        return json.loads(match.group(0))


def _slugify(text: str) -> str:
    s = text.lower()
    s = re.sub(r"[^a-z0-9\s-]", "", s)
    s = re.sub(r"\s+", "-", s.strip())
    return re.sub(r"-+", "-", s)[:75].strip("-")


def _strip_dateline(text: str) -> str:
    return re.sub(
        r"^(?:[A-Za-z0-9._-]+\.(?:go\.id|com|id)\s*[-–:]\s*)?(?:[A-Z\s]{3,25}(?:,\s*\d{1,2}/\d{1,2})?\s*[-–:,]\s*)?",
        "",
        text.strip(),
    ).strip()


def _strip_reporter_credit(text: str) -> str:
    return re.sub(r"\s*(?:\*{0,2}\([A-Za-z0-9\s./-]{3,40}\)\.?|\*\*\([^)]+\))\s*$", "", text.strip()).strip()


def _split_for_reading(text: str) -> List[str]:
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z\"“])", text.strip())
    if len(sentences) <= 3 and len(text) <= 550:
        return [text.strip()]
    chunks = []
    for i in range(0, len(sentences), 2):
        chunks.append(" ".join(sentences[i : i + 2]).strip())
    return chunks


def _is_noise_para(p: str) -> bool:
    low = p.strip().lower()
    if re.match(r"^\d+\s+(detik|menit|jam|hari|minggu|bulan|tahun)\s+(yang\s+)?lalu$", low):
        return True
    if low in {
        "siaran pers", "berita terkait", "berita terkait siaran pers",
        "berita terbaru", "berita lainnya", "terpopuler", "selengkapnya",
        "berita", "artikel terkait",
    }:
        return True
    if re.match(r"^\d{1,2}\s+[a-z]+\s+\d{4}\s*[-–]\s*bidang\s+", low) or "bidang kpm" in low and len(low) < 80:
        return True
    if low.startswith(("berita terkait", "artikel terkait", "baca juga:", "disclaimer:", "daftar aplikasi layanan", "scan dengan kamera hp")):
        return True
    return False


def _is_bad_ai_output(text: str) -> bool:
    low = (text or "").strip().lower()
    if len(low) < 15:
        return True
    bad_phrases = (
        "laporan ini menyampaikan", "artikel ini membahas", "berikut adalah",
        "judul berita faktual", "ringkasan 5w+1h", "[", "tbd",
    )
    return any(b in low for b in bad_phrases)


def _build_liputan_html(
    body_text: str,
    kota: str,
    lead_p1: str,
    subheadings: List[str],
    source_url: str,
    source_name: str,
) -> str:
    raw_paras = [p.strip() for p in body_text.split("\n\n") if p.strip()]
    clean_paras = []
    for p in raw_paras:
        p = p.replace("—", "-").replace("–", "-")
        if not _is_noise_para(p):
            clean_paras.append(p)

    if clean_paras:
        clean_paras[-1] = _strip_reporter_credit(clean_paras[-1])

    lead_clean = re.sub(r"^<[^>]+>|</[^>]+>$", "", lead_p1).strip()
    lead_clean = re.sub(r"^LIPUTAN KABAR KOTA\s+[A-Z\s]+\s*[-–:]\s*", "", lead_clean, flags=re.IGNORECASE)
    lead_clean = _strip_dateline(lead_clean)

    # Jika lead AI ngawur/kaku, langsung fallback ke paragraf pertama asli sumber
    if _is_bad_ai_output(lead_clean) or len(lead_clean) < 40:
        lead_clean = _strip_dateline(clean_paras[0]) if clean_paras else ""

    html_parts: List[str] = [
        f"<p><b>LIPUTAN KABAR KOTA {html_lib.escape(kota)}</b> - {html_lib.escape(lead_clean)}</p>"
    ]

    rest_paras = clean_paras[1:] if len(clean_paras) > 1 else []
    h2_1_at = max(1, len(rest_paras) // 3)
    h2_2_at = max(3, (2 * len(rest_paras)) // 3)

    for idx, p in enumerate(rest_paras):
        if idx == h2_1_at and len(subheadings) >= 1 and len(rest_paras) >= 3:
            html_parts.append(f"<h2>{html_lib.escape(subheadings[0])}</h2>")
        elif idx == h2_2_at and len(subheadings) >= 2 and len(rest_paras) >= 6:
            html_parts.append(f"<h2>{html_lib.escape(subheadings[1])}</h2>")

        stripped = _strip_reporter_credit(_strip_dateline(p.strip()) if idx == 0 else p.strip())
        is_quote_para = stripped.startswith(('"', "“")) and len(stripped) <= 420
        if is_quote_para:
            html_parts.append(f"<blockquote>{html_lib.escape(stripped)}</blockquote>")
        else:
            for ch in _split_for_reading(stripped):
                html_parts.append(f"<p>{html_lib.escape(ch)}</p>")

    html_parts.append(
        f'<p><b>Sumber:</b> <a href="{html_lib.escape(source_url, quote=True)}" '
        f'rel="nofollow noopener" target="_blank">{html_lib.escape(source_name)}</a></p>'
    )
    return "\n".join(html_parts)


def format_with_ollama(article: NewsArticle) -> Dict:
    sys_msg = SYSTEM_PROMPT.format(SOURCE_NAME=article.source_name)

    user_msg = (
        f"Judul Asli: {article.title}\n"
        f"Tanggal Terbit: {article.published_date.isoformat()}\n"
        f"Sumber Resmi: {article.source_name}\n"
        f"Kota Default: {article.city_byline}\n"
        f"Label Default: {', '.join(article.default_labels)}\n\n"
        f"Teks Berita:\n{article.body_text[:3500]}"
    )

    payload = {
        "model": config.OLLAMA_MODEL,
        "stream": False,
        "format": "json",
        "options": {
            "temperature": 0.1,
            "top_p": 0.9,
            "num_ctx": 4096,
            "num_predict": 600,
        },
        "messages": [
            {"role": "system", "content": sys_msg},
            {"role": "user", "content": user_msg},
        ],
    }

    resp = requests.post(config.OLLAMA_URL, json=payload, timeout=config.OLLAMA_TIMEOUT)
    if not resp.ok:
        raise RuntimeError(f"Ollama HTTP {resp.status_code}: {resp.text[:300]}")
    parsed = _extract_json(resp.json()["message"]["content"])

    for key in ("judul", "deskripsi_penelusuran", "kota", "lead_paragraf_1", "image_alt", "image_title", "image_caption"):
        if isinstance(parsed.get(key), str):
            parsed[key] = parsed[key].replace("—", "-").strip()

    # Validasi judul agar utuh (tidak pernah terpotong di tengah kata)
    judul = parsed.get("judul", "")
    if _is_bad_ai_output(judul) or len(judul) > 120:
        judul = article.title.strip()
    if len(judul) > 120:
        judul = judul[:120].rsplit(" ", 1)[0].strip()
    parsed["judul"] = judul

    if not parsed.get("slug") or len(parsed.get("slug", "")) < 5:
        parsed["slug"] = _slugify(parsed["judul"])

    kota = re.sub(r"\[.*?\]", "", parsed.get("kota") or article.city_byline).strip().upper()
    if not kota or len(kota) > 25:
        kota = article.city_byline.upper()

    if not parsed.get("label"):
        parsed["label"] = article.default_labels
    if not parsed.get("image_alt") or _is_bad_ai_output(parsed.get("image_alt", "")):
        parsed["image_alt"] = parsed["judul"]
    if not parsed.get("image_title") or _is_bad_ai_output(parsed.get("image_title", "")):
        parsed["image_title"] = parsed["judul"]

    cap = (parsed.get("image_caption") or "").strip()
    if not cap or _is_bad_ai_output(cap):
        cap = f"{parsed['judul']}. Sumber Foto: {article.source_name}"
    elif "sumber foto" not in cap.lower():
        cap = f"{cap.rstrip('.')} - Sumber Foto: {article.source_name}"
    parsed["image_caption"] = cap

    lead_p1 = (parsed.get("lead_paragraf_1") or "").strip()
    subheadings = parsed.get("subheadings") or []
    if not isinstance(subheadings, list):
        subheadings = []
    clean_subs = [str(s).strip() for s in subheadings if str(s).strip() and not _is_bad_ai_output(str(s))]

    parsed["konten_html"] = _build_liputan_html(
        article.body_text,
        kota,
        lead_p1,
        clean_subs,
        article.url,
        article.source_name,
    )
    return parsed
