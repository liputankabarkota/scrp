import hashlib
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, date, timedelta
from io import BytesIO
from typing import List, Optional, Tuple
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import feedparser
import requests
from bs4 import BeautifulSoup
from PIL import Image, ImageOps
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

import config
from history_db import is_already_processed

MONTHS_MAP = {
    "januari": 1, "january": 1, "jan": 1,
    "februari": 2, "february": 2, "feb": 2, "pebruari": 2,
    "maret": 3, "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "mei": 5, "may": 5,
    "juni": 6, "june": 6, "jun": 6,
    "juli": 7, "july": 7, "jul": 7,
    "agustus": 8, "august": 8, "agu": 8, "agt": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "oktober": 10, "october": 10, "okt": 10, "oct": 10,
    "november": 11, "nov": 11,
    "desember": 12, "december": 12, "des": 12, "dec": 12,
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    )
}


@dataclass
class NewsArticle:
    title: str
    url: str
    published_date: date
    body_text: str
    image_url: Optional[str]
    queued_image_relpath: Optional[str]
    source_name: str
    city_byline: str
    default_labels: List[str]


def get_allowed_dates() -> set:
    tz = ZoneInfo(config.TIMEZONE)
    today = datetime.now(tz).date()
    return {today - timedelta(days=i) for i in range(config.MAX_AGE_DAYS + 1)}


def parse_indonesian_date(text: str) -> Optional[date]:
    if not text:
        return None
    tz = ZoneInfo(config.TIMEZONE)
    today = datetime.now(tz).date()
    low = text.strip().lower()

    if any(k in low for k in ("hari ini", "baru saja", "menit yang lalu", "jam yang lalu", "hours ago", "hour ago", "minutes ago", "minute ago")):
        return today
    if "kemarin" in low or "yesterday" in low:
        return today - timedelta(days=1)

    m_days = re.search(r"(\d+)\s+(?:hari\s+yang\s+lalu|days?\s+ago)", low)
    if m_days:
        return today - timedelta(days=int(m_days.group(1)))

    m_iso = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", low)
    if m_iso:
        try:
            return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        except ValueError:
            pass

    m_dmy = re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", low)
    if m_dmy:
        try:
            return date(int(m_dmy.group(3)), int(m_dmy.group(2)), int(m_dmy.group(1)))
        except ValueError:
            pass

    m_dmy_text = re.search(r"(\d{1,2})\s+([a-z]+)\s+(\d{4})", low)
    if m_dmy_text:
        day = int(m_dmy_text.group(1))
        month = MONTHS_MAP.get(m_dmy_text.group(2))
        year = int(m_dmy_text.group(3))
        if month:
            try:
                return date(year, month, day)
            except ValueError:
                pass

    m_mdy_text = re.search(r"([a-z]+)\s+(\d{1,2}),?\s+(\d{4})", low)
    if m_mdy_text:
        month = MONTHS_MAP.get(m_mdy_text.group(1))
        day = int(m_mdy_text.group(2))
        year = int(m_mdy_text.group(3))
        if month:
            try:
                return date(year, month, day)
            except ValueError:
                pass

    return None


def _extract_published_date(soup: BeautifulSoup) -> Optional[date]:
    for meta_sel in (
        {"property": "article:published_time"},
        {"name": "pubdate"},
        {"name": "publishdate"},
        {"name": "date"},
        {"itemprop": "datePublished"},
    ):
        tag = soup.find("meta", meta_sel)
        if tag and tag.get("content"):
            d = parse_indonesian_date(tag["content"])
            if d:
                return d

    for t_tag in soup.find_all("time", limit=10):
        if t_tag.get("datetime"):
            d = parse_indonesian_date(t_tag["datetime"])
            if d:
                return d
        d = parse_indonesian_date(t_tag.get_text(" ", strip=True))
        if d:
            return d

    for script in soup.find_all("script", {"type": "application/ld+json"}, limit=5):
        txt = script.string or ""
        m = re.search(r'"datePublished"\s*:\s*"([^"]+)"', txt)
        if m:
            d = parse_indonesian_date(m.group(1))
            if d:
                return d

    for el in soup.find_all(["span", "p", "div", "small", "li"], limit=200):
        txt = el.get_text(" ", strip=True)
        if 6 <= len(txt) <= 65:
            d = parse_indonesian_date(txt)
            if d:
                return d

    return None


