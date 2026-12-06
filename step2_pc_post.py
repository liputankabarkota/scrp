import re
import os
import random
import time
import config
from blogger_poster import post_to_blogger
from history_db import mark_as_processed
from queue_manager import load_queue, save_queue
from scraper import download_queued_image, ensure_webp_under_100kb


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
