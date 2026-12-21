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
    Write-Host @"
Usage: .\run.ps1 [command] [arg] [-Port <port>] [-NoOpen] [-Help]

Commands:
  dev (default)   Start Go dev server with live local web/ assets (http://127.0.0.1:8765)
  build           Build Windows binary to dist\concept-map-studio.exe
  build-all       Build all release artifacts (Windows, macOS arm64/amd64, Linux amd64, sample zip)
  test            Run Go test suite
  release <tag>   Validate tests & git status, then create local annotated SemVer tag (e.g. v0.1.0)
  static          Rebuild standalone web/data.js via web/build.py
  help            Show this help

Switches:
  -Port <int>     Localhost port for dev server (default: 8765)
  -NoOpen         Do not automatically open the browser
  -Help           Show this help

Examples:
  .\run.ps1                   # Start dev server and open browser
  .\run.ps1 -NoOpen           # Start dev server without opening browser
  .\run.ps1 build-all         # Build full release matrix into dist\
  .\run.ps1 release v0.1.0    # Run tests and create local release tag v0.1.0
"@
}

function Resolve-Python {
    $venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
    if (Test-Path $venvPy) {
        return @{ File = $venvPy; PrefixArgs = @() }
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
    throw "Python not found (.venv\Scripts\python.exe, python, py -3, or uv)."
}

function Invoke-Dev {
    $url = "http://127.0.0.1:$Port"
    if (Get-Command go -ErrorAction SilentlyContinue) {
        $goArgs = @("run", "./cmd/studio", "-web-dir", "web", "-port", "$Port")
        if ($NoOpen) {
            $goArgs += "-no-open"
        }
        & go @goArgs
        exit $LASTEXITCODE
    }

    $py = Resolve-Python
    Write-Warning "Go not found; falling back to Python static server (native file picker and zip upload require Go)."
    if (-not $NoOpen) {
        Start-Process $url | Out-Null
    }
    $pyArgs = @($py.PrefixArgs + @("-m", "http.server", "$Port", "--bind", "127.0.0.1", "--directory", "web"))
    & $py.File @pyArgs
    exit $LASTEXITCODE
}

function Invoke-Build {
    New-Item -ItemType Directory -Force -Path "dist" | Out-Null
    & go build -trimpath -ldflags="-s -w" -o "dist\concept-map-studio.exe" ./cmd/studio
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
    Write-Host "Built dist\concept-map-studio.exe"
}

function Invoke-CrossGoBuild {
    param(
        [string]$GoOS,
        [string]$GoArch,
        [string]$OutPath
    )
    $prevOS = $env:GOOS
    $prevArch = $env:GOARCH
    $prevCgo = $env:CGO_ENABLED
    try {
        $env:GOOS = $GoOS
        $env:GOARCH = $GoArch
        $env:CGO_ENABLED = "0"
        & go build -trimpath -ldflags="-s -w" -o $OutPath ./cmd/studio
        if ($LASTEXITCODE -ne 0) {
            throw "go build failed for $GoOS/$GoArch (exit $LASTEXITCODE)"
        }
    } finally {
        $env:GOOS = $prevOS
        $env:GOARCH = $prevArch
        $env:CGO_ENABLED = $prevCgo
    }
}

function Invoke-BuildAll {
    if (-not (Get-Command go -ErrorAction SilentlyContinue)) {
        throw "Go is required for build-all."
    }
    New-Item -ItemType Directory -Force -Path "dist" | Out-Null

    Write-Host "Building Windows amd64 executable..."
    Invoke-CrossGoBuild -GoOS "windows" -GoArch "amd64" -OutPath "dist\concept-map-studio.exe"

    $launcherScript = "#!/usr/bin/env bash`ncd `"`$(dirname `"`$0`")`"`nexec ./concept-map-studio`n"
    foreach ($arch in @("arm64", "amd64")) {
        Write-Host "Building macOS $arch package..."
        $stageRoot = "dist\.stage-macos-$arch"
        $stageDir = Join-Path $stageRoot "concept-map-studio"
        $outZip = "dist\concept-map-studio-macos-$arch.zip"
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $stageRoot, $outZip
        New-Item -ItemType Directory -Force -Path $stageDir | Out-Null

        Invoke-CrossGoBuild -GoOS "darwin" -GoArch $arch -OutPath (Join-Path $stageDir "concept-map-studio")
        # Write LF line endings so macOS Terminal executes the .command launcher cleanly
        [System.IO.File]::WriteAllText(
            (Join-Path (Resolve-Path $stageDir) "Launch Concept Map Studio.command"),
            $launcherScript,
            (New-Object System.Text.UTF8Encoding($false))
        )
        Compress-Archive -Path $stageDir -DestinationPath $outZip -Force
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $stageRoot
    }

    Write-Host "Building Linux amd64 tarball..."
    $linuxStage = "dist\.stage-linux-amd64"
    $linuxTar = "dist\concept-map-studio-linux-amd64.tar.gz"
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $linuxStage, $linuxTar
    New-Item -ItemType Directory -Force -Path $linuxStage | Out-Null
    Invoke-CrossGoBuild -GoOS "linux" -GoArch "amd64" -OutPath (Join-Path $linuxStage "concept-map-studio")
    & tar.exe -czf $linuxTar -C $linuxStage concept-map-studio
    if ($LASTEXITCODE -ne 0) {
        throw "tar.exe failed packaging $linuxTar"
    }
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $linuxStage

    Write-Host "Packaging sample concept map..."
    $sampleStage = "dist\.stage-sample"
    $sampleDest = Join-Path $sampleStage "data-indexing-concept-map"
    $sampleZip = "dist\concept-map-sample.zip"
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $sampleStage, $sampleZip
    New-Item -ItemType Directory -Force -Path $sampleDest | Out-Null

    $srcRoot = (Resolve-Path "data-indexing-concept-map").Path
    Get-ChildItem -Path $srcRoot -Recurse -File | ForEach-Object {
        $rel = $_.FullName.Substring($srcRoot.Length).TrimStart('\', '/')
        $parts = $rel -split '[\\/]'
        $skip = $false
        foreach ($part in $parts) {
            if ($part.StartsWith(".") -or $part -eq "__pycache__") {
                $skip = $true
                break
            }
        }
        if (-not $skip -and -not $_.Name.EndsWith(".pyc")) {
            $target = Join-Path $sampleDest $rel
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
            Copy-Item -Path $_.FullName -Destination $target -Force
        }
    }
    Compress-Archive -Path $sampleDest -DestinationPath $sampleZip -Force
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $sampleStage

    Write-Host "`nRelease artifacts in dist\:"
    Get-Item @(
        "dist\concept-map-studio.exe",
        "dist\concept-map-studio-macos-arm64.zip",
        "dist\concept-map-studio-macos-amd64.zip",
        "dist\concept-map-studio-linux-amd64.tar.gz",
        "dist\concept-map-sample.zip"
    ) | Format-Table Name, @{ Label = "Size (MB)"; Expression = { [Math]::Round($_.Length / 1MB, 2) } } -AutoSize
}

