import html as html_lib
import os
import re
import time
from typing import Dict, Optional

from selenium import webdriver
from selenium.common.exceptions import ElementClickInterceptedException, WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait

import config

DEFAULT_CHROME_EXE = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def _build_blogger_driver() -> webdriver.Chrome:
    if not os.path.exists(config.CHROME_USER_DATA_DIR):
        raise RuntimeError(
            "Folder chrome_profile belum ada! Jalankan setup_login.bat dulu."
        )
    opts = Options()
    if os.path.exists(DEFAULT_CHROME_EXE):
        opts.binary_location = DEFAULT_CHROME_EXE
    opts.add_argument(f"--user-data-dir={config.CHROME_USER_DATA_DIR}")
    opts.add_argument("--profile-directory=Default")
    opts.add_argument("--no-first-run")
    opts.add_argument("--no-default-browser-check")
    opts.add_argument("--start-maximized")
    opts.add_argument("--disable-blink-features=AutomationControlled")
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("useAutomationExtension", False)
    try:
        return webdriver.Chrome(options=opts)
    except WebDriverException as exc:
        raise RuntimeError(
            "Gagal membuka Chrome Profile. Pastikan semua jendela Chrome yang memakai profil ini sudah ditutup. "
            f"Detail: {exc}"
        ) from exc


def safe_click(driver: webdriver.Chrome, elem) -> None:
    try:
        elem.click()
    except ElementClickInterceptedException:
        driver.execute_script("arguments[0].click();", elem)


def find_first_visible(driver: webdriver.Chrome, locators: list, timeout: int = 12):
    deadline = time.time() + timeout
    while time.time() < deadline:
        for by, sel in locators:
            try:
                for el in driver.find_elements(by, sel):
                    if el.is_displayed():
                        return el
            except Exception:
                pass
        time.sleep(0.4)
    return None


def click_new_post(driver: webdriver.Chrome, blog_id: str) -> None:
    posts_url = f"https://www.blogger.com/blog/posts/{blog_id}"
    driver.get(posts_url)
    time.sleep(3)

    if "accounts.google.com" in (driver.current_url or "") or "blogger.com/about" in (driver.current_url or ""):
        raise RuntimeError(
            "Sesi login Google/Blogger belum aktif di chrome_profile/. Jalankan setup_login.bat ulang!"
        )

    new_post_btn = find_first_visible(
        driver,
        [
            (By.XPATH, "//span[contains(., 'Postingan Baru') or contains(., 'New Post')]/ancestor::div[@role='button'][1]"),
            (By.XPATH, "//div[@role='button' and (@aria-label='Postingan Baru' or @aria-label='New Post')]"),
            (By.CSS_SELECTOR, "div[role='button'][aria-label*='Post'], div[role='button'][aria-label*='Postingan']"),
        ],
        timeout=20,
    )
    if new_post_btn is None:
        raise RuntimeError("Tombol 'Postingan Baru / New Post' tidak ditemukan di dashboard Blogger.")
    safe_click(driver, new_post_btn)

    WebDriverWait(driver, 25).until(lambda d: "/blog/post/edit/" in (d.current_url or ""))
    time.sleep(2.5)


