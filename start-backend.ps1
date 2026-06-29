# start-backend.ps1 - Start the AI Trader backend application
# Usage: .\start-backend.ps1 [-Install] [-Dev]

param(
    [switch]$Install,  # Install/update pip dependencies first
    [switch]$Dev       # Run with hot-reload (uvicorn --reload)
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  AI Trader - Backend Startup Script"      -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

# -- 1. Check Python ------------------------------------------
$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) {
    Write-Host "[ERROR] Python not found. Install Python 3.11+ and add to PATH." -ForegroundColor Red
    exit 1
}
$pyVer = & python --version 2>&1
Write-Host "[OK] $pyVer" -ForegroundColor Green

# -- 2. Virtual environment ------------------------------------
$venvPath = Join-Path $root "backend\.venv"
$activateScript = Join-Path $venvPath "Scripts\Activate.ps1"

if (-not (Test-Path $venvPath)) {
    Write-Host "[SETUP] Creating virtual environment..." -ForegroundColor Yellow
    & python -m venv $venvPath
}

Write-Host "[OK] Activating virtual environment" -ForegroundColor Green
& $activateScript

# -- 3. Install dependencies -----------------------------------
if ($Install -or -not (Test-Path (Join-Path $venvPath "Lib"))) {
    Write-Host "[SETUP] Installing Python dependencies..." -ForegroundColor Yellow
    & pip install --upgrade pip --quiet
    & pip install -r (Join-Path $root "backend\requirements.txt") --quiet
    Write-Host "[OK] Dependencies installed" -ForegroundColor Green
}

# -- 4. .env check --------------------------------------------
$envFile = Join-Path $root ".env"
$envExample = Join-Path $root ".env.example"

if (-not (Test-Path $envFile)) {
    if (Test-Path $envExample) {
        Copy-Item $envExample $envFile
        Write-Host "[WARN] .env created from .env.example - edit it with your API keys before going live." -ForegroundColor Yellow
    } else {
        Write-Host "[WARN] No .env file found. Create one from .env.example." -ForegroundColor Yellow
    }
} else {
    Write-Host "[OK] .env loaded" -ForegroundColor Green
}

# -- 5. Check Redis -------------------------------------------
try {
    $tcp = New-Object System.Net.Sockets.TcpClient
    $tcp.Connect("127.0.0.1", 6379)
    $tcp.Close()
    Write-Host "[OK] Redis is running on port 6379" -ForegroundColor Green
} catch {
    Write-Host "[WARN] Redis not reachable on 6379 - event bus will be unavailable." -ForegroundColor Yellow
}

# -- 6. Check Ollama ------------------------------------------
try {
    $null = Invoke-RestMethod -Uri "http://localhost:11434/api/tags" -Method Get -TimeoutSec 3 -ErrorAction Stop
    Write-Host "[OK] Ollama is running" -ForegroundColor Green
} catch {
    Write-Host "[WARN] Ollama not reachable - local LLM features will be disabled." -ForegroundColor Yellow
}

# -- 7. Start FastAPI -----------------------------------------
Write-Host ""
Write-Host "Starting backend server..." -ForegroundColor Cyan

Set-Location $root

if ($Dev) {
    Write-Host "[DEV] Hot-reload enabled" -ForegroundColor Magenta
    & uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
} else {
    & uvicorn backend.main:app --host 0.0.0.0 --port 8000
}
