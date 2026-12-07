<#
.SYNOPSIS
  Black-box test of the whole purchase journey through the gateway (works for Docker or run-local).
.EXAMPLE
  .\scripts\windows\smoke.ps1
  .\scripts\windows\smoke.ps1 -AdminPassword "MyOwnPassword1"
#>
param(
    [string]$BaseUrl = "http://localhost:8080",
    [string]$AdminEmail = "admin@insuranext.example",
    [string]$AdminPassword = "ChangeMe-Admin1"
)
. "$PSScriptRoot\_common.ps1"
Assert-Venv
Invoke-Checked $VenvPy @((Join-Path $Root "scripts\smoke_e2e.py"), "--base-url", $BaseUrl, "--admin-email", $AdminEmail, "--admin-password", $AdminPassword)
