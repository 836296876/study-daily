param([string]$Python = "")

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path

if (-not $Python) {
    $EmbeddedPython = Join-Path $ProjectRoot ".runtime\python\python.exe"
    if (Test-Path -LiteralPath $EmbeddedPython) {
        $Python = $EmbeddedPython
    } elseif (Get-Command "py" -ErrorAction SilentlyContinue) {
        $Python = "py"
    } elseif (Get-Command "python" -ErrorAction SilentlyContinue) {
        $Python = "python"
    } else {
        throw "Python was not found. Run the one-click setup first."
    }
}

Push-Location $ProjectRoot
try {
    & $Python -m paper_scout --config config.toml run --include-seen
} finally {
    Pop-Location
}

