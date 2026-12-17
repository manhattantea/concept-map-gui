[CmdletBinding()]
param(
    [int]$Port = 8765,
    [switch]$Open,
    [switch]$Help
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if ($Help) {
    @"
Usage: .\run-web.ps1 [-Port 8765] [-Open] [-Help]

Starts the Concept Map web server in the foreground.
Uses Go (./cmd/studio) when available, otherwise falls back to Python's http.server.
Run .\run-bridge.ps1 in a second terminal for OpenIDEA Div Inspector live mode.
"@
    exit 0
}

function Resolve-Python {
    if (Test-Path ".venv\Scripts\python.exe") {
        return @{ File = (Resolve-Path ".venv\Scripts\python.exe").Path; PrefixArgs = @() }
    }
    if (Get-Command python -ErrorAction SilentlyContinue) {
        return @{ File = "python"; PrefixArgs = @() }
    }
    if (Get-Command py -ErrorAction SilentlyContinue) {
        return @{ File = "py"; PrefixArgs = @("-3") }
    }
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        return @{ File = "uv"; PrefixArgs = @("run", "python") }
    }
    throw "Python not found (.venv\Scripts\python.exe, python, py, or uv)."
}

$url = "http://127.0.0.1:$Port"

if (Get-Command go -ErrorAction SilentlyContinue) {
    Write-Host "Starting Go dev server on $url ..."
    $goArgs = @("run", "./cmd/studio", "-web-dir", "web", "-port", "$Port")
    if (-not $Open) { $goArgs += "-no-open" }
    & go @goArgs
    exit $LASTEXITCODE
}

$py = Resolve-Python
Write-Host "Go not found; serving web/ via Python on $url ..."
if ($Open) {
    Start-Process $url
}
& $py.File @($py.PrefixArgs + @("-m", "http.server", "$Port", "--bind", "127.0.0.1", "--directory", "web"))
exit $LASTEXITCODE
