<#
.SYNOPSIS
  Runs all 8 services + the gateway as background processes on Windows (no Docker).
  Needs PostgreSQL (databases from create-databases.ps1) and Redis/Memurai on port 6379.
.EXAMPLE
  .\scripts\windows\run-local.ps1
#>
param(
    [string]$PgUser = "insurance",
    [string]$PgPassword = "insurance",
    [string]$PgHost = "localhost",
    [int]$PgPort = 5432,
    [string]$RedisUrl = "redis://127.0.0.1:6379/0",
    [string]$AdminEmail = "admin@insuranext.example",
    [string]$AdminPassword = "ChangeMe-Admin1"
)
. "$PSScriptRoot\_common.ps1"
Assert-Venv
$RunDir = Join-Path $Root ".run"
New-Item -ItemType Directory -Force -Path $RunDir | Out-Null
if (Get-ChildItem $RunDir -Filter *.pid -ErrorAction SilentlyContinue) {
    Write-Warning "Services seem to be running already. Stopping them first."
    & "$PSScriptRoot\stop-local.ps1"
}

$ports = [ordered]@{ auth = 8001; customer = 8002; premium = 8003; policy = 8004; payment = 8005; notification = 8006; admin = 8007; document = 8008; claims = 8009 }

# Settings shared by every service (child processes inherit these environment variables).
$env:ENVIRONMENT = "dev"
$env:REDIS_URL = $RedisUrl
$env:AUTH_JWKS_URL = "http://127.0.0.1:8001/auth/.well-known/jwks.json"
$env:CUSTOMER_SERVICE_URL = "http://127.0.0.1:8002"
$env:PREMIUM_SERVICE_URL = "http://127.0.0.1:8003"
$env:POLICY_SERVICE_URL = "http://127.0.0.1:8004"

foreach ($svc in $ports.Keys) {
    $dir = Join-Path $Root "services\$svc-service"
    $env:SERVICE_NAME = "$svc-service"
    $env:DATABASE_URL = "postgresql+psycopg://${PgUser}:${PgPassword}@${PgHost}:${PgPort}/${svc}_db"
    if ($svc -eq "auth") {
        $env:BOOTSTRAP_ADMIN_EMAIL = $AdminEmail
        $env:BOOTSTRAP_ADMIN_PASSWORD = $AdminPassword
    } else {
        Remove-Item Env:BOOTSTRAP_ADMIN_EMAIL, Env:BOOTSTRAP_ADMIN_PASSWORD -ErrorAction SilentlyContinue
    }
    Write-Host "== $svc-service: migrating ${svc}_db and starting on port $($ports[$svc])" -ForegroundColor Cyan
    Push-Location $dir
    try { Invoke-Checked $VenvPy @("-m", "alembic", "upgrade", "head") } finally { Pop-Location }
    $proc = Start-Process -FilePath $VenvPy -WorkingDirectory $dir -WindowStyle Hidden -PassThru `
        -ArgumentList @("-m", "uvicorn", "app.main:create_app", "--factory", "--host", "127.0.0.1", "--port", "$($ports[$svc])") `
        -RedirectStandardOutput (Join-Path $RunDir "$svc.log") -RedirectStandardError (Join-Path $RunDir "$svc.err.log")
    Set-Content -Path (Join-Path $RunDir "$svc.pid") -Value $proc.Id
}
Remove-Item Env:DATABASE_URL, Env:BOOTSTRAP_ADMIN_EMAIL, Env:BOOTSTRAP_ADMIN_PASSWORD -ErrorAction SilentlyContinue

foreach ($svc in $ports.Keys) {
    if (-not (Wait-Http "http://127.0.0.1:$($ports[$svc])/health/live" 60)) {
        throw "$svc-service did not start. See .run\$svc.err.log"
    }
}

Write-Host "== gateway: starting on port 8080" -ForegroundColor Cyan
$env:SERVICE_NAME = "api-gateway"
$env:ROUTES = '{"auth":"http://127.0.0.1:8001","customers":"http://127.0.0.1:8002","premium":"http://127.0.0.1:8003","quotes":"http://127.0.0.1:8004","policies":"http://127.0.0.1:8004","payments":"http://127.0.0.1:8005","notifications":"http://127.0.0.1:8006","admin":"http://127.0.0.1:8007","documents":"http://127.0.0.1:8008","claims":"http://127.0.0.1:8009"}'
$gw = Start-Process -FilePath $VenvPy -WorkingDirectory (Join-Path $Root "services\gateway") -WindowStyle Hidden -PassThru `
    -ArgumentList @("-m", "uvicorn", "app.main:create_app", "--factory", "--host", "127.0.0.1", "--port", "8080") `
    -RedirectStandardOutput (Join-Path $RunDir "gateway.log") -RedirectStandardError (Join-Path $RunDir "gateway.err.log")
Set-Content -Path (Join-Path $RunDir "gateway.pid") -Value $gw.Id

if (Wait-Http "http://127.0.0.1:8080/health/ready" 60) {
    Write-Host "`nAll services running. Gateway: http://localhost:8080" -ForegroundColor Green
    Write-Host "Start the web app:  cd frontend ; npm.cmd run dev   (then open http://localhost:5173)"
    Write-Host "Logs: .run\*.log    Stop: .\scripts\windows\stop-local.ps1"
} else {
    throw "Gateway is not ready. Check .run\*.err.log"
}
