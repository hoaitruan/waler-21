$Root = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
Set-Location $Root
$Pyw = Join-Path $Root ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $Pyw)) {
    & (Join-Path $Root "scripts\setup.ps1")
}
# Spawn via WMI Win32_Process so pythonw.exe runs detached from any terminal/IDE Job Object
$CmdLine = "`"$Pyw`" -m waler21"
$wmi = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
    CommandLine = $CmdLine
    CurrentDirectory = $Root
} -ErrorAction SilentlyContinue
if (-not $wmi -or $wmi.ReturnValue -ne 0) {
    Start-Process -FilePath $Pyw -ArgumentList "-m", "waler21" -WorkingDirectory $Root
}
Write-Host "waler.21 is running in the system tray! Press PrintScreen (or Fn+PrtSc / Ctrl+Shift+T) to capture." -ForegroundColor Cyan