def upload_image_in_blogger_editor(driver: webdriver.Chrome, image_path: str, timeout: int = 60) -> None:
    abs_path = os.path.abspath(image_path)

    insert_img_btn = find_first_visible(
        driver,
        [
            (By.XPATH, "//div[@role='button' and (contains(@aria-label,'Sisipkan gambar') or contains(@aria-label,'Insert image'))]"),
            (By.XPATH, "//button[contains(@aria-label,'Sisipkan gambar') or contains(@aria-label,'Insert image')]"),
            (By.CSS_SELECTOR, "[data-tooltip*='gambar'], [data-tooltip*='image']"),
        ],
        timeout=15,
    )
    if insert_img_btn is None:
        raise RuntimeError("Tombol 'Sisipkan gambar / Insert image' tidak ditemukan di toolbar Blogger.")
    safe_click(driver, insert_img_btn)
    time.sleep(1.0)

    upload_menu = find_first_visible(
        driver,
        [
            (By.XPATH, "//*[self::span or self::div][contains(text(),'Upload dari komputer') or contains(text(),'Upload from computer')]"),
            (By.XPATH, "//div[@role='menuitem'][contains(.,'komputer') or contains(.,'computer')]"),
        ],
        timeout=12,
    )
    if upload_menu is None:
        raise RuntimeError("Menu 'Upload dari komputer / Upload from computer' tidak muncul.")
    safe_click(driver, upload_menu)
    time.sleep(2.0)

    file_input = None
    switched_iframe = False
    deadline = time.time() + 20
    while time.time() < deadline and file_input is None:
        driver.switch_to.default_content()
        inputs = driver.find_elements(By.CSS_SELECTOR, "input[type='file']")
        if inputs:
            file_input = inputs[0]
            break

        for fr in driver.find_elements(By.TAG_NAME, "iframe"):
            try:
                driver.switch_to.default_content()
                driver.switch_to.frame(fr)
                sub_inputs = driver.find_elements(By.CSS_SELECTOR, "input[type='file']")
                if sub_inputs:
                    file_input = sub_inputs[0]
                    switched_iframe = True
                    break
            except Exception:
                continue
        if file_input is None:
            time.sleep(0.6)

    if file_input is None:
        driver.switch_to.default_content()
        raise RuntimeError("Elemen <input type='file'> di dialog Upload Blogger tidak ditemukan.")

    print(f"      [SELENIUM] Mengunggah foto: {os.path.basename(abs_path)} ...")
    file_input.send_keys(abs_path)

    select_btn = None
    wait_end = time.time() + timeout
    while time.time() < wait_end:
        candidates = driver.find_elements(
            By.XPATH,
            "//div[@role='button' and (normalize-space()='Pilih' or normalize-space()='Select')] | "
            "//button[normalize-space()='Pilih' or normalize-space()='Select'] | "
            "//span[normalize-space()='Pilih' or normalize-space()='Select']/ancestor::div[@role='button'][1]",
        )
        for btn in candidates:
            try:
                if btn.is_displayed() and btn.get_attribute("aria-disabled") != "true":
                    select_btn = btn
                    break
            except Exception:
                pass
        if select_btn is not None:
            break
        time.sleep(0.8)

    if select_btn is not None:
        safe_click(driver, select_btn)
        time.sleep(0.8)
    elif switched_iframe:
        driver.switch_to.default_content()
        outer_btn = find_first_visible(
            driver,
            [
                (By.XPATH, "//span[normalize-space()='Pilih' or normalize-space()='Select']/ancestor::div[@role='button'][1]"),
                (By.XPATH, "//button[normalize-space()='Pilih' or normalize-space()='Select']"),
            ],
            timeout=10,
        )
        if outer_btn is not None:
            safe_click(driver, outer_btn)
            time.sleep(0.8)

    driver.switch_to.default_content()
    time.sleep(0.5)

    # Popup "Pilih tata letak." -> tunggu sebentar (maks 4 detik), pilih Ukuran asli + Tengah lalu klik OKE cepat
    layout_ok_btn = find_first_visible(
        driver,
        [
            (By.CSS_SELECTOR, "div[role='dialog'] div[role='button'][data-id='EBS5u']"),
            (By.XPATH, "//div[@role='dialog']//span[normalize-space()='Oke' or normalize-space()='OKE' or normalize-space()='OK']/ancestor::*[@role='button' or self::button][1]"),
            (By.XPATH, "//div[@role='dialog']//button[normalize-space()='Oke' or normalize-space()='OKE' or normalize-space()='OK']"),
        ],
        timeout=4,
    )
    if layout_ok_btn is not None:
        for loc in (
            (By.CSS_SELECTOR, "div[role='dialog'] div[role='radio'][data-value='original']"),
            (By.XPATH, "//div[@role='dialog']//*[contains(text(),'Ukuran asli') or contains(text(),'Original size')]"),
            (By.CSS_SELECTOR, "div[role='dialog'] div[role='radio'][data-value='center']"),
            (By.XPATH, "//div[@role='dialog']//*[normalize-space()='Tengah' or normalize-space()='Center']"),
        ):
            radio_el = find_first_visible(driver, [loc], timeout=1)
            if radio_el is not None:
                safe_click(driver, radio_el)
                time.sleep(0.15)
        safe_click(driver, layout_ok_btn)
        time.sleep(1.5)


def switch_to_html_view_and_extract_image_url(driver: webdriver.Chrome, wait_for_image: bool) -> Optional[str]:
    already_html = driver.execute_script("return Boolean(document.querySelector('.CodeMirror'));")
    if not already_html:
        mode_btn = find_first_visible(
            driver,
            [
                (By.XPATH, "//div[@role='button' and (contains(@aria-label,'Tampilan') or contains(@aria-label,'view') or contains(@aria-label,'Compose'))]"),
                (By.CSS_SELECTOR, "div[role='button'][aria-label*='HTML'], div[role='button'][aria-label*='Tampilan']"),
            ],
            timeout=10,
        )
        if mode_btn is not None:
            safe_click(driver, mode_btn)
            time.sleep(0.8)
            html_opt = find_first_visible(
                driver,
                [(By.XPATH, "//*[contains(text(),'Tampilan HTML') or contains(text(),'HTML view')]")],
                timeout=6,
            )
            if html_opt is not None:
                safe_click(driver, html_opt)
                time.sleep(1.5)

    if not wait_for_image:
        return None

    for _ in range(15):
        raw_html = driver.execute_script(
            """
            const cm = document.querySelector('.CodeMirror');
            if (cm && cm.CodeMirror) return cm.CodeMirror.getValue();
            const ta = document.querySelector('textarea[aria-label*="HTML"], textarea.editable');
            if (ta) return ta.value;
            return '';
            """
        ) or ""
        urls = re.findall(r"https://(?:blogger|lh\d+)\.googleusercontent\.com/[^\s\"'<>]+", raw_html)
        if urls:
            return urls[0]
        time.sleep(1.0)
    return None


