@echo off
chcp 65001 >nul
rem Bam dup de cai DClip tren may moi. Chay lai duoc nhieu lan.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0dong-goi\cai-may-moi.ps1" %*
if not defined DCLIP_KHONG_DUNG pause
