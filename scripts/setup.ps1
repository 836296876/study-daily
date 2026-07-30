param(
    [switch]$NonInteractive,
    [switch]$DisableNotifications,
    [switch]$SkipProfile,
    [switch]$SkipTask,
    [switch]$SkipDailyRun,
    [string]$DailyTime = "08:00"
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$ConfigPath = Join-Path $ProjectRoot "config.toml"
$ConfigExamplePath = Join-Path $ProjectRoot "config.example.toml"
$JournalsPath = Join-Path $ProjectRoot "journals.toml"
$JournalsExamplePath = Join-Path $ProjectRoot "journals.example.toml"
$OpenCodeConfigPath = Join-Path $ProjectRoot "opencode.json"
$ProfilePath = Join-Path $ProjectRoot "data\research-profile.md"
$TestNotificationLauncherPath = Join-Path $ProjectRoot "测试通知.cmd"
$CalibrationLauncherPath = Join-Path $ProjectRoot "校准评分.cmd"
$JournalEditorLauncherPath = Join-Path $ProjectRoot "编辑关注期刊.cmd"
$RuntimeRoot = Join-Path $ProjectRoot ".runtime"
$PythonRoot = Join-Path $RuntimeRoot "python"
$PythonExe = Join-Path $PythonRoot "python.exe"
$PythonVersion = "3.13.14"
$PythonArchiveUrl = "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-amd64.zip"
$PythonSha256 = "90b4e5b9898b72d744650524bff92377c367f44bd5fbd09e3148656c080ad907"

function Write-Step([string]$Text) {
    Write-Host ""
    Write-Host "==> $Text" -ForegroundColor Cyan
}

function Write-Ok([string]$Text) {
    Write-Host "[OK] $Text" -ForegroundColor Green
}

function Write-PlainUtf8([string]$Path, [string]$Text) {
    $Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [IO.File]::WriteAllText($Path, $Text, $Utf8NoBom)
}

function Write-TestNotificationLauncher {
    $Lines = @(
        "@echo off",
        "chcp 65001 >nul",
        "title Daily Paper Scout Notification Test",
        'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\test-notification.ps1"',
        "echo.",
        "pause"
    )
    $Text = ($Lines -join [Environment]::NewLine) + [Environment]::NewLine
    [IO.File]::WriteAllText(
        $TestNotificationLauncherPath,
        $Text,
        [Text.Encoding]::ASCII
    )

    $CalibrationLines = @(
        "@echo off",
        "chcp 65001 >nul",
        "title Daily Paper Scout Score Calibration",
        'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\calibrate.ps1"',
        "echo.",
        "pause"
    )
    [IO.File]::WriteAllText(
        $CalibrationLauncherPath,
        (($CalibrationLines -join [Environment]::NewLine) + [Environment]::NewLine),
        [Text.Encoding]::ASCII
    )

    $EditorLines = @(
        "@echo off",
        "chcp 65001 >nul",
        'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\edit-journals.ps1"',
        "echo.",
        "pause"
    )
    [IO.File]::WriteAllText(
        $JournalEditorLauncherPath,
        (($EditorLines -join [Environment]::NewLine) + [Environment]::NewLine),
        [Text.Encoding]::ASCII
    )
}

function Read-Default([string]$Prompt, [string]$Default) {
    if ($NonInteractive) {
        return $Default
    }
    $Value = Read-Host "$Prompt [$Default]"
    if ([string]::IsNullOrWhiteSpace($Value)) {
        return $Default
    }
    return $Value.Trim()
}

function Read-YesNo([string]$Prompt, [bool]$Default) {
    if ($NonInteractive) {
        return $Default
    }
    $Hint = if ($Default) { "Y/n" } else { "y/N" }
    while ($true) {
        $Value = (Read-Host "$Prompt [$Hint]").Trim().ToLowerInvariant()
        if (-not $Value) {
            return $Default
        }
        if ($Value -in @("y", "yes")) {
            return $true
        }
        if ($Value -in @("n", "no")) {
            return $false
        }
        Write-Host "输入无法识别。请输入 y（是）或 n（否），直接回车使用默认选项。" `
            -ForegroundColor Yellow
    }
}

function Read-DailyTime([string]$Default) {
    while ($true) {
        $Value = Read-Default "Daily run time (24-hour format)" $Default
        $ParsedTime = [datetime]::MinValue
        $Valid = [datetime]::TryParseExact(
            $Value,
            "HH:mm",
            [Globalization.CultureInfo]::InvariantCulture,
            [Globalization.DateTimeStyles]::None,
            [ref]$ParsedTime
        )
        if ($Valid) {
            return $Value
        }
        if ($NonInteractive) {
            throw "Invalid -DailyTime '$Value'. Use HH:mm, for example 08:00."
        }
        Write-Host "时间格式不正确。请使用 24 小时制 HH:mm，例如 08:00、13:30 或 23:05。" `
            -ForegroundColor Yellow
        Write-Host "刚才的输入不会终止安装，请重新输入。" -ForegroundColor Yellow
    }
}

function Read-RetryOrQuit([string]$Prompt) {
    if ($NonInteractive) {
        return $false
    }
    while ($true) {
        $Value = (Read-Host "${Prompt}（完成后按 Enter 重新检查；输入 q 退出）").Trim()
        if (-not $Value) {
            return $true
        }
        if ($Value.ToLowerInvariant() -in @("q", "quit", "exit")) {
            return $false
        }
        Write-Host "请输入 q 退出，或直接按 Enter 重新检查。" -ForegroundColor Yellow
    }
}

function Show-PrerequisiteGuide {
    Write-Host ""
    Write-Host "首次使用前需要准备：" -ForegroundColor Yellow
    Write-Host "  1. Zotero 桌面版：https://www.zotero.org/downloads"
    Write-Host "  2. Windows 原生版 OpenCode：https://opencode.ai/docs/"
    Write-Host "     可在 PowerShell 运行：npm install -g opencode-ai"
    Write-Host "     安装后运行 opencode，用 /connect 登录或配置一个可用模型。"
    Write-Host "  3. Zotero MCP 插件：https://github.com/cookjohn/zotero-mcp/releases"
    Write-Host "     下载 .xpi，在 Zotero 的“工具 -> 附加组件”中从文件安装。"
    Write-Host "     重启 Zotero，在设置的 Zotero MCP Plugin 页面启用服务器，端口保持 23120。"
    Write-Host ""
    Write-Host "详细图文步骤见项目 README.md。已有上述软件的用户无需重复安装。"
}

function Show-OpenCodeHelp {
    Write-Host ""
    Write-Host "没有找到 Windows 原生版 OpenCode。" -ForegroundColor Yellow
    Write-Host "安装说明：https://opencode.ai/docs/"
    Write-Host "最简单的方式（需要先安装 Node.js）："
    Write-Host "  npm install -g opencode-ai" -ForegroundColor White
    Write-Host "安装后打开 OpenCode，输入 /connect，登录或配置你的模型供应商。"
    Write-Host "注意：只安装在 WSL 内的 OpenCode 无法被这个 Windows 一键脚本使用。"
}

function Show-ZoteroMcpHelp {
    Write-Host ""
    Write-Host "Zotero MCP 尚未连接，请按下面步骤操作：" -ForegroundColor Yellow
    Write-Host "  1. 如果未安装 Zotero：https://www.zotero.org/downloads"
    Write-Host "  2. 打开 https://github.com/cookjohn/zotero-mcp/releases"
    Write-Host "  3. 下载最新的 zotero-mcp-plugin-*.xpi。"
    Write-Host "  4. Zotero -> 工具 -> 附加组件 -> 齿轮按钮 -> 从文件安装附加组件。"
    Write-Host "  5. 选择下载的 .xpi，安装后重启 Zotero。"
    Write-Host "  6. Zotero -> 编辑 -> 设置 -> Zotero MCP Plugin。"
    Write-Host "  7. 勾选 Enable Server，端口填写 23120，并保持 Zotero 打开。"
    Write-Host "插件说明：https://github.com/cookjohn/zotero-mcp"
}

function Show-NtfyGuide([string]$Topic) {
    $WebUrl = "https://ntfy.sh/$Topic"
    $AppUrl = "ntfy://ntfy.sh/$Topic" + "?display=Daily+Paper+Scout"
    Write-Host ""
    Write-Host "ntfy 订阅教程（不需要注册账号）" -ForegroundColor Yellow
    Write-Host ""
    Write-Host "你的专属主题名：" -ForegroundColor White
    Write-Host "  $Topic" -ForegroundColor Cyan
    Write-Host "请勿把这个主题名公开；知道主题名的人可能看到通知。"
    Write-Host ""
    Write-Host "安卓手机：" -ForegroundColor White
    Write-Host "  1. 安装 ntfy：Google Play、F-Droid，或 https://docs.ntfy.sh/subscribe/phone/"
    Write-Host "  2. 打开 ntfy，点击“+”或“订阅主题”。"
    Write-Host "  3. 服务器选择 https://ntfy.sh，主题填写上面的主题名。"
    Write-Host "  4. 允许系统通知，并关闭对 ntfy 的省电限制，避免延迟。"
    Write-Host "  5. 长按 ntfy 图标 -> 应用信息 -> 通知，打开 High priority 渠道的"
    Write-Host "     “提醒/悬浮通知/在屏幕上弹出”（不同品牌名称可能不同）。"
    Write-Host "  6. 手动允许自动运行/自启动和后台活动。华为常见路径："
    Write-Host "     设置 -> 电池 -> 应用耗电排行 -> ntfy -> 启动管理 -> 允许后台活动。"
    Write-Host "  7. 也可在手机浏览器打开：$AppUrl"
    Write-Host ""
    Write-Host "Windows 电脑（推荐 Edge 或 Chrome）：" -ForegroundColor White
    Write-Host "  1. 打开 $WebUrl"
    Write-Host "  2. 点击 Subscribe/订阅，并允许浏览器发送通知。"
    Write-Host "  3. 打开 https://ntfy.sh/settings，启用 Background notifications。"
    Write-Host "  4. 建议用浏览器地址栏的“安装应用”按钮安装 ntfy PWA。"
    Write-Host "  5. Windows 设置 -> 系统 -> 通知中，也要允许浏览器或 ntfy 通知。"
    Write-Host ""
    Write-Host "官方教程："
    Write-Host "  手机：https://docs.ntfy.sh/subscribe/phone/"
    Write-Host "  网页：https://docs.ntfy.sh/subscribe/web/"
    Write-Host "  Windows PWA：https://docs.ntfy.sh/subscribe/pwa/"
}

function Find-OpenCode {
    $Command = Get-Command "opencode" -ErrorAction SilentlyContinue
    if ($Command) {
        $NativeExe = Join-Path (Split-Path $Command.Source) "node_modules\opencode-ai\bin\opencode.exe"
        if (Test-Path -LiteralPath $NativeExe) {
            return $NativeExe
        }
        $SiblingCmd = Join-Path (Split-Path $Command.Source) "opencode.cmd"
        if (Test-Path -LiteralPath $SiblingCmd) {
            return $SiblingCmd
        }
        return $Command.Source
    }

    $Candidates = @(
        (Join-Path $env:APPDATA "npm\node_modules\opencode-ai\bin\opencode.exe"),
        (Join-Path $env:APPDATA "npm\opencode.cmd"),
        (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links\opencode.exe"),
        (Join-Path $env:USERPROFILE "scoop\shims\opencode.exe"),
        "C:\ProgramData\chocolatey\bin\opencode.exe"
    )
    foreach ($Candidate in $Candidates) {
        if (Test-Path -LiteralPath $Candidate) {
            return $Candidate
        }
    }
    return $null
}

function Set-TomlString(
    [string]$Text,
    [string]$Section,
    [string]$Key,
    [string]$Value
) {
    $SafeValue = $Value.Replace([char]92, [char]47)
    $Pattern = '(?ms)(^\[{0}\]\s*.*?^{1}\s*=\s*)"[^"]*"' -f `
        [regex]::Escape($Section), [regex]::Escape($Key)
    $Replacement = '${1}"' + $SafeValue + '"'
    return [regex]::Replace($Text, $Pattern, $Replacement, 1)
}

function Set-TomlBoolean(
    [string]$Text,
    [string]$Section,
    [string]$Key,
    [bool]$Value
) {
    $Pattern = '(?ms)(^\[{0}\]\s*.*?^{1}\s*=\s*)(true|false)' -f `
        [regex]::Escape($Section), [regex]::Escape($Key)
    $Replacement = '${1}' + $Value.ToString().ToLowerInvariant()
    return [regex]::Replace($Text, $Pattern, $Replacement, 1)
}

try {
    Write-Host "Daily Paper Scout - one-click setup" -ForegroundColor White
    Write-Host "Keep Zotero open. The setup will handle the remaining steps."
    Show-PrerequisiteGuide

    Write-Step "Checking OpenCode"
    $OpenCodePath = Find-OpenCode
    while (-not $OpenCodePath) {
        Show-OpenCodeHelp
        if (-not (Read-RetryOrQuit "安装和配置 OpenCode")) {
            throw "用户取消了安装。完成 OpenCode 安装后，可以再次双击一键配置.cmd。"
        }
        $OpenCodePath = Find-OpenCode
    }
    $OpenCodeVersion = (& $OpenCodePath --version 2>&1 | Out-String).Trim()
    Write-Ok "OpenCode found: $OpenCodeVersion"

    Write-Step "Enabling Zotero MCP"
    if (-not (Test-Path -LiteralPath $OpenCodeConfigPath)) {
        throw "The project opencode.json file is missing."
    }
    $OpenCodeConfig = Get-Content -Raw -Encoding UTF8 -LiteralPath $OpenCodeConfigPath |
        ConvertFrom-Json
    $OpenCodeConfig.mcp.zotero.enabled = $true
    $OpenCodeJson = $OpenCodeConfig | ConvertTo-Json -Depth 20
    Write-PlainUtf8 $OpenCodeConfigPath ($OpenCodeJson + [Environment]::NewLine)

    $PortOpen = Test-NetConnection 127.0.0.1 -Port 23120 -InformationLevel Quiet `
        -WarningAction SilentlyContinue
    while (-not $PortOpen) {
        Show-ZoteroMcpHelp
        if (-not (Read-RetryOrQuit "安装/启用 Zotero MCP 并保持 Zotero 运行")) {
            throw "用户取消了安装。启用 Zotero MCP 后，可以再次双击一键配置.cmd。"
        }
        $PortOpen = Test-NetConnection 127.0.0.1 -Port 23120 `
            -InformationLevel Quiet -WarningAction SilentlyContinue
    }
    Push-Location $ProjectRoot
    try {
        $PreviousErrorAction = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        $McpOutput = & $OpenCodePath mcp list 2>&1
        $McpExitCode = $LASTEXITCODE
        $McpList = $McpOutput | Out-String
        $ErrorActionPreference = $PreviousErrorAction
    } finally {
        $ErrorActionPreference = "Stop"
        Pop-Location
    }
    if ($McpExitCode -ne 0) {
        Show-ZoteroMcpHelp
        throw "OpenCode 无法读取 MCP 列表。诊断信息：$McpList"
    }
    if ($McpList -notmatch "(?i)zotero") {
        Show-ZoteroMcpHelp
        throw "Zotero 端口已经打开，但 OpenCode 没有加载本项目的 MCP 配置。"
    }
    Write-Ok "Zotero MCP is available to OpenCode"

    Write-Step "Preparing the private Python runtime"
    if (-not (Test-Path -LiteralPath $PythonExe)) {
        New-Item -ItemType Directory -Force -Path $RuntimeRoot | Out-Null
        $ArchivePath = Join-Path $RuntimeRoot "python.zip"
        Write-Host "Downloading the official 11 MB runtime from python.org..."
        Invoke-WebRequest -UseBasicParsing -Uri $PythonArchiveUrl -OutFile $ArchivePath
        $ActualHash = (Get-FileHash -LiteralPath $ArchivePath -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($ActualHash -ne $PythonSha256) {
            throw "The Python download failed its SHA-256 verification."
        }
        New-Item -ItemType Directory -Force -Path $PythonRoot | Out-Null
        Expand-Archive -LiteralPath $ArchivePath -DestinationPath $PythonRoot -Force
        Remove-Item -LiteralPath $ArchivePath

        $PthPath = Get-ChildItem -LiteralPath $PythonRoot -Filter "python*._pth" |
            Select-Object -First 1 -ExpandProperty FullName
        if (-not $PthPath) {
            throw "The embedded Python _pth file is missing."
        }
        $PthText = Get-Content -Raw -Encoding ASCII -LiteralPath $PthPath
        if ($PthText -notmatch "(?m)^\.\.\\\.\.$") {
            $PthText = $PthText.TrimEnd() + [Environment]::NewLine +
                "..\.." + [Environment]::NewLine
            Write-PlainUtf8 $PthPath $PthText
        }
    }
    Push-Location $ProjectRoot
    try {
        & $PythonExe -c "import paper_scout; print(paper_scout.__version__)" | Out-Null
        if ($LASTEXITCODE -ne 0) {
            throw "The private Python runtime could not load Daily Paper Scout."
        }
    } finally {
        Pop-Location
    }
    Write-Ok "Private runtime is ready"

    Write-Step "Generating the application configuration"
    if (-not (Test-Path -LiteralPath $ConfigPath)) {
        Copy-Item -LiteralPath $ConfigExamplePath -Destination $ConfigPath
    }
    if (-not (Test-Path -LiteralPath $JournalsPath)) {
        Copy-Item -LiteralPath $JournalsExamplePath -Destination $JournalsPath
    }
    $ConfigText = Get-Content -Raw -Encoding UTF8 -LiteralPath $ConfigPath
    $ConfigText = Set-TomlString $ConfigText "opencode" "command" $OpenCodePath
    $ConfigText = Set-TomlString $ConfigText "opencode" "agent" ""

    $EnableNotifications = $false
    if (-not $DisableNotifications) {
        $EnableNotifications = Read-YesNo `
            "Enable ntfy.sh notifications for Android and desktop? A random private-looking topic will be generated" `
            $true
    }
    $Topic = ""
    if ($EnableNotifications) {
        if ($ConfigText -match '(?ms)^\[notification\]\s*.*?^topic\s*=\s*"([^"]*)"') {
            $Topic = $Matches[1]
        }
        if (-not $Topic) {
            $Topic = "paper-scout-" + [Guid]::NewGuid().ToString("N")
        }
        $ConfigText = Set-TomlBoolean $ConfigText "notification" "enabled" $true
        $ConfigText = Set-TomlString $ConfigText "notification" "topic" $Topic
    } else {
        $ConfigText = Set-TomlBoolean $ConfigText "notification" "enabled" $false
    }
    Write-PlainUtf8 $ConfigPath $ConfigText
    Write-TestNotificationLauncher
    Write-Ok "Application configuration is ready"
    Write-Ok "Notification tester created: $TestNotificationLauncherPath"
    Write-Ok "Score calibrator created: $CalibrationLauncherPath"
    Write-Ok "Journal editor created: $JournalEditorLauncherPath"

    Push-Location $ProjectRoot
    try {
        & $PythonExe -m paper_scout --config $ConfigPath doctor
        if ($LASTEXITCODE -ne 0) {
            throw "The application self-check failed."
        }
    } finally {
        Pop-Location
    }

    $BuildProfile = -not $SkipProfile
    if ($BuildProfile -and (Test-Path -LiteralPath $ProfilePath)) {
        $BuildProfile = Read-YesNo "A research profile already exists. Rebuild it from Zotero?" $false
    }
    if ($BuildProfile) {
        Write-Step "Building your research profile from Zotero with OpenCode"
        Write-Host "This reads collections, titles, abstracts, notes, and annotations. It may take a few minutes."
        Push-Location $ProjectRoot
        try {
            & $PythonExe -m paper_scout --config $ConfigPath build-profile
            if ($LASTEXITCODE -ne 0) {
                throw "Research profile generation failed."
            }
        } finally {
            Pop-Location
        }
        Write-Ok "Research profile created"
    }

    if (-not $SkipTask) {
        $DailyTime = Read-DailyTime $DailyTime
        & (Join-Path $PSScriptRoot "install-windows-task.ps1") `
            -Python $PythonExe `
            -Time $DailyTime
        Write-Ok "Daily scheduled task created"
    }

    if ($EnableNotifications) {
        Write-Step "Configuring ntfy notifications"
        Show-NtfyGuide $Topic
        if (-not $NonInteractive) {
            [void](Read-Host "请先在手机或电脑上完成订阅，然后按 Enter 发送测试通知")
        }
        Write-Host ""
        Write-Host "正在发送测试通知..."
        $TestPayload = @{
            topic = $Topic
            title = "Daily Paper Scout is ready"
            message = "Zotero and OpenCode are connected. Daily papers will appear here."
            tags = @("white_check_mark", "books")
            priority = 4
        } | ConvertTo-Json
        Invoke-RestMethod `
            -Uri "https://ntfy.sh" `
            -Method Post `
            -ContentType "application/json; charset=utf-8" `
            -Body ([Text.Encoding]::UTF8.GetBytes($TestPayload)) | Out-Null
        Write-Ok "Test notification sent"
        Write-Host ""
        Write-Host "如果没有收到，请检查通知权限和省电设置，然后重新运行一键配置。" `
            -ForegroundColor Yellow
        Write-Host "订阅地址：https://ntfy.sh/$Topic" -ForegroundColor White
    }

    $RunNow = -not $SkipDailyRun
    if (-not $NonInteractive -and -not $SkipDailyRun) {
        $RunNow = Read-YesNo "Generate the first paper report now?" $true
    }
    if ($RunNow) {
        Write-Step "Generating the first paper report"
        Write-Host "OpenCode 会分批处理论文，可能需要几分钟。某一批完成前暂时没有新输出" `
            "不表示程序停止，请不要关闭窗口。"
        Push-Location $ProjectRoot
        try {
            & $PythonExe -m paper_scout --config $ConfigPath run
            if ($LASTEXITCODE -ne 0) {
                throw "The first daily report failed."
            }
        } finally {
            Pop-Location
        }
        Write-Ok "First report created"
    }

    Write-Host ""
    Write-Host "Core setup complete." -ForegroundColor Green
    Write-Host "The application will now run automatically."

    $RunCalibration = $false
    if (-not $NonInteractive) {
        Write-Step "Optional score calibration"
        Write-Host "校准会从近期论文开始向前搜索，生成中英文摘要，并请你逐篇判断。"
        Write-Host "题目不足时会继续搜索更早日期，因此可能耗时较长并使用模型额度；" `
            "每一步都会显示用时。选择 No 会保留当前配置。" `
            "新安装的默认阈值是：相关 7、简单 5、有趣 6。"
        $RunCalibration = Read-YesNo "现在开始评分校准吗？" $false
    }
    if ($RunCalibration) {
        $CalibrationExitCode = 1
        $CalibrationProblem = $null
        Push-Location $ProjectRoot
        try {
            & $PythonExe -m paper_scout --config $ConfigPath calibrate
            $CalibrationExitCode = $LASTEXITCODE
        } catch {
            $CalibrationProblem = $_.Exception.Message
        } finally {
            Pop-Location
        }
        if ($CalibrationExitCode -eq 0) {
            Write-Ok "Score calibration completed"
        } else {
            Write-Host ""
            Write-Host "评分校准未完成，但核心安装已经成功，自动日报不受影响。" `
                -ForegroundColor Yellow
            if ($CalibrationProblem) {
                Write-Host "原因：$CalibrationProblem" -ForegroundColor Yellow
            }
            Write-Host "当前评分阈值保持不变；以后可双击：$CalibrationLauncherPath"
        }
    } elseif (-not $NonInteractive) {
        Write-Host "已跳过评分校准，保留当前评分阈值。以后可随时运行校准评分.cmd。"
    }

    Write-Host ""
    Write-Host "Setup complete." -ForegroundColor Green
    Write-Host "To test notifications later, double-click: $TestNotificationLauncherPath"
    Write-Host "To calibrate scoring later, double-click: $CalibrationLauncherPath"
    Write-Host "To edit followed journals, double-click: $JournalEditorLauncherPath"
    exit 0
} catch {
    Write-Host ""
    Write-Host "Setup did not finish:" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host ""
    Write-Host "Fix the displayed issue, then run the one-click setup again."
    exit 1
}
