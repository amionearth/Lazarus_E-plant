# SPROUT Windows 11 Setup Script
Write-Host "Setting up SPROUT environment on Windows 11..."

if (-not (Test-Path ".venv")) {
    Write-Host "Creating virtual environment .venv..."
    python -m venv .venv
}

Write-Host "Activating virtual environment..."
& ".\.venv\Scripts\Activate.ps1"

Write-Host "Upgrading pip and installing dependencies..."
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt

Write-Host "Installing sprout package in editable mode..."
python -m pip install -e .

Write-Host "Running SPROUT Doctor..."
python -m sprout doctor

Write-Host "Setup complete."