function Invoke-Release {
    param([string]$Tag)
    if ([string]::IsNullOrWhiteSpace($Tag) -or $Tag -notmatch '^v\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$') {
        Write-Error "Usage: .\run.ps1 release <vX.Y.Z> (example: .\run.ps1 release v0.1.0)"
        exit 1
    }

    & git diff --quiet
    $unstaged = $LASTEXITCODE
    & git diff --cached --quiet
    $staged = $LASTEXITCODE
    if ($unstaged -ne 0 -or $staged -ne 0) {
        Write-Error "Working tree has uncommitted tracked changes. Commit or stash them before releasing."
        exit 1
    }

    & git rev-parse -q --verify "refs/tags/$Tag" 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) {
        Write-Error "Git tag '$Tag' already exists locally."
        exit 1
    }

    & go test ./...
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    & git tag -a $Tag -m "Release $Tag"
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
    Write-Host "Created local annotated tag $Tag."
    Write-Host "Run this command to publish the release:"
    Write-Host "  git push origin $Tag"
}

if ($Help -or $Command -eq "help") {
    Show-Usage
    exit 0
}

switch ($Command) {
    "dev" { Invoke-Dev }
    "build" { Invoke-Build }
    "build-all" { Invoke-BuildAll }
    "test" {
        & go test -v ./...
        exit $LASTEXITCODE
    }
    "release" { Invoke-Release -Tag $Arg }
    "static" {
        $py = Resolve-Python
        $pyArgs = @($py.PrefixArgs + @("web/build.py"))
        & $py.File @pyArgs
        exit $LASTEXITCODE
    }
}