def set_html_content_in_editor(driver: webdriver.Chrome, html_str: str) -> None:
    ok = driver.execute_script(
        """
        const html = arguments[0];
        const cm = document.querySelector('.CodeMirror');
        if (cm && cm.CodeMirror) {
            cm.CodeMirror.setValue(html);
            cm.CodeMirror.save();
            return true;
        }
        const ta = document.querySelector('textarea[aria-label*="HTML"], textarea');
        if (ta) {
            ta.focus();
            ta.value = html;
            ta.dispatchEvent(new Event('input', { bubbles: true }));
            ta.dispatchEvent(new Event('change', { bubbles: true }));
            return true;
        }
        return false;
        """,
        html_str,
    )
    if not ok:
        raise RuntimeError("Gagal menyisipkan kode HTML ke editor Blogger.")
    time.sleep(1.0)


def fill_title_labels_slug_desc(driver: webdriver.Chrome, formatted: Dict) -> None:
    # 1. Isi Judul
    title_input = find_first_visible(
        driver,
        [
            (By.CSS_SELECTOR, "input[aria-label='Judul'], input[aria-label='Title']"),
            (By.XPATH, "//input[contains(@aria-label,'Judul') or contains(@aria-label,'Title')]"),
        ],
        timeout=12,
    )
    if title_input is None:
        raise RuntimeError("Kolom Judul artikel Blogger tidak ditemukan.")
    safe_click(driver, title_input)
    title_input.send_keys(Keys.CONTROL + "a")
    title_input.send_keys(formatted["judul"])
    time.sleep(0.5)

    # 2. Isi Label
    labels = formatted.get("label", [])
    if labels:
        label_str = ", ".join(labels)
        label_input = find_first_visible(
            driver,
            [
                (By.CSS_SELECTOR, "textarea[aria-label*='Label'], input[aria-label*='Label']"),
                (By.XPATH, "//*[contains(@aria-label,'Pisahkan label') or contains(@aria-label,'Separate labels')]"),
            ],
            timeout=8,
        )
        if label_input is not None:
            safe_click(driver, label_input)
            label_input.send_keys(Keys.CONTROL + "a")
            label_input.send_keys(label_str)
            time.sleep(0.5)

    # 3. Isi Permalink Kustom (Slug)
    slug = formatted.get("slug", "").strip()
    if slug:
        perm_toggle = find_first_visible(
            driver,
            [(By.XPATH, "//*[contains(text(),'Permalink')]")],
            timeout=4,
        )
        if perm_toggle is not None:
            try:
                safe_click(driver, perm_toggle)
                time.sleep(0.5)
                custom_radio = find_first_visible(
                    driver,
                    [(By.XPATH, "//*[contains(text(),'Permalink Kustom') or contains(text(),'Custom Permalink')]")],
                    timeout=4,
                )
                if custom_radio is not None:
                    safe_click(driver, custom_radio)
                    time.sleep(0.4)
                slug_box = find_first_visible(
                    driver,
                    [(By.CSS_SELECTOR, "input[aria-label*='Permalink'], input[placeholder*='permalink']")],
                    timeout=4,
                )
                if slug_box is not None:
                    safe_click(driver, slug_box)
                    slug_box.send_keys(Keys.CONTROL + "a")
                    slug_box.send_keys(slug)
            except Exception:
                pass

    # 4. Isi Deskripsi Penelusuran
    meta_desc = formatted.get("deskripsi_penelusuran", "").strip()[:150]
    if meta_desc:
        desc_toggle = find_first_visible(
            driver,
            [(By.XPATH, "//*[contains(text(),'Deskripsi Penelusuran') or contains(text(),'Search Description')]")],
            timeout=4,
        )
        if desc_toggle is not None:
            try:
                safe_click(driver, desc_toggle)
                time.sleep(0.5)
                desc_box = find_first_visible(
                    driver,
                    [(By.XPATH, "//textarea[contains(@aria-label,'Deskripsi') or contains(@aria-label,'Search')]")],
                    timeout=4,
                )
                if desc_box is not None:
                    safe_click(driver, desc_box)
                    desc_box.send_keys(Keys.CONTROL + "a")
                    desc_box.send_keys(meta_desc)
            except Exception:
                pass


