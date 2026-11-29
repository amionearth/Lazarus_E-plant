# SPROUT PowerShell Launcher
Write-Host "Starting SPROUT Unified Rover..." -ForegroundColor Green
if (Test-Path ".venv\Scripts\Activate.ps1") {
    & ".\.venv\Scripts\Activate.ps1"
}
python -m sprout run $args
