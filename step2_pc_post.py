import re
import os
import random
import time
import config
from blogger_poster import post_to_blogger
from history_db import is_already_posted, mark_as_processed
from queue_manager import load_queue, save_queue
from scraper import download_queued_image, ensure_webp_under_100kb



def check_ready_to_post(formatted: dict, local_img: str | None) -> tuple[bool, str]:
    """Mengecek apakah artikel benar-benar siap tayang (judul, isi penuh >=3 paragraf & >=450 char, sumber, dan foto <100KB)."""
    judul = (formatted.get("judul") or "").strip()
    if len(judul) < 15:
        return False, f"Judul terlalu pendek ({len(judul)} char)"

    konten = formatted.get("konten_html") or ""
    if "LIPUTAN KABAR KOTA" not in konten:
        return False, "Format pembuka LIPUTAN KABAR KOTA tidak ditemukan"
    if "<b>Sumber:</b>" not in konten:
        return False, "Baris Sumber resmi tidak ditemukan"

    p_count = konten.lower().count("<p>")
    plain_text = re.sub(r"<[^>]+>", " ", konten)
    plain_text = re.sub(r"\s+", " ", plain_text).strip()
    if p_count < 3 or len(plain_text) < 450:
        return False, f"Isi berita terlalu pendek/terpotong ({p_count} paragraf, {len(plain_text)} karakter)"

    if not local_img or not os.path.exists(local_img):
        return False, "Foto berita tidak tersedia"
    fsize = os.path.getsize(local_img)
    if fsize < 2048 or fsize > 100 * 1024:
        return False, f"Ukuran foto tidak memenuhi syarat ({fsize // 1024} KB)"

    if not formatted.get("label"):
        return False, "Label kategori kosong"

    return True, "OK"


def run_pc_poster():
    queue = load_queue()
    if not queue:
        print("[PC-POSTER] Antrean queue.json kosong.")
        return

    batch = queue[: config.MAX_POSTS_PER_RUN]
    remaining = queue[config.MAX_POSTS_PER_RUN :]
    print(f"[PC-POSTER] Memproses {len(batch)} dari {len(queue)} berita di antrean...")

    failed_items = []

    for idx, item in enumerate(batch, start=1):
        formatted = dict(item["formatted"])
        orig_chk = item.get("original_title", formatted.get("judul", ""))
        if is_already_posted(item["source_url"], orig_chk):
            print(f"[SKIP-DUP] Sudah pernah diposting sebelumnya: {orig_chk}")
            continue
        orig_t = (item.get("original_title") or "").strip()
        if orig_t and orig_t.startswith(formatted.get("judul", "")) and len(formatted.get("judul", "")) < len(orig_t):
            formatted["judul"] = orig_t
        # Bersihkan sisa paragraf footer/disclaimer jika item sudah lama ada di queue.json
        konten = formatted.get("konten_html", "")
        konten = re.sub(r"<p>\s*Daftar Aplikasi Layanan\s*</p>\s*", "", konten, flags=re.IGNORECASE)
        konten = re.sub(r"<p>\s*Disclaimer:[^<]*Google Translate[^<]*</p>\s*", "", konten, flags=re.IGNORECASE)
        konten = re.sub(r"<p>[^<]*Bidang KPM\s*</p>\s*", "", konten, flags=re.IGNORECASE)
        konten = re.sub(r"<p>[^<]*Scan dengan kamera HP[^<]*</p>\s*", "", konten, flags=re.IGNORECASE)
        formatted["konten_html"] = konten
        source_url = item["source_url"]
        print(f"\n[{idx}/{len(batch)}] Memposting: {formatted['judul']}")

        rel_img = item.get("queued_image_relpath")
        local_img = os.path.join(config.BASE_DIR, rel_img) if rel_img else None
        if (not local_img or not os.path.exists(local_img)) and item.get("image_url"):
            rel_img = download_queued_image(item["image_url"], referer=source_url)
            local_img = os.path.join(config.BASE_DIR, rel_img) if rel_img else None

        if local_img and os.path.exists(local_img):
            local_img = ensure_webp_under_100kb(local_img)
            print(f"[FOTO] Siap diunggah: {local_img} ({os.path.getsize(local_img) // 1024} KB)")
        else:
            print(f"[WARN] Artikel ini tidak memiliki file foto lokal (image_url={item.get('image_url')})")

        siap, alasan = check_ready_to_post(formatted, local_img)
        if not siap:
            print(f"[BELUM SIAP - TIDAK DIPOSTING] {formatted.get('judul', '-')}: {alasan}")
            mark_as_processed(
                url=source_url,
                title=orig_chk,
                source_name=item.get("source_name", ""),
                published_date=item.get("published_date", ""),
                blogger_status="SKIPPED_INCOMPLETE",
            )
            continue

        try:
            status = post_to_blogger(formatted, local_img)
            mark_as_processed(
                url=source_url,
                title=item.get("original_title", formatted["judul"]),
                source_name=item.get("source_name", ""),
                published_date=item.get("published_date", ""),
                blogger_status=status,
            )
            print(f"[SUKSES] Masuk Blogger ({status}): {formatted['judul']}")
            # Hapus file gambar sementara setelah sukses diunggah ke Blogger
            if local_img and os.path.exists(local_img):
                try:
                    os.remove(local_img)
                except OSError:
                    pass
        except Exception as e:
            print(f"[ERROR] Gagal posting '{formatted['judul']}': {e}")
            failed_items.append(item)

        if idx < len(batch):
            delay = random.randint(
                config.POST_DELAY_MIN_SECONDS, config.POST_DELAY_MAX_SECONDS
            )
            print(f"[JEDA] Menunggu {delay} detik sebelum posting berikutnya...")
            time.sleep(delay)

    new_queue = failed_items + remaining
    save_queue(new_queue)
    print(f"[SELESAI] Sisa antrean: {len(new_queue)}")


if __name__ == "__main__":
    run_pc_poster()
