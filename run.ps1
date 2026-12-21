# <~>
# Native Windows PowerShell counterpart to `./run.sh`. Launches Concept Map Studio
# in one command (`.\run.ps1`) with auto-open enabled by default, and provides
# matching `build`, `build-all`, `test`, `release`, and `static` subcommands.
# <~>
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet("dev", "build", "build-all", "test", "release", "static", "help")]
    [string]$Command = "dev",
    [Parameter(Position = 1)]
    [string]$Arg = "",
    [int]$Port = 8765,
    [switch]$NoOpen,
    [switch]$Help
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Show-Usage {
    # print concise PowerShell usage table matching run.sh commands and switches (-Port, -NoOpen, -Help)
}

function Resolve-Python {
    # probe Python in order: .venv\Scripts\python.exe, python, py -3, uv run python
    # return hashtable @{ File = ...; PrefixArgs = @(...) } or throw clear error if missing
}

function Invoke-Dev {
    # build URL http://127.0.0.1:$Port
    # if go is available on PATH
        # run `go run ./cmd/studio -web-dir web -port $Port` (adding -no-open only when $NoOpen is set)
        # exit with $LASTEXITCODE
    # else
        # call Resolve-Python
        # unless $NoOpen is set, open $url via Start-Process
        # serve web/ via Python `-m http.server $Port --bind 127.0.0.1 --directory web`
}

function Invoke-Build {
    # ensure dist/ exists
    # run `go build -trimpath -ldflags="-s -w" -o dist\concept-map-studio.exe ./cmd/studio`
    # print built binary path
}

function Invoke-BuildAll {
    # ensure dist/ exists and cross-compile Windows .exe
    # build macOS arm64/amd64 binaries and package with Launch Concept Map Studio.command using Compress-Archive
    # build Linux amd64 binary and package into dist\concept-map-studio-linux-amd64.tar.gz via tar.exe
    # package data-indexing-concept-map into dist\concept-map-sample.zip excluding dotfiles and __pycache__
    # print summary table of generated dist/ artifacts
}

function Invoke-Release {
    param([string]$Tag)
    # validate $Tag matches ^v\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$
    # verify clean git status and that tag does not already exist
    # run `go test ./...` and abort on failure
    # create annotated tag `git tag -a $Tag -m "Release $Tag"`
    # print `git push origin $Tag` instruction
}

# if $Help or $Command is "help", call Show-Usage and exit 0
# dispatch $Command to Invoke-Dev, Invoke-Build, Invoke-BuildAll, `go test -v ./...`, Invoke-Release, or `web/build.py`