def _compress_image_under_100kb(raw_bytes: bytes, max_bytes: int = 98 * 1024) -> Tuple[bytes, str]:
    """Mengompres gambar menjadi .webp < 100 KB dan menolak ikon/gambar kecil (< 250x150)."""
    img = Image.open(BytesIO(raw_bytes))
    img = ImageOps.exif_transpose(img)
    if img.width < 250 or img.height < 150:
        raise ValueError(f"Resolusi gambar terlalu kecil ({img.width}x{img.height}), bukan foto berita.")

    if img.mode in ("RGBA", "LA", "P"):
        bg = Image.new("RGB", img.size, (255, 255, 255))
        if img.mode == "P":
            img = img.convert("RGBA")
        bg.paste(img, mask=img.split()[-1] if "A" in img.mode else None)
        img = bg
    elif img.mode != "RGB":
        img = img.convert("RGB")

    for max_w in (1200, 960, 760, 600):
        work = img.copy()
        if work.width > max_w:
            ratio = max_w / work.width
            work = work.resize((max_w, int(work.height * ratio)), Image.Resampling.LANCZOS)
        for q in (82, 72, 62, 52, 42, 32, 24, 18):
            buf = BytesIO()
            work.save(buf, format="WEBP", quality=q, method=6)
            data = buf.getvalue()
            if len(data) <= max_bytes:
                return data, ".webp"

    buf = BytesIO()
    work.save(buf, format="WEBP", quality=15, method=6)
    return buf.getvalue(), ".webp"


def ensure_webp_under_100kb(file_path: str, max_bytes: int = 98 * 1024) -> str:
    if not file_path or not os.path.exists(file_path):
        return file_path
    if file_path.lower().endswith(".webp") and os.path.getsize(file_path) <= max_bytes:
        return file_path
    with open(file_path, "rb") as f:
        raw = f.read()
    comp_bytes, _ = _compress_image_under_100kb(raw, max_bytes=max_bytes)
    new_path = os.path.splitext(file_path)[0] + ".webp"
    with open(new_path, "wb") as f:
        f.write(comp_bytes)
    if new_path != file_path and os.path.exists(file_path):
        try:
            os.remove(file_path)
        except OSError:
            pass
    return new_path


def download_queued_image(image_url: Optional[str], referer: Optional[str] = None) -> Optional[str]:
    if not image_url or not image_url.startswith("http"):
        return None
    os.makedirs(config.QUEUED_IMAGES_DIR, exist_ok=True)
    req_headers = dict(HEADERS)
    req_headers["Accept"] = "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"
    req_headers["Accept-Language"] = "id-ID,id;q=0.9,en;q=0.8"
    if referer:
        req_headers["Referer"] = referer
    try:
        try:
            resp = requests.get(image_url, headers=req_headers, timeout=10)
        except requests.exceptions.SSLError:
            import urllib3
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
            resp = requests.get(image_url, headers=req_headers, timeout=10, verify=False)
        resp.raise_for_status()
        compressed_bytes, ext = _compress_image_under_100kb(resp.content)
        filename = hashlib.md5(image_url.encode("utf-8")).hexdigest() + ext
        abs_path = os.path.join(config.QUEUED_IMAGES_DIR, filename)
        with open(abs_path, "wb") as f:
            f.write(compressed_bytes)
        return os.path.join("queued_images", filename).replace("\\", "/")
    except Exception as e:
        print(f"[WARN] Lewati foto {image_url}: {e}")
        return None



def download_image_via_selenium(driver, image_url: Optional[str]) -> Optional[str]:
    """Fallback unduh foto langsung dari browser Chrome aktif (lolos Cloudflare/WAF 403)."""
    if not image_url or not image_url.startswith("http"):
        return None
    os.makedirs(config.QUEUED_IMAGES_DIR, exist_ok=True)
    try:
        b64_data = driver.execute_async_script(
            """
            const url = arguments[0];
            const done = arguments[1];
            fetch(url, {credentials: 'include'})
              .then(r => r.blob())
              .then(b => {
                const reader = new FileReader();
                reader.onloadend = () => done(reader.result);
                reader.readAsDataURL(b);
              })
              .catch(() => done(null));
            """,
            image_url,
        )
        if b64_data and "," in b64_data:
            import base64
            raw_bytes = base64.b64decode(b64_data.split(",", 1)[1])
            compressed_bytes, ext = _compress_image_under_100kb(raw_bytes)
            filename = hashlib.md5(image_url.encode("utf-8")).hexdigest() + ext
            abs_path = os.path.join(config.QUEUED_IMAGES_DIR, filename)
            with open(abs_path, "wb") as f:
                f.write(compressed_bytes)
            return os.path.join("queued_images", filename).replace("\\", "/")
    except Exception as e:
        print(f"[WARN] Fallback foto Chrome gagal ({image_url}): {e}")
    return None


