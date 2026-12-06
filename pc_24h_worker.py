import subprocess
import time
import config
from queue_manager import load_queue
from step2_pc_post import run_pc_poster

CHECK_INTERVAL_SECONDS = 180  # Cek antrean GitHub setiap 3 menit


def _run_git(args: list) -> bool:
    res = subprocess.run(
        ["git"] + args,
        cwd=config.BASE_DIR,
        capture_output=True,
        text=True,
    )
    if res.returncode != 0 and res.stderr:
        print(f"[GIT] {' '.join(args)} -> {res.stderr.strip()}")
    return res.returncode == 0


def sync_from_github():
    print("[SYNC] Menarik antrean terbaru dari GitHub...")
    if _run_git(["fetch", "origin", "main"]):
        _run_git(["checkout", "origin/main", "--", "queue.json"])
        _run_git(["checkout", "origin/main", "--", "queued_images/"])


def push_to_github():
    _run_git(["add", "-A", "queue.json", "history.db", "queued_images/"])
    diff_check = subprocess.run(
        ["git", "diff", "--cached", "--quiet"],
        cwd=config.BASE_DIR,
    )
    if diff_check.returncode != 0:
        _run_git(["commit", "-m", "chore(pc): selesai posting Blogger [skip ci]"])
        _run_git(["pull", "--autostash", "--no-rebase", "-X", "ours", "--allow-unrelated-histories", "origin", "main"])
        if _run_git(["push", "origin", "main"]):
            print("[SYNC] Status posting berhasil dikirim balik ke GitHub.")


def start_worker():
    print("=== WORKER SELENIUM BLOGGER 24 JAM (TANPA SELF-HOSTED RUNNER) ===")
    print(f"Folder kerja: {config.BASE_DIR}")
    print(f"Cek GitHub setiap {CHECK_INTERVAL_SECONDS} detik...\n")

    while True:
        try:
            sync_from_github()
            queue = load_queue()
            if queue:
                print(f"[ANTREAN] Ada {len(queue)} berita siap posting!")
                run_pc_poster()
                push_to_github()
            else:
                print("[IDLE] Belum ada antrean baru di queue.json.")
        except KeyboardInterrupt:
            print("\nWorker dihentikan oleh pengguna.")
            break
        except Exception as e:
            print(f"[ERROR] Terjadi kendala di loop worker: {e}")

        time.sleep(CHECK_INTERVAL_SECONDS)


if __name__ == "__main__":
    start_worker()
