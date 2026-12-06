@echo off
title RESET TOTAL GITHUB (FRESH START)
cd /d "%~dp0"
echo ==============================================================
echo PERINGATAN: Skrip ini akan MERESET TOTAL repo GitHub Anda:
echo https://github.com/liputankabarkota/scrp.git
echo - Menghapus histori Git lama (.git)
echo - Mengosongkan antrean lama & database riwayat (history.db)
echo - Meng-upload ulang bersih seluruh file program terbaru
echo (Folder chrome_profile/ Anda tetap aman dan tidak dihapus)
echo ==============================================================
echo.
pause

if exist ".git" (
    echo Menghapus .git lama...
    rmdir /s /q ".git"
)
if exist "history.db" del /f /q "history.db"
if exist "raw_fast.json" del /f /q "raw_fast.json"
if exist "raw_spa.json" del /f /q "raw_spa.json"
if exist "raw_articles.json" del /f /q "raw_articles.json"
if exist "queue.json" del /f /q "queue.json"
if exist "error_blogger.png" del /f /q "error_blogger.png"
if exist "queued_images" (
    rmdir /s /q "queued_images"
)
mkdir "queued_images"
echo []> raw_fast.json
echo []> raw_spa.json
echo []> queue.json

git init
git branch -M main
git remote add origin https://github.com/liputankabarkota/scrp.git
git add .
git commit -m "Fresh start: auto-berita-blogger clean"
git push -u origin main --force

echo.
echo ==============================================================
echo SELESAI! Repo GitHub https://github.com/liputankabarkota/scrp
echo sudah 100%% fresh. Silakan cek tab Actions di GitHub!
echo ==============================================================
pause