def _is_valid_photo_url(url: str) -> bool:
    if not url or url.startswith("data:"):
        return False
    low = url.lower()
    bad_tokens = (
        "logo", "icon", "favicon", "avatar", "placeholder", "logohumas",
        "no-image", "default", "qr", "survei", "survey", "banner", ".svg",
    )
    return not any(tok in low for tok in bad_tokens)


def _extract_image_url(soup: BeautifulSoup, base_url: str) -> Optional[str]:
    """Prioritas 1: og:image / twitter:image resmi artikel. Prioritas 2: gambar di dalam badan artikel."""
    for meta_attr in ({"property": "og:image"}, {"name": "twitter:image"}):
        tag = soup.find("meta", meta_attr)
        if tag and tag.get("content"):
            cand = urljoin(base_url, tag["content"].strip())
            if _is_valid_photo_url(cand):
                return cand

    for img in soup.select(".news-detail img, .article-content img, .entry-content img, .post-thumbnail img, article img"):
        src = (img.get("src") or img.get("data-src") or "").strip()
        if src:
            cand = urljoin(base_url, src)
            if _is_valid_photo_url(cand):
                return cand
    return None


def _is_stop_marker(text: str) -> bool:
    low = text.strip().lower()
    stop_prefixes = (
        "sebelumnya", "selanjutnya", "berita terkait", "artikel terkait",
        "alamat email anda tidak akan dipublikasikan", "tinggalkan balasan",
        "komentar", "tentang kami", "call center", "download aplikasi",
        "kontributor wilayah", "baca juga", "berita lainnya", "scan dengan kamera hp", "berita utama", "berita daerah", "accessibility tools",
    )
    return low in stop_prefixes or low.startswith(stop_prefixes)


def _is_noise_line(text: str, article_title: str = "") -> bool:
    t = text.strip()
    low = t.lower()
    if len(low) <= 5:
        return True
    if article_title and low == article_title.strip().lower():
        return True
    if re.match(r"^\d+\s+(detik|menit|jam|hari|minggu|bulan|tahun)\s+(yang\s+)?lalu$", low):
        return True
    if re.match(r"^\d{1,2}[-/]\d{1,2}[-/]\d{4}(,\s*\d{1,2}[:.]\d{2}\s*(wib|wita|wit)?)?$", low):
        return True
    if re.match(r"^(senin|selasa|rabu|kamis|jumat|sabtu|minggu)?[,\s]*\d{1,2}\s+[a-z]+\s+\d{4}(\s*[-–]\s*.*)?$", low):
        return True
    if (t.endswith("...") or t.endswith("…")) and len(t) < 85:
        return True
    if " " not in t and len(t) < 30 and not t.endswith("."):
        return True
    exact_noise = {
        "berita", "siaran pers", "terpopuler", "selengkapnya", "bagikan",
        "share", "nama *", "email *", "subscribe", "download on the",
        "app store", "get it on", "google play", "ppid@polri.go.id",
    }
    if low in exact_noise:
        return True
    if low.startswith(("hak cipta", "copyright", "share this", "bagikan:", "tag:", "tags:", "dapatkan info & event", "disclaimer:", "daftar aplikasi layanan", "scan dengan kamera hp")):
        return True
    return False


