# Cài DClip từ bản tải trên GitHub. Bấm đúp Cai-dat.cmd ở thư mục ngoài; chạy lại được nhiều lần.
param([string]$Data = "", [switch]$KhongLoiTat, [switch]$KhongMo)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8:replace"
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root

function Stop-Setup($text) { Write-Host ""; Write-Host "CHƯA CÀI XONG: $text" -ForegroundColor Red; exit 1 }

function Update-Path {
    $more = @([Environment]::GetEnvironmentVariable("Path", "Machine"), [Environment]::GetEnvironmentVariable("Path", "User"))
    $env:Path = (@($env:Path) + $more | Where-Object { $_ }) -join ";"
}

function Find-Python {
    $tries = @(@("py", "-3.14"), @("py", "-3.13"), @("py", "-3.12"), @("python"),
               @("$env:LOCALAPPDATA\Programs\Python\Python314\python.exe"), @("$env:ProgramFiles\Python314\python.exe"))
    foreach ($try in $tries) {
        if (-not (Get-Command $try[0] -ErrorAction SilentlyContinue)) { continue }
        $more = @($try | Select-Object -Skip 1)
        $ErrorActionPreference = "Continue"
        $found = & $try[0] @more -c "import sys; print(sys.executable if sys.version_info >= (3, 12) and sys.maxsize > 2**32 else '')" 2>$null
        $ok = $LASTEXITCODE -eq 0
        $ErrorActionPreference = "Stop"
        if ($ok -and $found) { return "$found".Trim() }
    }
    return ""
}

function Install-Tool($id, $name) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Stop-Setup "máy chưa có $name và không có winget để tự cài. Cài $name rồi bấm lại Cai-dat.cmd."
    }
    Write-Host "  Đang cài $name..."
    winget install --id $id -e --source winget --accept-package-agreements --accept-source-agreements | Out-Host
    Update-Path
}

Write-Host "[1/4] Python"
$python = Find-Python
if (-not $python) { Install-Tool "Python.Python.3.14" "Python 3.14"; $python = Find-Python }
if (-not $python) { Stop-Setup "không cài được Python. Tải ở https://www.python.org/downloads/ rồi bấm lại Cai-dat.cmd." }
Write-Host "  $python"

Write-Host "[2/4] ffmpeg"
Update-Path
if (-not ((Get-Command ffmpeg -ErrorAction SilentlyContinue) -and (Get-Command ffprobe -ErrorAction SilentlyContinue))) {
    Install-Tool "Gyan.FFmpeg" "ffmpeg"
}
if (Get-Command ffmpeg -ErrorAction SilentlyContinue) { Write-Host "  Đã có" }
else { Write-Host "  Chưa thấy ffmpeg. Khởi động lại máy; vẫn thiếu thì bấm lại Cai-dat.cmd." -ForegroundColor Yellow }

Write-Host "[3/4] Thư viện của DClip (lần đầu mất vài phút, cần mạng)"
$mine = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $mine)) {
    & $python -m venv (Join-Path $root ".venv")
    if ($LASTEXITCODE -ne 0) { Stop-Setup "không tạo được môi trường Python. Chụp cửa sổ này gửi người đưa bạn DClip." }
}
& $mine -m pip install --disable-pip-version-check -q -e $root
if ($LASTEXITCODE -ne 0) { Stop-Setup "không tải được thư viện. Kiểm tra mạng rồi bấm lại Cai-dat.cmd." }

Write-Host "[4/4] Skill, thư mục dữ liệu, kênh"
$more = @(); if ($Data) { $more = @("--data", $Data) }
& $mine -m dclip setup --root $root @more
if ($LASTEXITCODE -ne 0) { Stop-Setup "bước chuẩn bị bị lỗi, xem dòng chữ phía trên." }
if (-not $KhongLoiTat) { & $mine -m dclip shortcut --root $root }

Write-Host ""
Write-Host "XONG. Lần sau mở DClip bằng biểu tượng trên Desktop." -ForegroundColor Green
if (-not $KhongMo) { Start-Process (Join-Path $root "DClip.cmd") }
