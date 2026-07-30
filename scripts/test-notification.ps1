param([ValidateSet(3, 4, 5)][int]$Priority = 4)

$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Python = Join-Path $ProjectRoot ".runtime\python\python.exe"
$Config = Join-Path $ProjectRoot "config.toml"

Write-Host "Daily Paper Scout - 通知测试" -ForegroundColor White
Write-Host ""

if (-not (Test-Path -LiteralPath $Python)) {
    throw "找不到程序的私有运行环境。请先双击 [一键配置.cmd] 完成安装。"
}
if (-not (Test-Path -LiteralPath $Config)) {
    throw "找不到 config.toml。请先双击 [一键配置.cmd] 完成安装。"
}

Write-Host "正在发送高优先级测试通知……"
Push-Location $ProjectRoot
try {
    & $Python -m paper_scout --config $Config test-notification --priority $Priority
    if ($LASTEXITCODE -ne 0) {
        throw "通知测试失败。请根据上面的错误信息检查配置。"
    }
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "[OK] 通知已发送" -ForegroundColor Green
Write-Host "请检查安卓手机顶部、下拉通知栏以及 ntfy 应用。"
Write-Host ""
Write-Host "如果 ntfy 应用内有消息，但手机顶部没有横幅：" -ForegroundColor Yellow
Write-Host "  长按 ntfy 图标 -> 应用信息 -> 通知 -> High priority"
Write-Host "  选择 [提醒]，并打开 [悬浮通知/在屏幕上弹出]。"
Write-Host "完整排查步骤请查看 README.md。"
