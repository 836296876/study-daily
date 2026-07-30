param(
    [string]$Python = "",
    [string]$Time = "08:00",
    [string]$TaskName = "Daily Paper Scout"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Config = Join-Path $ProjectRoot "config.toml"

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

if (-not (Test-Path -LiteralPath $Config)) {
    throw "config.toml was not found. Run the one-click setup first."
}

$PythonCommand = Get-Command $Python -ErrorAction Stop
$PythonPath = $PythonCommand.Source
$Arguments = "-m paper_scout --config `"$Config`" run"
$Action = New-ScheduledTaskAction `
    -Execute $PythonPath `
    -Argument $Arguments `
    -WorkingDirectory $ProjectRoot
$Trigger = New-ScheduledTaskTrigger -Daily -At $Time
$Settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "OpenCode and Zotero daily paper scout" `
    -Force | Out-Null

Write-Host "Daily task created: $TaskName at $Time"

