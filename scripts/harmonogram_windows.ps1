# Rejestruje zadanie w Harmonogramie zadań Windows: codziennie o 8:15.
# Jeśli komputer był wtedy wyłączony – uruchomi się zaraz po włączeniu.
#   powershell -ExecutionPolicy Bypass -File scripts\harmonogram_windows.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\harmonogram_windows.ps1 -CoGodzin 3
param([int]$CoGodzin = 0, [string]$Godzina = "08:15")

$dir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$python = Join-Path $dir ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $python)) { Write-Error "Najpierw uruchom scripts\instaluj_windows.bat"; exit 1 }

$action = New-ScheduledTaskAction -Execute $python -Argument "monitor.py run" -WorkingDirectory $dir
if ($CoGodzin -gt 0) {
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date $Godzina) `
        -RepetitionInterval (New-TimeSpan -Hours $CoGodzin) -RepetitionDuration (New-TimeSpan -Days 3650)
} else {
    $trigger = New-ScheduledTaskTrigger -Daily -At $Godzina
}
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName "Szczawno - monitor ofert" -Action $action -Trigger $trigger -Settings $settings `
    -Description "Monitor działek i domów w Szczawnie-Zdroju" -Force | Out-Null
Write-Host "Zarejestrowano zadanie 'Szczawno - monitor ofert'. Log: $dir\dane\monitor.log"
Write-Host "Usunięcie: Unregister-ScheduledTask -TaskName 'Szczawno - monitor ofert'"
