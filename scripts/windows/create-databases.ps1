<#
.SYNOPSIS
  Creates the 'insurance' database user and the 9 service databases in a local PostgreSQL (non-Docker run).
  You will be asked for the password of the 'postgres' superuser you chose when installing PostgreSQL.
.EXAMPLE
  .\scripts\windows\create-databases.ps1
#>
param([string]$PgHost = "localhost", [int]$PgPort = 5432, [string]$SuperUser = "postgres")
. "$PSScriptRoot\_common.ps1"
$psql = (Get-Command psql -ErrorAction SilentlyContinue).Source
if (-not $psql) {
    $psql = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\psql.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
}
if (-not $psql) { throw "psql.exe not found. Install PostgreSQL 16 from https://www.postgresql.org/download/windows/" }
Write-Host "Using $psql"
Invoke-Checked $psql @("-h", $PgHost, "-p", "$PgPort", "-U", $SuperUser, "-v", "ON_ERROR_STOP=0", "-f", (Join-Path $Root "scripts\create_databases.sql"))
Write-Host "Databases ready (errors saying 'already exists' are fine)." -ForegroundColor Green
