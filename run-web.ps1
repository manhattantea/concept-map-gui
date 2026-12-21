# <~>
# Thin compatibility wrapper forwarding `.\run-web.ps1` to `.\run.ps1`.
# Preserves legacy `-Port`, `-Open`, and `-Help` switches without duplicating logic.
# <~>
[CmdletBinding()]
param(
    [int]$Port = 8765,
    [switch]$Open,
    [switch]$Help
)

$ErrorActionPreference = "Stop"
# forward to "$PSScriptRoot\run.ps1" with -Command dev -Port $Port
# map legacy switches: pass -Help if set; pass -NoOpen only when legacy -Open was explicitly false
# exit with $LASTEXITCODE
