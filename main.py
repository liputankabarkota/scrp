import argparse
import json
import os
import re

import config
from blogger_poster import open_login_session, post_to_blogger
from history_db import mark_as_processed
from ollama_processor import format_with_ollama
from scraper import fetch_all_sources


def load_sources():
    with open(config.SOURCES_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def run_pipeline(dry_run: bool = False):
    sources = load_sources()
    articles = fetch_all_sources(sources)

    if not articles:
        print("[INFO] Tidak ada berita baru (H-0 / H-1) yang belum diproses.")
        return

    print(f"[INFO] Memproses {len(articles)} berita baru dengan Ollama ({config.OLLAMA_MODEL})...")

    for idx, art in enumerate(articles, start=1):
        print(f"\n[{idx}/{len(articles)}] Mengolah: {art.title} ({art.published_date})")
        try:
            formatted = format_with_ollama(art)
        except Exception as e:
            print(f"[ERROR] Gagal memproses Ollama untuk '{art.title}': {e}")
            continue

        if dry_run:
            os.makedirs(config.DRY_RUN_DIR, exist_ok=True)
            safe_slug = re.sub(r"[^a-z0-9-]+", "-", formatted.get("slug", f"berita-{idx}").lower())
            out_path = os.path.join(config.DRY_RUN_DIR, f"{art.published_date}_{safe_slug}.json")
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "formatted": formatted,
                        "source_url": art.url,
                        "image_url": art.image_url,
                        "local_image_path": art.local_image_path,
                    },
                    f,
                    ensure_ascii=False,
                    indent=2,
                )
            print(f"[DRY-RUN] Hasil disimpan ke: {out_path}")
            continue

        try:
            status = post_to_blogger(formatted, art.local_image_path)
            mark_as_processed(
                url=art.url,
                title=art.title,
                source_name=art.source_name,
                published_date=art.published_date.isoformat(),
                blogger_status=status,
            )
            print(f"[SUKSES] Masuk Blogger ({status}): {formatted['judul']}")
        except Exception as e:
            print(f"[ERROR] Gagal posting ke Blogger untuk '{art.title}': {e}")


def main():
    parser = argparse.ArgumentParser(description="Auto Berita Pemerintah -> Ollama -> Blogger")
    parser.add_argument("--login", action="store_true", help="Buka Chrome untuk login Blogger pertama kali")
    parser.add_argument("--dry-run", action="store_true", help="Ambil & olah berita dengan Ollama tanpa posting ke Blogger")
    args = parser.parse_args()

    if args.login:
        open_login_session()
    else:
        run_pipeline(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
