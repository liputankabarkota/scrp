# Auto Berita Kementerian -> Ollama (GitHub) -> Selenium Blogger (PC Lokal)

## Pembagian Tugas (Tanpa Self-Hosted Runner)
1. **GitHub Cloud (`pipeline_24h.yml`, tiap 15 menit):**
   - Mengambil seluruh berita yang rilis **hari ini (H-0) dan kemarin (H-1 WIB)** dari `kemnaker.go.id`, `esdm.go.id`, dan kementerian lain di `sources.json`.
   - Mengunduh gambar berita ke `queued_images/`.
   - Mengolah teks dengan **Ollama (`qwen2.5:3b`)** sesuai standar **5W+1H Liputan Kabar Kota** tanpa mengurangi atau mengubah isi berita sumber.
   - Auto-commit hasil siap posting ke `queue.json` dan `history.db`.
2. **PC Lokal (`start_pc_poster.bat` / `pc_24h_worker.py`, standby 24 jam):**
   - Otomatis `git pull` setiap 3 menit untuk mengecek `queue.json` dari GitHub (tanpa perlu GitHub Self-Hosted Runner).
   - Jika ada antrean, menjalankan **Selenium Chrome** (`chrome_profile/`) untuk mengisi **Judul**, mengunggah **Gambar + `alt`, `title`, dan `caption`**, **Kode HTML Full Isi Berita**, **Label**, **Slug Permalink**, dan **Deskripsi Penelusuran** di Blogger.
   - Membatasi maksimal 3 pos per siklus dengan jeda 75–135 detik, lalu menghapus gambar sementara dan auto-commit status balik ke GitHub.

## Urutan Setup di PC Windows
1. Isi `BLOGGER_BLOG_ID` di `config.py`.
2. Jalankan `pip install -r requirements.txt`.
3. Klik dua kali `setup_login.bat` -> login akun Google/Blogger di Chrome normal yang terbuka -> **tutup jendela Chrome** tersebut.
4. Klik dua kali `reset_git.bat` untuk upload bersih ke GitHub (update berikutnya pakai `sync_git.bat`).
5. Klik dua kali `start_pc_poster.bat` agar PC standby 24 jam mengecek antrean GitHub & mem-posting ke Blogger (bisa juga taruh shortcut `start_pc_poster.bat` di `shell:startup`).
