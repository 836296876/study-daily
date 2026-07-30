$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$ConfigPath = Join-Path $ProjectRoot "config.toml"
$JournalPath = Join-Path $ProjectRoot "journals.toml"

if (-not (Test-Path -LiteralPath $ConfigPath)) {
    throw "找不到 config.toml。请先双击 [一键配置.cmd]。"
}

$ConfigText = Get-Content -Raw -Encoding UTF8 -LiteralPath $ConfigPath
if ($ConfigText -notmatch '(?m)^journals_file\s*=\s*"journals\.toml"\s*$') {
    $JournalPath = $ConfigPath
}

Start-Process notepad.exe -ArgumentList "`"$JournalPath`""
