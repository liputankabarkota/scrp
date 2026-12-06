import os
import shutil
import subprocess
import config


def _find_chrome_exe() -> str:
    candidates = [
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    found = shutil.which("chrome") or shutil.which("chrome.exe")
    if found:
        return found
    raise FileNotFoundError(
        "Google Chrome tidak ditemukan. Pastikan Google Chrome terpasang di Windows."
    )


def setup_chrome_profile():
    """
    Membuka Google Chrome NORMAL (tanpa Selenium/WebDriver) dengan folder chrome_profile/
    agar login Google/Blogger tidak terkena blokir 'This browser or app may not be secure'.
    """
    os.makedirs(config.CHROME_USER_DATA_DIR, exist_ok=True)
    chrome_exe = _find_chrome_exe()

    print(f"[INFO] Membuka Chrome normal dengan profil: {config.CHROME_USER_DATA_DIR}")
    print("\n=== SETUP PROFIL CHROME BLOGGER ===")
    print("1. Login ke akun Google/Blogger Anda di jendela Chrome yang terbuka.")
    print("2. Pastikan dasbor Blogger Anda sudah tampil.")
    print("3. Setelah selesai login, TUTUP jendela Chrome tersebut agar sesi tersimpan.")

    proc = subprocess.Popen(
        [
            chrome_exe,
            f"--user-data-dir={config.CHROME_USER_DATA_DIR}",
            "--no-first-run",
            "--no-default-browser-check",
            "https://www.blogger.com",
        ]
    )
    proc.wait()
    print("\n[SUKSES] Sesi login Blogger tersimpan di chrome_profile/.")


if __name__ == "__main__":
    setup_chrome_profile()
