# Builds the installable program.
#   1. PyInstaller turns the app into dist\SmartBreakReminder\SmartBreakReminder.exe
#   2. Inno Setup (if installed) wraps it into Output\SmartBreakReminder-Setup.exe
#
# Run from the project folder in PowerShell:   .\build.ps1
$ErrorActionPreference = "Stop"

Write-Host "Installing build dependencies..." -ForegroundColor Cyan
python -m pip install -r requirements.txt pyinstaller

$extra = @()
# win11toast pulls in different Windows-API packages depending on its version;
# bundle whichever one is installed.
foreach ($pkg in @("winsdk", "winrt")) {
    python -m pip show $pkg *> $null
    if ($LASTEXITCODE -eq 0) { $extra += @("--collect-all", $pkg) }
}

Write-Host "Building the program with PyInstaller..." -ForegroundColor Cyan
python -m PyInstaller --noconfirm --clean --windowed `
    --name SmartBreakReminder `
    --icon assets\icon.ico `
    --add-data "assets;assets" `
    --hidden-import pynput.keyboard._win32 `
    --hidden-import pynput.mouse._win32 `
    --collect-all apscheduler `
    --collect-all win11toast `
    --exclude-module tkinter --exclude-module matplotlib `
    --exclude-module PyQt5 --exclude-module PyQt6 `
    @extra `
    main.py

Write-Host ""
Write-Host "Program built: dist\SmartBreakReminder\SmartBreakReminder.exe" -ForegroundColor Green

$iscc = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1

if ($iscc) {
    Write-Host "Building the installer with Inno Setup..." -ForegroundColor Cyan
    & $iscc installer.iss
    Write-Host "Installer built: Output\SmartBreakReminder-Setup.exe" -ForegroundColor Green
} else {
    Write-Host "Inno Setup not found - install it from https://jrsoftware.org/isinfo.php to make Setup.exe," -ForegroundColor Yellow
    Write-Host "then run:  ISCC.exe installer.iss   (or just run .\build.ps1 again)." -ForegroundColor Yellow
}
