<#
.SYNOPSIS
  Stops the processes started by run-local.ps1.
#>
. "$PSScriptRoot\_common.ps1"
$RunDir = Join-Path $Root ".run"
Get-ChildItem $RunDir -Filter *.pid -ErrorAction SilentlyContinue | ForEach-Object {
    $procId = [int](Get-Content $_.FullName)
    Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
    Remove-Item $_.FullName
    Write-Host "stopped $($_.BaseName)"
}
