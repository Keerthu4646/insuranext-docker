#Requires -Version 7.2
[CmdletBinding()]
param(
    [ValidateSet('auth-service', 'customer-service', 'premium-service', 'policy-service', 'payment-service',
                 'notification-service', 'admin-service', 'document-service', 'gateway', 'frontend')]
    [string[]] $Service,
    [string] $Registry = $(if ($env:REGISTRY) { $env:REGISTRY } else { 'insurance' }),
    [string] $Version = $env:VERSION,
    [switch] $Push,
    [string[]] $ExtraBuildArgs = @()
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Invoke-Docker {
    docker @args
    if ($LASTEXITCODE -ne 0) { throw "docker $($args -join ' ') failed with exit code $LASTEXITCODE" }
}

$all = @('auth-service', 'customer-service', 'premium-service', 'policy-service', 'payment-service',
         'notification-service', 'admin-service', 'document-service', 'gateway', 'frontend')

Push-Location (Join-Path $PSScriptRoot '..' '..')
try {
    if (-not $Version) {
        $m = Select-String -Path 'libs/insurance_common/pyproject.toml' -Pattern '^version = "(.+)"' | Select-Object -First 1
        $Version = $m.Matches[0].Groups[1].Value
    }
    $revision = 'local'
    try { $sha = git rev-parse --short HEAD 2>$null; if ($LASTEXITCODE -eq 0 -and $sha) { $revision = $sha.Trim() } } catch { }
    $buildDate = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
    $targets = if ($Service) { $Service } else { $all }

    foreach ($svc in $targets) {
        if ($svc -eq 'frontend') { $context = 'frontend'; $dockerfile = 'frontend/Dockerfile' }
        else { $context = '.'; $dockerfile = "services/$svc/Dockerfile" }
        if (-not (Test-Path $dockerfile)) { throw "Dockerfile not found: $dockerfile" }
        $image = "$Registry/$svc"
        Write-Host "==> building ${image}:$Version" -ForegroundColor Cyan
        $buildArgs = @('build') + $ExtraBuildArgs + @(
            '-f', $dockerfile,
            '--build-arg', "VERSION=$Version", '--build-arg', "REVISION=$revision", '--build-arg', "BUILD_DATE=$buildDate",
            '-t', "${image}:$Version", '-t', "${image}:$revision", '-t', "${image}:latest",
            $context)
        Invoke-Docker @buildArgs
        if ($Push) { foreach ($tag in $Version, $revision, 'latest') { Invoke-Docker push "${image}:$tag" } }
    }
    Write-Host "`nBuilt images:" -ForegroundColor Green
    Invoke-Docker image ls --filter "reference=$Registry/*" --format 'table {{.Repository}}\t{{.Tag}}\t{{.ID}}\t{{.Size}}'
}
finally { Pop-Location }