import os

# === PENGATURAN OLLAMA (GITHUB CLOUD) ===
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/chat")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
OLLAMA_TIMEOUT = 240  # detik

# === PENGATURAN BLOGGER & SELENIUM (PC LOKAL) ===
BLOGGER_BLOG_ID = "727239341501858476"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CHROME_USER_DATA_DIR = os.path.join(BASE_DIR, "chrome_profile")

# True = Selenium langsung klik Publikasikan + Konfirmasi di Blogger
AUTO_PUBLISH = True

# === PENGATURAN ANTREAN & JEDA POSTING (PC LOKAL) ===
MAX_POSTS_PER_RUN = 3
POST_DELAY_MIN_SECONDS = 75
POST_DELAY_MAX_SECONDS = 135

# === PENGATURAN FILTER BERITA (H-0, H-1, H-2 WIB) ===
TIMEZONE = "Asia/Jakarta"
MAX_AGE_DAYS = 2

# === PENYIMPANAN & LOG ===
DB_PATH = os.path.join(BASE_DIR, "history.db")
RAW_PATH = os.path.join(BASE_DIR, "raw_articles.json")
QUEUE_PATH = os.path.join(BASE_DIR, "queue.json")
SOURCES_PATH = os.path.join(BASE_DIR, "sources.json")
QUEUED_IMAGES_DIR = os.path.join(BASE_DIR, "queued_images")
