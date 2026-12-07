<#
.SYNOPSIS
  Stop the Docker stack. Use -Reset to also delete all data (databases, Redis, signing key).
.EXAMPLE
  .\scripts\windows\docker-down.ps1
  .\scripts\windows\docker-down.ps1 -Reset
#>
param([switch]$Reset)
. "$PSScriptRoot\_common.ps1"
Set-Location $Root
if ($Reset) { Invoke-Checked "docker" @("compose", "down", "-v") } else { Invoke-Checked "docker" @("compose", "down") }
