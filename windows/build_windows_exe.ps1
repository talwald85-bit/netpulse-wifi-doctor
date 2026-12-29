# Build a single standalone Windows executable: NetPulse.exe
# Run this script in PowerShell on any Windows 10/11 PC with Python 3 installed.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "Installing PyInstaller (if needed)..." -ForegroundColor Cyan
python -m pip install --upgrade pyinstaller

Write-Host "Building standalone NetPulse.exe..." -ForegroundColor Cyan
python -m PyInstaller `
  --noconfirm `
  --onefile `
  --windowed `
  --name "NetPulse" `
  --add-data "ui;ui" `
  --add-data "netpulse_core;netpulse_core" `
  run_windows.py

Write-Host "DONE! Standalone executable created at: dist\NetPulse.exe" -ForegroundColor Green
