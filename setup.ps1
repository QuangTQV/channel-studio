# Cài đặt. Thêm -Schedule để tự chạy mỗi ngày lúc 8h.
param([switch]$Schedule)
Set-Location $PSScriptRoot
if (-not (Test-Path .venv)) { python -m venv .venv }
.venv\Scripts\pip install -q -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host "Đã tạo .env, hãy điền NICHE và khóa AI." }
New-Item -ItemType Directory -Force data, assets\music | Out-Null
if ($Schedule) {
    schtasks /Create /F /TN ChannelStudio /SC DAILY /ST 08:00 /TR "cmd /c cd /d $PSScriptRoot && .venv\Scripts\python -m studio run >> data\run.log 2>&1"
}
Write-Host "Duyệt video: .venv\Scripts\python -m studio web"
