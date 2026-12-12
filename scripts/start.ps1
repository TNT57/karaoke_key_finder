# Start Karaoke Key Finder: the Python backend (port 8000) and the website.
#   powershell -ExecutionPolicy Bypass -File scripts\start.ps1           -> laptop only: http://localhost:3000
#   powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -Phone    -> also phones: https://<laptop-ip>:3443
param([switch]$Phone)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$cache = Join-Path (Split-Path -Parent $root) "_cache"

# Big model downloads stay on drive D.
$env:TORCH_HOME = Join-Path $cache "torch"
$env:HF_HOME = Join-Path $cache "huggingface"

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "No .venv found. See README: Setup." }

Write-Host "Starting the backend in a new window (first start takes ~20 s to load PyTorch)..."
Start-Process powershell -ArgumentList @(
  "-NoExit", "-Command",
  "Set-Location '$root'; `$env:TORCH_HOME='$($env:TORCH_HOME)'; `$env:HF_HOME='$($env:HF_HOME)'; & '$python' -m uvicorn api:app --app-dir backend --host 127.0.0.1 --port 8000"
)

Set-Location (Join-Path $root "frontend")
if ($Phone) {
  if (-not (Test-Path (Join-Path $root "certs\cert.pem"))) { & (Join-Path $PSScriptRoot "make_cert.ps1") }
  Write-Host "Building the website (about 30 s)..."
  npm run build
  npm run start:https
} else {
  npm run dev
}
