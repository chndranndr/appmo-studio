<#
.SYNOPSIS
  Launch APPMO Studio FastAPI backend (:8000) and Vite frontend (:5173) together.
#>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

Write-Host "Starting APPMO Studio API on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
$apiProc = Start-Process -FilePath "uv" `
    -ArgumentList "run", "uvicorn", "app.main:app", "--reload", "--port", "8000" `
    -WorkingDirectory (Join-Path $Root "services\api") `
    -PassThru

Write-Host "Starting APPMO Studio Web UI on http://127.0.0.1:5173 ..." -ForegroundColor Yellow
$webProc = Start-Process -FilePath "pnpm" `
    -ArgumentList "run", "dev" `
    -WorkingDirectory (Join-Path $Root "apps\web") `
    -PassThru

Write-Host "Both servers launched (API PID=$($apiProc.Id), Web PID=$($webProc.Id)). Press Enter to stop both." -ForegroundColor Green
Read-Host | Out-Null

Stop-Process -Id $apiProc.Id, $webProc.Id -Force -ErrorAction SilentlyContinue
Write-Host "Stopped APPMO Studio servers." -ForegroundColor Yellow
