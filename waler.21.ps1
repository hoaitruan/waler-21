$Root = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
Set-Location $Root
$Pyw = Join-Path $Root ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $Pyw)) {
    & (Join-Path $Root "scripts\setup.ps1")
}
Start-Process -FilePath $Pyw -ArgumentList "-m", "waler21" -WorkingDirectory $Root
Write-Host "waler.21 is running in the system tray! Press PrintScreen to capture." -ForegroundColor Cyan
