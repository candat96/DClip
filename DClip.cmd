@echo off
chcp 65001 >nul
rem Bấm đúp để mở DClip trong cửa sổ riêng. Đóng cửa sổ là tắt DClip (việc đang chạy sẽ chạy xong rồi mới tắt).
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Chưa cài DClip. Mở PowerShell trong thư mục này rồi chạy:
  echo   py -3.14 -m venv .venv
  echo   .venv\Scripts\pip install -e .
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m dclip app --root "%~dp0."
