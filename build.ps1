# Builds "I9xy Cloner.exe" into dist\ with PyInstaller.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install pyinstaller

$iconArgs = @()
if (Test-Path "assets\i9xy.ico") { $iconArgs = @("--icon", "assets\i9xy.ico") }
if (Test-Path "version_info.txt") { $iconArgs += @("--version-file", "version_info.txt") }

python -m PyInstaller --noconfirm --onefile --windowed --name "I9xy Cloner" --add-data "assets;assets" @iconArgs main.py

Write-Host ""
Write-Host "Built: $PSScriptRoot\dist\I9xy Cloner.exe"
