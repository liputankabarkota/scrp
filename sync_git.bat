@echo off
title "Auto Tarik dan Kirim ke GitHub"
cd /d "%~dp0"
if exist ".git\MERGE_HEAD" del /f /q ".git\MERGE_HEAD"
git add .
git commit -m "chore: update konfigurasi dan file terbaru"
git pull --no-rebase --no-edit -X ours --allow-unrelated-histories origin main
git push origin main
pause
