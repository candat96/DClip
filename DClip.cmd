@echo off
chcp 65001 >nul
rem Bấm đúp để mở DClip trong cửa sổ riêng. Đóng cửa sổ là tắt DClip (việc đang chạy sẽ chạy xong rồi mới tắt).
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Chưa cài DClip. Bấm đúp Cai-dat.cmd trong thư mục này trước.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m dclip app --root "%~dp0."
