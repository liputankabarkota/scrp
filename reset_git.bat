@echo off
title Reset Git & Push Ulang Bersih ke GitHub
cd /d "%~dp0"
echo ========================================================
echo PERINGATAN: Skrip ini akan mereset histori Git lokal
echo dan menimpa isi branch 'main' di repo:
echo https://github.com/liputankabarkota/scrp.git
echo ========================================================
echo.
pause

if exist ".git" (
    echo Menghapus .git lama...
    rmdir /s /q ".git"
)

git init
git branch -M main
git remote add origin https://github.com/liputankabarkota/scrp.git
git add .
git commit -m "Reset bersih: auto-berita-blogger v3"
git push -u origin main --force

echo.
echo Selesai! Cek https://github.com/liputankabarkota/scrp
pause
