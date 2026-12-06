import json
import os
import config
from history_db import is_already_processed, mark_as_processed
from ollama_processor import format_with_ollama
from queue_manager import enqueue_article, is_in_queue, load_queue
from scraper import fetch_all_sources


def run_fetch_and_prepare():
    with open(config.SOURCES_PATH, "r", encoding="utf-8") as f:
        sources = json.load(f)

    articles = fetch_all_sources(sources)
    added = 0

    for art in articles:
        if is_already_processed(art.url, art.title) or is_in_queue(art.url):
            continue

        print(f"[GITHUB-OLLAMA] Mengolah: {art.title} ({art.published_date})")
        try:
            formatted = format_with_ollama(art)
            item = {
                "source_url": art.url,
                "source_name": art.source_name,
                "original_title": art.title,
                "published_date": art.published_date.isoformat(),
                "image_url": art.image_url,
                "queued_image_relpath": art.queued_image_relpath,
                "formatted": formatted,
            }
            if enqueue_article(item):
                mark_as_processed(
                    url=art.url,
                    title=art.title,
                    source_name=art.source_name,
                    published_date=art.published_date.isoformat(),
                    blogger_status="QUEUED",
                )
                added += 1
                print(f"[ANTREAN+] Masuk queue.json: {formatted['judul']}")
        except Exception as e:
            print(f"[ERROR] Gagal olah Ollama '{art.title}': {e}")

    total_queue = len(load_queue())
    print(f"[RINGKASAN] Baru: {added} | Total antrean di queue.json: {total_queue}")

    gh_out = os.getenv("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as f:
            f.write(f"has_queue={'true' if total_queue > 0 else 'false'}\n")


if __name__ == "__main__":
    run_fetch_and_prepare()
