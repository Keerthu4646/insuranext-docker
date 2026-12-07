<#
.SYNOPSIS
  Runs everything CI runs (except Docker images and Helm): lint, secret scan, architecture checks,
  OpenAPI drift, all service tests, end-to-end test and frontend checks. Same as "make verify".
.EXAMPLE
  .\scripts\windows\verify.ps1
#>
param([switch]$SkipFrontend)
. "$PSScriptRoot\_common.ps1"
Assert-Venv
Set-Location $Root
$failed = New-Object System.Collections.Generic.List[string]

function Step {
    param([string]$Name, [string]$Dir, [string]$File, [string[]]$Arguments)
    Write-Host "`n== $Name" -ForegroundColor Cyan
    Push-Location $Dir
    try {
        & $File @Arguments
        if ($LASTEXITCODE -ne 0) { $failed.Add($Name) }
    } finally { Pop-Location }
}

Step "ruff lint" $Root $VenvPy @("-m", "ruff", "check", ".")
Step "ruff format" $Root $VenvPy @("-m", "ruff", "format", "--check", ".")
Step "secret scan" $Root $VenvPy @("harness\check_secrets.py")
Step "architecture checks" $Root $VenvPy @("harness\check_architecture.py")
Step "OpenAPI drift" $Root $VenvPy @("scripts\export_openapi.py", "--check")
foreach ($svc in @("auth", "customer", "premium", "policy", "payment", "notification", "admin", "document", "claims")) {
    Step "tests: $svc-service" (Join-Path $Root "services\$svc-service") $VenvPy @("-m", "pytest", "-q", "-p", "no:logging")
}
Step "tests: gateway" (Join-Path $Root "services\gateway") $VenvPy @("-m", "pytest", "-q", "-p", "no:logging")
Step "end-to-end" $Root $VenvPy @("-m", "pytest", "-q", "-p", "no:logging", "tests\e2e")

if (-not $SkipFrontend) {
    $fe = Join-Path $Root "frontend"
    if (-not (Test-Path (Join-Path $fe "node_modules"))) { Step "frontend install" $fe "npm.cmd" @("install", "--no-audit", "--no-fund") }
    Step "frontend lint" $fe "npm.cmd" @("run", "lint")
    Step "frontend typecheck" $fe "npm.cmd" @("run", "typecheck")
    Step "frontend tests" $fe "npm.cmd" @("test")
    Step "frontend build" $fe "npm.cmd" @("run", "build")
}

if ($failed.Count -gt 0) {
    Write-Host "`nFAILED: $($failed -join ', ')" -ForegroundColor Red
    exit 1
}
Write-Host "`nALL CHECKS PASSED" -ForegroundColor Green
