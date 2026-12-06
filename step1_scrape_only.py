import argparse
import json
import os
import config
from history_db import is_already_processed
from queue_manager import is_in_queue
from scraper import fetch_all_sources


def _get_raw_path(group: str) -> str:
    if group == "fast":
        return os.path.join(config.BASE_DIR, "raw_fast.json")
    if group == "spa":
        return os.path.join(config.BASE_DIR, "raw_spa.json")
    return config.RAW_PATH


def _load_raw(path: str):
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_raw(path: str, items):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


def run_scrape_only(group: str = "all"):
    with open(config.SOURCES_PATH, "r", encoding="utf-8") as f:
        sources = json.load(f)

    raw_path = _get_raw_path(group)
    raw_list = _load_raw(raw_path)
    raw_urls = {x.get("url") for x in raw_list}

    articles = fetch_all_sources(sources, group=group)
    added = 0

    for art in articles:
        if (
            is_already_processed(art.url, art.title)
            or is_in_queue(art.url)
            or art.url in raw_urls
        ):
            continue

        raw_list.append(
            {
                "title": art.title,
                "url": art.url,
                "published_date": art.published_date.isoformat(),
                "body_text": art.body_text,
                "image_url": art.image_url,
                "queued_image_relpath": art.queued_image_relpath,
                "source_name": art.source_name,
                "city_byline": art.city_byline,
                "default_labels": art.default_labels,
            }
        )
        raw_urls.add(art.url)
        added += 1
        print(f"[RAW+:{group}] {art.title} ({art.published_date})")

    _save_raw(raw_path, raw_list)
    print(f"[SCRAPE {group.upper()} SELESAI] Baru: {added} | Total di {os.path.basename(raw_path)}: {len(raw_list)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--group", choices=["all", "fast", "spa"], default="all")
    args = parser.parse_args()
    run_scrape_only(group=args.group)
