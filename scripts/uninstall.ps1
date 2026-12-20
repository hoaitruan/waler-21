<#
.SYNOPSIS
  Remove any SnapText registrations outside the project folder (e.g. Windows autostart).
#>
$ErrorActionPreference = 'Stop'
$RegPath = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
if (Test-Path $RegPath) {
    $item = Get-ItemProperty -Path $RegPath -Name 'SnapText' -ErrorAction SilentlyContinue
    if ($null -ne $item) {
        Remove-ItemProperty -Path $RegPath -Name 'SnapText'
        Write-Host "Removed Windows autostart entry (HKCU Run\SnapText)." -ForegroundColor Green
    } else {
        Write-Host "No Windows autostart entry found." -ForegroundColor Gray
    }
}
Write-Host "SnapText is self-contained; you may now delete this folder if desired." -ForegroundColor Cyan
