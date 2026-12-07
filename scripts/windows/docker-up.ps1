<#
.SYNOPSIS
  Build and start the whole platform with Docker Desktop.
.EXAMPLE
  .\scripts\windows\docker-up.ps1
#>
. "$PSScriptRoot\_common.ps1"
Set-Location $Root
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw "Docker is not installed. Install Docker Desktop: https://www.docker.com/products/docker-desktop" }
$ErrorActionPreference = "Continue"
docker info *> $null
$dockerOk = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = "Stop"
if (-not $dockerOk) { throw "Docker Desktop is not running. Start it and wait until it says 'Engine running'." }
if (-not (Test-Path ".env")) {
    Copy-Item "config\env\.env.dev.example" ".env"
    Write-Host "Created .env from the dev example."
}
Write-Host "== Building and starting containers (first time: 5-10 minutes)" -ForegroundColor Cyan
Invoke-Checked "docker" @("compose", "up", "-d", "--build", "--wait", "--wait-timeout", "600")
docker compose ps
Write-Host "`nWeb app:        http://localhost:3000" -ForegroundColor Green
Write-Host "Gateway health: http://localhost:8080/health/ready" -ForegroundColor Green