def _extract_article_body(soup: BeautifulSoup, article_title: str = "") -> str:
    container = (
        soup.select_one(".news-detail, .article-content, .content-detail, .entry-content, .post-content, article")
        or soup.find("main")
        or soup
    )

    for noise in container.select(
        "nav, footer, header, aside, form, .sidebar, .share, .social-share, "
        ".comments, #comments, .comment-respond, .related-news, .berita-terkait, "
        "[class*='related'], [class*='terkait'], [class*='comment'], [class*='footer'], script, style"
    ):
        noise.decompose()

    blocks = []
    seen = set()
    for el in container.find_all(["p", "h2", "h3", "blockquote", "li"]):
        t = el.get_text(" ", strip=True)
        if _is_stop_marker(t):
            if len(" ".join(blocks)) > 200:
                break
            continue
        if _is_noise_line(t, article_title):
            continue
        if t not in seen:
            seen.add(t)
            blocks.append(t)

    # Jika hasil terlalu sedikit (< 3 paragraf atau < 450 karakter), cari di seluruh main/body
    if len(blocks) < 3 or len("\n\n".join(blocks)) < 450:
        root = soup.find("main") or soup.body or soup
        fb_blocks = []
        fb_seen = set()
        for p_el in root.find_all("p"):
            if p_el.find_parent(["nav", "footer", "header", "aside", "form"]):
                continue
            t = p_el.get_text(" ", strip=True)
            if _is_stop_marker(t) and len(" ".join(fb_blocks)) > 300:
                break
            if len(t) > 40 and not _is_noise_line(t, article_title) and t not in fb_seen:
                fb_seen.add(t)
                fb_blocks.append(t)
        if len("\n\n".join(fb_blocks)) > len("\n\n".join(blocks)):
            blocks = fb_blocks

    if len("\n\n".join(blocks)) < 150:
        raw_text = container.get_text("\n", strip=True)
        lines = []
        for ln in raw_text.splitlines():
            ln_s = ln.strip()
            if _is_stop_marker(ln_s) and len(" ".join(lines)) > 200:
                break
            if not _is_noise_line(ln_s, article_title) and len(ln_s) > 25:
                lines.append(ln_s)
        return "\n\n".join(lines)

    return "\n\n".join(blocks)


def _is_valid_article_url(full_url: str, listing_url: str) -> bool:
    if not full_url or full_url == listing_url or "#" in full_url or full_url.startswith("javascript:"):
        return False
    low = full_url.lower().rstrip("/")
    bad_parts = ("/halaman/", "/kategori/", "/category/", "/tag/", "/tags/", "/author/", "/page/", "/search", "/all", "/artikel/artikel")
    return not any(b in low for b in bad_parts)


def _build_headless_driver() -> webdriver.Chrome:
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1366,768")
    options.add_argument(f"user-agent={HEADERS['User-Agent']}")
    return webdriver.Chrome(options=options)


def scrape_spa_kemnaker(source: dict) -> List[NewsArticle]:
    allowed_dates = get_allowed_dates()
    results: List[NewsArticle] = []
    driver = _build_headless_driver()

    try:
        driver.set_page_load_timeout(30)
        driver.get(source["url"])
        time.sleep(6)
        for close_sel in ("button[aria-label='Close']", ".modal button", "button"):
            try:
                for btn in driver.find_elements(By.CSS_SELECTOR, close_sel):
                    if btn.is_displayed() and btn.text.strip() in ("×", "X", "Tutup"):
                        btn.click()
                        break
            except Exception:
                pass
        WebDriverWait(driver, 25).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "a[href*='/news/detail/']"))
        )
        for _ in range(3):
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(1.5)

        soup = BeautifulSoup(driver.page_source, "html.parser")
        candidate_links = []
        seen_hrefs = set()
        for a in soup.select("a[href*='/news/detail/']"):
            href = (a.get("href") or "").strip()
            full_url = urljoin("https://kemnaker.go.id", href)
            if href and full_url not in seen_hrefs and full_url != source["url"]:
                seen_hrefs.add(full_url)
                candidate_links.append(full_url)

        for article_url in candidate_links[:20]:
            if is_already_processed(article_url):
                continue
            try:
                driver.get(article_url)
                time.sleep(2.5)
                art_soup = BeautifulSoup(driver.page_source, "html.parser")
                title_el = art_soup.find("h1") or art_soup.find("h2")
                title = title_el.get_text(" ", strip=True) if title_el else ""
                if not title:
                    og_t = art_soup.find("meta", {"property": "og:title"})
                    if og_t and og_t.get("content"):
                        title = og_t["content"].strip()
                if not title or is_already_processed(article_url, title):
                    continue

                pub_date = _extract_published_date(art_soup)
                if not pub_date or pub_date not in allowed_dates:
                    continue

                body_text = _extract_article_body(art_soup, title)
                if len(body_text) < 120:
                    continue

                img_url = _extract_image_url(art_soup, "https://kemnaker.go.id")
                q_img = download_queued_image(img_url, referer=article_url)
                if not q_img and img_url:
                    q_img = download_image_via_selenium(driver, img_url)
                results.append(
                    NewsArticle(
                        title=title,
                        url=article_url,
                        published_date=pub_date,
                        body_text=body_text,
                        image_url=img_url,
                        queued_image_relpath=q_img,
                        source_name=source["name"],
                        city_byline=source.get("city_byline", "JAKARTA"),
                        default_labels=source.get("default_labels", ["Nasional", "Pemerintahan"]),
                    )
                )
            except Exception as e:
                print(f"[WARN] Gagal baca Kemnaker {article_url}: {e}")
    finally:
        driver.quit()

    return results


