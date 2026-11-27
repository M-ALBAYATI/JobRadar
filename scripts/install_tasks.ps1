# JobWatch Görev Zamanlayıcı görevleri (Bölüm 10). Kullanıcı kendi oturumunda bir kez çalıştırır:
#   powershell -ExecutionPolicy Bypass -File scripts\install_tasks.ps1
# Kaldırmak için: powershell -ExecutionPolicy Bypass -File scripts\install_tasks.ps1 -Remove
param([switch]$Remove)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$folder = "\JobWatch\"
$names = @("Tur 0630", "Tur 2200", "Ozet 0700", "Saglik 0730", "Rapor Pazartesi", "Panel")

if ($Remove) {
    foreach ($n in $names) {
        Unregister-ScheduledTask -TaskPath $folder -TaskName $n -Confirm:$false -ErrorAction SilentlyContinue
    }
    Write-Host "JobWatch görevleri silindi."
    return
}

$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv) { $uv = Join-Path $env:USERPROFILE ".local\bin\uv.exe" }
if (-not (Test-Path $uv)) { throw "uv bulunamadı: $uv" }
$pythonw = Join-Path $root ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pythonw)) { throw "Önce 'uv sync --system-certs' çalıştırın ($pythonw yok)" }

$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours 3) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited

function Register-JobWatchTask($name, $exe, $arguments, $trigger, $taskSettings = $settings) {
    $action = New-ScheduledTaskAction -Execute $exe -Argument $arguments -WorkingDirectory $root
    Register-ScheduledTask -TaskPath $folder -TaskName $name -Action $action -Trigger $trigger `
        -Settings $taskSettings -Principal $principal -Force | Out-Null
    Write-Host "  $folder$name"
}

Write-Host "Görevler kaydediliyor (Başlangıç yeri: $root):"
Register-JobWatchTask "Tur 0630" $uv "run --frozen jobwatch run" (New-ScheduledTaskTrigger -Daily -At 06:30)
Register-JobWatchTask "Tur 2200" $uv "run --frozen jobwatch run" (New-ScheduledTaskTrigger -Daily -At 22:00)
Register-JobWatchTask "Ozet 0700" $uv "run --frozen jobwatch digest --send" (New-ScheduledTaskTrigger -Daily -At 07:00)
Register-JobWatchTask "Saglik 0730" $uv "run --frozen jobwatch health --notify" (New-ScheduledTaskTrigger -Daily -At 07:30)
Register-JobWatchTask "Rapor Pazartesi" $uv "run --frozen jobwatch report --days 90 --send" (New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At 07:15)

$panelSettings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$panelArgs = "-m streamlit run jobwatch/ui/app.py --server.headless true --server.port 8501 " +
    "--server.address localhost --browser.gatherUsageStats false"
Register-JobWatchTask "Panel" $pythonw $panelArgs (New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME) $panelSettings

Write-Host "Tamam. Panel: http://localhost:8501 (bir sonraki oturum açılışında kendiliğinden başlar)."
