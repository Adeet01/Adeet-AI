# ====================================================================
# STARK INDUSTRIES - J.A.R.V.I.S. OS v14.3
# PowerShell Autonomous Startup Script
# ====================================================================

Write-Host ""
Write-Host " [STARK INDUSTRIES PROTOCOL]" -ForegroundColor Cyan
Write-Host " ----------------------------------------------------" -ForegroundColor DarkCyan
Write-Host " >> INITIALIZING J.A.R.V.I.S. NEURAL CORE..." -ForegroundColor White
Write-Host " >> CHECKING HARDWARE LINKS & THREE.JS 3D HUD..." -ForegroundColor Green
Write-Host " >> STATUS: READY. ENGAGING MAINFRAME..." -ForegroundColor Yellow
Write-Host " ----------------------------------------------------" -ForegroundColor DarkCyan
Write-Host ""

$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectDir

$PythonExe = "C:\Users\ADEET\AppData\Local\Python\pythoncore-3.14-64\python.exe"

if (Test-Path $PythonExe) {
    & $PythonExe main.py
} else {
    python main.py
}

if ($LASTEXITCODE -ne 0) {
    Write-Host "`n[JARVIS Alert] Mainframe closed with exit code $LASTEXITCODE." -ForegroundColor Red
}
