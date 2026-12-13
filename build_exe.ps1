$ErrorActionPreference = "Stop"

$python = Get-Command python -ErrorAction Stop

& $python.Source -m pip install -r requirements.txt -r requirements-build.txt
if ($LASTEXITCODE -ne 0) {
    throw "Installing build dependencies failed."
}

& $python.Source -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --hidden-import hid `
    --name PhoenixRCLauncher `
    launcher.py
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed."
}

Write-Host "Built dist\PhoenixRCLauncher.exe"
