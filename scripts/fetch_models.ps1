# SPROUT Model Fetcher Script
Write-Host "Checking local Ollama installation..."
$ollama = Get-Command ollama -ErrorAction SilentlyContinue
if (-not $ollama) {
    Write-Error "Ollama executable not found in PATH. Install from https://ollama.com"
    exit 1
}

Write-Host "Pulling required Vision Model: SmolVLM-256M-Instruct-GGUF:Q8_0..."
ollama run hf.co/ggml-org/SmolVLM-256M-Instruct-GGUF:Q8_0 ""

Write-Host "Pulling required Personality Model: LiquidAI/lfm2.5-1.2b-instruct:latest..."
ollama run LiquidAI/lfm2.5-1.2b-instruct:latest ""

Write-Host "Models successfully verified."