def scrape_spa_generic(source: dict) -> List[NewsArticle]:
    allowed_dates = get_allowed_dates()
    results: List[NewsArticle] = []
    selector = source.get("link_selector", "a[href*='/news/'], a[href*='/berita/']")
    driver = _build_headless_driver()

    try:
        driver.set_page_load_timeout(30)
        driver.get(source["url"])
        time.sleep(5)
        for _ in range(3):
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(1.5)

        soup = BeautifulSoup(driver.page_source, "html.parser")
        candidate_links = []
        seen = set()
        for a in soup.select(selector):
            href = (a.get("href") or "").strip()
            if not href:
                continue
            full_url = urljoin(source["url"], href)
            if full_url not in seen and _is_valid_article_url(full_url, source["url"]):
                seen.add(full_url)
                candidate_links.append(full_url)

        for article_url in candidate_links[:20]:
            if is_already_processed(article_url):
                continue
            try:
                driver.get(article_url)
                time.sleep(2.5)
                art_soup = BeautifulSoup(driver.page_source, "html.parser")

                title_el = art_soup.find("h1") or art_soup.find("h2")
                title = title_el.get_text(" ", strip=True) if title_el else ""
                if not title:
                    og_t = art_soup.find("meta", {"property": "og:title"})
                    if og_t and og_t.get("content"):
                        title = og_t["content"].strip()
                if not title or is_already_processed(article_url, title):
                    continue

                pub_date = _extract_published_date(art_soup)
                if not pub_date or pub_date not in allowed_dates:
                    continue

                body_text = _extract_article_body(art_soup, title)
                if len(body_text) < 120:
                    continue

                img_url = _extract_image_url(art_soup, article_url)
                q_img = download_queued_image(img_url, referer=article_url)
                if not q_img and img_url:
                    q_img = download_image_via_selenium(driver, img_url)
                results.append(
                    NewsArticle(
                        title=title,
                        url=article_url,
                        published_date=pub_date,
                        body_text=body_text,
                        image_url=img_url,
                        queued_image_relpath=q_img,
                        source_name=source["name"],
                        city_byline=source.get("city_byline", "JAKARTA"),
                        default_labels=source.get("default_labels", ["Nasional", "Pemerintahan"]),
                    )
                )
            except Exception as e:
                print(f"[WARN] Gagal baca SPA {article_url}: {e}")
    finally:
        driver.quit()

    return results


