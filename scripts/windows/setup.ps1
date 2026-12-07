<#
.SYNOPSIS
  One-time setup on Windows: Python virtual environment, Python packages, frontend packages and the .env file.
.EXAMPLE
  .\scripts\windows\setup.ps1
#>
. "$PSScriptRoot\_common.ps1"
Set-Location $Root

Write-Host "== Checking Python" -ForegroundColor Cyan
$launcher = $null
if (Get-Command py -ErrorAction SilentlyContinue) { $launcher = "py" }
elseif (Get-Command python -ErrorAction SilentlyContinue) { $launcher = "python" }
else { throw "Python is not installed. Install Python 3.12 or newer from https://www.python.org/downloads/ (tick 'Add python.exe to PATH')." }
$ver = & $launcher -c "import sys; print('%d.%d' % sys.version_info[:2])"
if ([version]$ver -lt [version]"3.12") { throw "Python $ver found, but 3.12 or newer is required." }
Write-Host "Python $ver OK"

if (-not (Test-Path $VenvPy)) {
    Write-Host "== Creating virtual environment .venv" -ForegroundColor Cyan
    Invoke-Checked $launcher @("-m", "venv", ".venv")
}

Write-Host "== Installing Python packages (takes a few minutes the first time)" -ForegroundColor Cyan
Invoke-Checked $VenvPy @("-m", "pip", "install", "--upgrade", "pip")
Invoke-Checked $VenvPy @("-m", "pip", "install", "-e", "libs\insurance_common", "bcrypt", "httpx", "pytest", "pytest-cov", "ruff", "pyyaml")

Write-Host "== Checking Node.js" -ForegroundColor Cyan
if (Get-Command npm.cmd -ErrorAction SilentlyContinue) {
    Push-Location (Join-Path $Root "frontend")
    try { Invoke-Checked "npm.cmd" @("install", "--no-audit", "--no-fund") } finally { Pop-Location }
} else {
    Write-Warning "Node.js not found - skipping frontend packages. Install Node.js 22 LTS from https://nodejs.org/ if you want to run the UI without Docker."
}

if (-not (Test-Path (Join-Path $Root ".env"))) {
    Copy-Item (Join-Path $Root "config\env\.env.dev.example") (Join-Path $Root ".env")
    Write-Host "Created .env from config\env\.env.dev.example (edit the passwords if you like)."
}
Write-Host "`nSetup complete." -ForegroundColor Green
