param(
  [ValidateSet("simulated", "nodemcu_http")]
  [string]$GatewayMode = "simulated",
  [string]$NodeMcuUrl = "http://127.0.0.1:8090",
  [switch]$StartHttpSimulator
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $Root "backend"
$FrontendDir = Join-Path $Root "frontend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
  Write-Host "Creating Python virtual environment..." -ForegroundColor Cyan
  python -m venv (Join-Path $BackendDir ".venv")
  & $VenvPython -m pip install -r (Join-Path $BackendDir "requirements.txt")
}

$env:AEGIS_SAFETY_MINIMUM_OPERATING_TEMPERATURE_C = "0"
$env:AEGIS_SAFETY_MAXIMUM_OPERATING_TEMPERATURE_C = "85"
$env:AEGIS_SAFETY_MAXIMUM_STATE_AGE_SECONDS = "120"
$env:AEGIS_AUTH_ENABLED = "true"
if (-not $env:AEGIS_AUTH_JWT_SIGNING_SECRET) {
  $env:AEGIS_AUTH_JWT_SIGNING_SECRET = "local-dev-aegis-jwt-secret-key-at-least-32-chars"
}
$env:AEGIS_AUTH_JWT_ISSUER = "project-aegis"
$env:AEGIS_AUTH_JWT_AUDIENCE = "project-aegis-console"
$env:AEGIS_AUTH_ACCESS_TOKEN_EXPIRY_MINUTES = "60"
$env:AEGIS_GATEWAY_MODE = $GatewayMode
$env:AEGIS_GATEWAY_NODEMCU_BASE_URL = $NodeMcuUrl

Push-Location $BackendDir
try {
  Write-Host "Seeding demo operators and devices..." -ForegroundColor Cyan
  & $VenvPython -m app.cli.seed_demo
} finally {
  Pop-Location
}

if ($StartHttpSimulator) {
  Write-Host "Starting Virtual NodeMCU HTTP Simulator on port 8090..." -ForegroundColor Yellow
  Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$BackendDir'; .\.venv\Scripts\python.exe -m app.cli.nodemcu_simulator --port 8090"
}

Write-Host "Starting FastAPI backend on http://localhost:8000..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$BackendDir'; `$env:AEGIS_SAFETY_MINIMUM_OPERATING_TEMPERATURE_C='0'; `$env:AEGIS_SAFETY_MAXIMUM_OPERATING_TEMPERATURE_C='85'; `$env:AEGIS_SAFETY_MAXIMUM_STATE_AGE_SECONDS='120'; `$env:AEGIS_AUTH_ENABLED='true'; `$env:AEGIS_AUTH_JWT_SIGNING_SECRET='$($env:AEGIS_AUTH_JWT_SIGNING_SECRET)'; `$env:AEGIS_AUTH_JWT_ISSUER='project-aegis'; `$env:AEGIS_AUTH_JWT_AUDIENCE='project-aegis-console'; `$env:AEGIS_AUTH_ACCESS_TOKEN_EXPIRY_MINUTES='60'; `$env:AEGIS_GATEWAY_MODE='$GatewayMode'; `$env:AEGIS_GATEWAY_NODEMCU_BASE_URL='$NodeMcuUrl'; .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000"

Write-Host "Starting Vite frontend on http://localhost:3000..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$FrontendDir'; npm run dev"