def scrape_html_esdm(source: dict) -> List[NewsArticle]:
    allowed_dates = get_allowed_dates()
    oldest_allowed = min(allowed_dates)
    results: List[NewsArticle] = []
    seen_urls = set()

    for page in range(1, 4):
        page_url = source["url"] if page == 1 else f"{source['url']}?page={page}"
        try:
            resp = requests.get(page_url, headers=HEADERS, timeout=10)
            resp.raise_for_status()
        except Exception as e:
            print(f"[WARN] Gagal buka ESDM halaman {page}: {e}")
            break

        soup = BeautifulSoup(resp.text, "html.parser")
        candidate_links = []
        for a in soup.select("a[href*='/arsip-berita/']"):
            href = (a.get("href") or "").strip()
            full_url = urljoin("https://www.esdm.go.id", href)
            if full_url != source["url"] and full_url not in seen_urls:
                seen_urls.add(full_url)
                candidate_links.append(full_url)

        if not candidate_links:
            break

        stop_paging = False
        for article_url in candidate_links:
            if is_already_processed(article_url):
                continue
            try:
                art_resp = requests.get(article_url, headers=HEADERS, timeout=10)
                art_resp.raise_for_status()
                art_soup = BeautifulSoup(art_resp.text, "html.parser")

                h1 = art_soup.find("h1") or art_soup.find("h2")
                title = h1.get_text(" ", strip=True) if h1 else ""
                if not title or is_already_processed(article_url, title):
                    continue

                pub_date = _extract_published_date(art_soup)
                if not pub_date:
                    continue
                if pub_date < oldest_allowed:
                    stop_paging = True
                    continue
                if pub_date not in allowed_dates:
                    continue

                body_text = _extract_article_body(art_soup, title)
                if len(body_text) < 120:
                    continue

                img_url = _extract_image_url(art_soup, "https://www.esdm.go.id")
                q_img = download_queued_image(img_url, referer=article_url)
                results.append(
                    NewsArticle(
                        title=title,
                        url=article_url,
                        published_date=pub_date,
                        body_text=body_text,
                        image_url=img_url,
                        queued_image_relpath=q_img,
                        source_name=source["name"],
                        city_byline=source.get("city_byline", "JAKARTA"),
                        default_labels=source.get("default_labels", ["Nasional", "Pemerintahan", "Energi"]),
                    )
                )
            except Exception as e:
                print(f"[WARN] Gagal baca ESDM {article_url}: {e}")

        if stop_paging:
            break

    return results


def scrape_html_generic(source: dict) -> List[NewsArticle]:
    allowed_dates = get_allowed_dates()
    results: List[NewsArticle] = []
    selector = source.get("link_selector", "article a, .news a")

    try:
        resp = requests.get(source["url"], headers=HEADERS, timeout=10)
        resp.raise_for_status()
    except Exception as e:
        print(f"[WARN] Gagal buka {source['url']}: {e}")
        return results

    soup = BeautifulSoup(resp.text, "html.parser")
    seen = set()
    candidate_links = []
    for a in soup.select(selector):
        href = (a.get("href") or "").strip()
        full_url = urljoin(source["url"], href)
        if not href or full_url in seen or not _is_valid_article_url(full_url, source["url"]):
            continue
        seen.add(full_url)
        candidate_links.append(full_url)

    for full_url in candidate_links[:25]:
        if is_already_processed(full_url):
            continue
        try:
            art_resp = requests.get(full_url, headers=HEADERS, timeout=10)
            art_resp.raise_for_status()
            art_soup = BeautifulSoup(art_resp.text, "html.parser")

            h1 = art_soup.find("h1")
            title = h1.get_text(" ", strip=True) if h1 else ""
            if not title:
                og_t = art_soup.find("meta", {"property": "og:title"})
                if og_t and og_t.get("content"):
                    title = og_t["content"].strip()
            if not title or is_already_processed(full_url, title):
                continue

            pub_date = _extract_published_date(art_soup)
            if not pub_date or pub_date not in allowed_dates:
                continue

            body_text = _extract_article_body(art_soup, title)
            if len(body_text) < 120:
                continue

            img_url = _extract_image_url(art_soup, full_url)
            q_img = download_queued_image(img_url, referer=full_url)
            results.append(
                NewsArticle(
                    title=title,
                    url=full_url,
                    published_date=pub_date,
                    body_text=body_text,
                    image_url=img_url,
                    queued_image_relpath=q_img,
                    source_name=source["name"],
                    city_byline=source.get("city_byline", "JAKARTA"),
                    default_labels=source.get("default_labels", ["Nasional", "Pemerintahan"]),
                )
            )
        except Exception as e:
            print(f"[WARN] Gagal baca {full_url}: {e}")

    return results


