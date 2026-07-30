param([int]$SampleSize = 0)

$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Python = Join-Path $ProjectRoot ".runtime\python\python.exe"
$Config = Join-Path $ProjectRoot "config.toml"

Write-Host "Daily Paper Scout - 评分校准" -ForegroundColor White
Write-Host ""
Write-Host "校准论文不限制为当天发表；程序会分时间段向前搜索。"
Write-Host "如果 AI 初筛后题目不足，会自动继续搜索更早的论文，直到数量足够。"
Write-Host "期刊缺少 Crossref 摘要时，会尝试从 DOI 或出版社页面核实并补全。"
Write-Host "无法核实、没有完整摘要或与研究画像明显无关的论文不会展示。"
Write-Host "校准默认完全不搜索 arXiv；每日论文推送中的 arXiv 设置不受影响。"
Write-Host "AI 初筛阶段不翻译长摘要，只为最终入选的题目生成中文翻译。"
Write-Host "批次输出异常时会自动拆小重试；单篇仍失败会跳过，不会终止整轮。"
Write-Host "搜索和 AI 处理会使用模型额度，可能需要较长时间；每个来源、批次和轮次都会显示用时。"
Write-Host "AI 会同时在后台评分，但答题时不会显示分数，以免影响你的判断。"
Write-Host "答题选项：y=推送，n=不推送，s=跳过本篇，q=结束本轮。"
Write-Host "写入新阈值前会再次征求确认，并自动备份旧配置。"
Write-Host ""

while ($true) {
    $Answer = (Read-Host "继续吗？[Y/n]").Trim().ToLowerInvariant()
    if (-not $Answer -or $Answer -in @("y", "yes")) {
        break
    }
    if ($Answer -in @("n", "no")) {
        Write-Host "已取消。"
        exit 0
    }
    Write-Host "请输入 y、n，或直接回车。" -ForegroundColor Yellow
}
if (-not (Test-Path -LiteralPath $Python)) {
    throw "找不到私有运行环境。请先双击 [一键配置.cmd]。"
}
if (-not (Test-Path -LiteralPath $Config)) {
    throw "找不到 config.toml。请先双击 [一键配置.cmd]。"
}

$Arguments = @(
    "-m", "paper_scout",
    "--config", $Config,
    "calibrate"
)
if ($SampleSize -gt 0) {
    $Arguments += @("--sample-size", $SampleSize)
}

Push-Location $ProjectRoot
try {
    & $Python @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "评分校准没有完成。请查看上面的原因。"
    }
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "[OK] 评分校准完成" -ForegroundColor Green