def publish_or_save_post(driver: webdriver.Chrome, publish: bool = True) -> str:
    if publish:
        pub_btn = find_first_visible(
            driver,
            [
                (By.XPATH, "//span[normalize-space()='Publikasikan' or normalize-space()='Publish']/ancestor::div[@role='button'][1]"),
                (By.XPATH, "//div[@role='button' and (@aria-label='Publikasikan' or @aria-label='Publish')]"),
            ],
            timeout=12,
        )
        if pub_btn is None:
            raise RuntimeError("Tombol 'Publikasikan / Publish' tidak ditemukan.")
        safe_click(driver, pub_btn)
        time.sleep(1.2)

        confirm_btn = find_first_visible(
            driver,
            [
                (By.XPATH, "//span[normalize-space()='Konfirmasi' or normalize-space()='Confirm']/ancestor::div[@role='button'][1]"),
                (By.XPATH, "//button[normalize-space()='Konfirmasi' or normalize-space()='Confirm']"),
            ],
            timeout=10,
        )
        if confirm_btn is not None:
            safe_click(driver, confirm_btn)
        time.sleep(4.0)
        return "PUBLISHED"
    else:
        driver.find_element(By.TAG_NAME, "body").send_keys(Keys.CONTROL + "s")
        time.sleep(3.0)
        return "DRAFT"


def _build_image_caption_html(img_url: str, alt_text: str, title_text: str, caption_text: str) -> str:
    url_esc = html_lib.escape(img_url, quote=True)
    alt_esc = html_lib.escape(alt_text, quote=True)
    title_esc = html_lib.escape(title_text, quote=True)
    cap_esc = html_lib.escape(caption_text)
    return (
        '<table align="center" cellpadding="0" cellspacing="0" class="tr-caption-container" '
        'style="margin-left: auto; margin-right: auto;"><tbody>'
        f'<tr><td style="text-align: center;"><a href="{url_esc}" style="margin-left: auto; margin-right: auto;">'
        f'<img alt="{alt_esc}" border="0" data-original-height="800" data-original-width="1200" '
        f'src="{url_esc}" title="{title_esc}" /></a></td></tr>'
        f'<tr><td class="tr-caption" style="text-align: center;">{cap_esc}</td></tr>'
        '</tbody></table>\n'
    )


def post_to_blogger(formatted: Dict, local_image_path: Optional[str] = None) -> str:
    if "GANTI_DENGAN_BLOG_ID_ANDA" in config.BLOGGER_BLOG_ID:
        raise ValueError("BLOGGER_BLOG_ID di config.py belum diisi!")

    driver = _build_blogger_driver()
    try:
        print("[STEP 1] Membuka Blogger & klik Postingan Baru...")
        click_new_post(driver, config.BLOGGER_BLOG_ID)

        has_image = bool(local_image_path and os.path.exists(local_image_path))
        if has_image:
            print("[STEP 2] Mengunggah foto ke Google Picker Blogger...")
            try:
                upload_image_in_blogger_editor(driver, local_image_path)
            except Exception as img_err:
                print(f"[WARN] Gagal upload foto (lanjut tanpa foto): {img_err}")
                has_image = False

        print("[STEP 3] Pindah ke Tampilan HTML & ambil URL gambar Blogger...")
        uploaded_url = switch_to_html_view_and_extract_image_url(driver, wait_for_image=has_image)

        image_html = ""
        if uploaded_url:
            print(f"      [URL BLOGGER OK] {uploaded_url}")
            image_html = _build_image_caption_html(
                uploaded_url,
                formatted.get("image_alt", formatted["judul"]),
                formatted.get("image_title", formatted["judul"]),
                formatted.get("image_caption", formatted["judul"]),
            )

        print("[STEP 4] Menyisipkan kode HTML full isi berita...")
        set_html_content_in_editor(driver, f"{formatted['konten_html']}\n{image_html}")

        print("[STEP 5] Mengisi Judul, Label, Slug & Deskripsi Penelusuran...")
        fill_title_labels_slug_desc(driver, formatted)

        print("[STEP 6] Publikasikan / Simpan artikel...")
        return publish_or_save_post(driver, publish=config.AUTO_PUBLISH)

    except Exception:
        try:
            err_shot = os.path.join(config.BASE_DIR, "error_blogger.png")
            driver.save_screenshot(err_shot)
            print(f"[DEBUG] Screenshot error disimpan ke: {err_shot}")
        except Exception:
            pass
        raise
    finally:
        driver.quit()
