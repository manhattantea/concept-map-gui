[CmdletBinding()]
param(
    [int]$Port = 8765,
    [switch]$Open,
    [switch]$Help
)

$ErrorActionPreference = "Stop"

$forwardParams = @{
    Command = "dev"
    Port    = $Port
}
if ($Help) {
    $forwardParams.Help = $true
}
if ($PSBoundParameters.ContainsKey("Open") -and -not $Open) {
    $forwardParams.NoOpen = $true
}

& "$PSScriptRoot\run.ps1" @forwardParams
exit $LASTEXITCODE
