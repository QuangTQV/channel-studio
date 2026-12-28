# Cài đặt. Thêm -Schedule để tự chạy mỗi giờ (kể cả khi lỡ giờ vì máy tắt).
param([switch]$Schedule, [string]$TaskName = "ChannelStudio")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path .venv)) { python -m venv .venv }
.venv\Scripts\pip install -q -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host "Đã tạo .env, hãy điền NICHE và khóa AI." }
New-Item -ItemType Directory -Force data, assets\music | Out-Null
if ($Schedule) {
    $action = New-ScheduledTaskAction -Execute "$PSScriptRoot\.venv\Scripts\pythonw.exe" -Argument "-m studio auto" -WorkingDirectory $PSScriptRoot
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Hours 1)
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 3)
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
    Write-Host "Đã đặt lịch '$TaskName' chạy mỗi giờ. Gỡ: Unregister-ScheduledTask -TaskName $TaskName"
}
Write-Host "Kiểm tra: .venv\Scripts\python -m studio status"