def scrape_rss(source: dict) -> List[NewsArticle]:
    allowed_dates = get_allowed_dates()
    results: List[NewsArticle] = []
    feed = feedparser.parse(source["url"])

    for entry in feed.entries[:25]:
        url = entry.get("link", "").strip()
        title = entry.get("title", "").strip()
        if not url or not title or is_already_processed(url, title):
            continue

        pub_date = None
        if entry.get("published_parsed"):
            pp = entry.published_parsed
            pub_date = date(pp.tm_year, pp.tm_mon, pp.tm_mday)
        elif entry.get("published"):
            pub_date = parse_indonesian_date(entry.published)

        if not pub_date or pub_date not in allowed_dates:
            continue

        try:
            resp = requests.get(url, headers=HEADERS, timeout=10)
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")
            body_text = _extract_article_body(soup, title)
            if len(body_text) < 120:
                continue
            img_url = _extract_image_url(soup, url)
            q_img = download_queued_image(img_url, referer=url)
            results.append(
                NewsArticle(
                    title=title,
                    url=url,
                    published_date=pub_date,
                    body_text=body_text,
                    image_url=img_url,
                    queued_image_relpath=q_img,
                    source_name=source["name"],
                    city_byline=source.get("city_byline", "JAKARTA"),
                    default_labels=source.get("default_labels", ["Nasional", "Pemerintahan"]),
                )
            )
        except Exception as e:
            print(f"[WARN] Gagal baca RSS {url}: {e}")

    return results


def scrape_wp_json(source: dict) -> List[NewsArticle]:
    allowed_dates = get_allowed_dates()
    results: List[NewsArticle] = []
    try:
        resp = requests.get(
            source["url"],
            params={"per_page": 25, "_embed": 1},
            headers=HEADERS,
            timeout=10,
        )
        resp.raise_for_status()
        posts = resp.json()
    except Exception as e:
        print(f"[WARN] Gagal akses WP JSON {source['url']}: {e}")
        return results

    for post in posts:
        url = post.get("link", "").strip()
        title_html = post.get("title", {}).get("rendered", "")
        title = BeautifulSoup(title_html, "html.parser").get_text(" ", strip=True)
        if not url or not title or is_already_processed(url, title):
            continue

        pub_date = parse_indonesian_date(post.get("date", ""))
        if not pub_date or pub_date not in allowed_dates:
            continue

        content_html = post.get("content", {}).get("rendered", "")
        body_text = BeautifulSoup(content_html, "html.parser").get_text("\n\n", strip=True)
        if len(body_text) < 120:
            continue

        img_url = None
        media = post.get("_embedded", {}).get("wp:featuredmedia", [])
        if media and isinstance(media, list):
            cand = media[0].get("source_url")
            if cand and _is_valid_photo_url(cand):
                img_url = cand

        q_img = download_queued_image(img_url, referer=url)
        results.append(
            NewsArticle(
                title=title,
                url=url,
                published_date=pub_date,
                body_text=body_text,
                image_url=img_url,
                queued_image_relpath=q_img,
                source_name=source["name"],
                city_byline=source.get("city_byline", "JAKARTA"),
                default_labels=source.get("default_labels", ["Nasional", "Pemerintahan"]),
            )
        )

    return results


def _scrape_one(src: dict) -> List[NewsArticle]:
    stype = src.get("type", "rss")
    print(f"[SCRAPE] Memeriksa sumber: {src['name']} ({stype})")
    if stype == "spa_kemnaker":
        return scrape_spa_kemnaker(src)
    if stype == "html_esdm":
        return scrape_html_esdm(src)
    if stype == "spa_generic":
        return scrape_spa_generic(src)
    if stype == "html_generic":
        return scrape_html_generic(src)
    if stype == "rss":
        return scrape_rss(src)
    if stype == "wp_json":
        return scrape_wp_json(src)
    print(f"[WARN] Tipe sumber tidak dikenal: {stype}")
    return []


def fetch_all_sources(sources: List[dict], group: str = "all") -> List[NewsArticle]:
    all_articles: List[NewsArticle] = []
    enabled = [s for s in sources if s.get("enabled", True)]
    fast_sources = [s for s in enabled if not s.get("type", "").startswith("spa_")] if group in ("all", "fast") else []
    spa_sources = [s for s in enabled if s.get("type", "").startswith("spa_")] if group in ("all", "spa") else []

    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(_scrape_one, s): s["name"] for s in fast_sources}
        for fut in as_completed(futures):
            try:
                all_articles.extend(fut.result())
            except Exception as e:
                print(f"[ERROR] Gagal scrape {futures[fut]}: {e}")

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {pool.submit(_scrape_one, s): s["name"] for s in spa_sources}
        for fut in as_completed(futures):
            try:
                all_articles.extend(fut.result())
            except Exception as e:
                print(f"[ERROR] Gagal scrape SPA {futures[fut]}: {e}")

    return all_articles
