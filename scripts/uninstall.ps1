<#
.SYNOPSIS
  Remove any waler.21 registrations outside the project folder and restore Windows PrintScreen.
#>
$ErrorActionPreference = 'Continue'
$RegPath = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
if (Test-Path $RegPath) {
    foreach ($name in @('waler.21', 'SnapText')) {
        $item = Get-ItemProperty -Path $RegPath -Name $name -ErrorAction SilentlyContinue
        if ($null -ne $item) {
            Remove-ItemProperty -Path $RegPath -Name $name -ErrorAction SilentlyContinue
            Write-Host "Removed Windows autostart entry (HKCU Run\$name)." -ForegroundColor Green
        }
    }
}

$KbPath = 'HKCU:\Control Panel\Keyboard'
if (Test-Path $KbPath) {
    Set-ItemProperty -Path $KbPath -Name 'PrintScreenKeyForSnippingEnabled' -Type DWord -Value 1 -ErrorAction SilentlyContinue
    Write-Host "Restored default Windows PrintScreen Snipping Tool binding." -ForegroundColor Green
}

Write-Host "waler.21 is self-contained; you may now delete this folder if desired." -ForegroundColor Cyan
