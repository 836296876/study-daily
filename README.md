# Daily Paper Scout

Daily Paper Scout 会每天自动检查 Nature、Science、相关子刊和 Physical Review
系列的新论文，让 **OpenCode** 根据你的 Zotero 文献库判断论文是否：

- 与你的研究方向强相关；
- 主旨比较容易理解或尝试；
- 在概念、方法或结果上足够有趣。

入选论文会生成中文一句话总结和详细介绍，并通过 ntfy 推送到安卓手机和 Windows
电脑。程序只使用 OpenCode，不调用 Codex，也不需要 OpenAI API；模型和可能产生的
费用由你在 OpenCode 中选择的模型供应商决定。

> 当前的一键安装和自动任务面向 Windows 10/11。首次安装请按下面的顺序操作，
> 不要跳过 OpenCode 的模型配置。

## 一、首次使用前需要安装什么

### 1. 安装 Zotero

1. 打开 [Zotero 官方下载页](https://www.zotero.org/downloads)。
2. 下载并安装 Windows 桌面版 Zotero。
3. 启动 Zotero，确认能看到自己的文献库。
4. 建议让重要论文带有摘要、PDF、笔记或标注。资料越完整，研究画像越准确。

Zotero 账号和云同步不是本项目的硬性要求；程序读取的是当前电脑中已打开的
Zotero 文献库。

### 2. 安装 Zotero MCP 插件

这个插件是 Zotero 与 OpenCode 之间的桥梁。项目使用的是带内置 HTTP 服务、
默认端口为 `23120` 的 Zotero MCP Plugin。

1. 打开 [Zotero MCP Releases](https://github.com/cookjohn/zotero-mcp/releases)。
2. 下载最新版本的 `zotero-mcp-plugin-....xpi` 文件，不要解压。
3. 打开 Zotero，依次进入“工具 → 附加组件”。
4. 点击附加组件窗口右上角的齿轮，选择“从文件安装附加组件”。
5. 选择刚才下载的 `.xpi`，安装后重启 Zotero。
6. 进入“编辑 → 设置 → Zotero MCP Plugin”。
7. 勾选 **Enable Server**，端口保持 **23120**。
8. 安装和运行 Daily Paper Scout 时保持 Zotero 打开。

插件的说明和故障排查见
[Zotero MCP 项目主页](https://github.com/cookjohn/zotero-mcp)。
本项目会自动生成 OpenCode 所需的连接配置，不需要手工复制 MCP JSON。

### 3. 安装并配置 OpenCode

本项目的一键脚本在 Windows PowerShell 中运行，因此需要安装
**Windows 原生版 OpenCode**。如果 OpenCode 只安装在 WSL 内，一键脚本无法找到它。

最常见的安装方式：

1. 如果还没有 Node.js，先安装
   [Node.js LTS](https://nodejs.org/en/download)。
2. 打开 PowerShell，运行：

   ```powershell
   npm install -g opencode-ai
   ```

3. 验证安装：

   ```powershell
   opencode --version
   ```

也可以按照 [OpenCode 官方安装文档](https://opencode.ai/docs/) 使用 Scoop、
Chocolatey 或官方二进制文件。

安装 OpenCode 后还必须配置一个模型：

1. 在 PowerShell 运行 `opencode`。
2. 在 OpenCode 中输入 `/connect`。
3. 选择 OpenCode Zen 或你已有的模型供应商，按页面提示登录或填写 API key。
4. 发送一句简单问题，确认 OpenCode 能正常回答，然后退出。

本项目不会替你购买模型额度或创建供应商账号。模型不可用、额度不足或 API key
失效时，日报也无法生成。

## 二、运行一键配置

保持 Zotero 打开，双击项目根目录中的 **`一键配置.cmd`**。

安装向导会自动：

1. 查找并验证 OpenCode；
2. 写入项目自己的 Zotero MCP 配置并检测连接；
3. 下载约 11 MB、经过 SHA-256 校验的私有 Python 运行环境；
4. 生成应用配置和随机 ntfy 主题；
5. 让 OpenCode 读取 Zotero，生成研究画像；
6. 创建 Windows 每日自动任务；
7. 指导你订阅 ntfy，再发送测试通知；
8. 在项目根目录生成可反复使用的 `测试通知.cmd`；
9. 生成 `编辑关注期刊.cmd` 和 `校准评分.cmd`；
10. 根据你的选择立即生成第一份日报；
11. 核心安装完成后，询问是否立即开始评分校准。默认选择是 `No`，直接回车会保留
    默认阈值：相关性 7、简单性 5、趣味性 6，不影响自动日报运行。

所有“是/否”问题只接受 `y`、`yes`、`n`、`no`，直接回车会使用大写字母所表示的
默认选项。输错时安装不会退出，而是提示重新输入。

每日时间必须是 24 小时制 `HH:mm`，例如：

- `08:00`：上午八点；
- `13:30`：下午一点半；
- `23:05`：晚上十一点零五。

如果输成 `8点`、`8:0` 或 `25:00`，向导会说明错误并让你重新输入。

如果向导发现没有安装 OpenCode，或 Zotero MCP 没有启动，它会在窗口中显示完整
安装步骤。完成操作后直接按 Enter 重新检查，不必关闭窗口重来；输入 `q` 才会退出。

研究画像保存在 `data/research-profile.md`。建议首次生成后打开检查一次。研究方向
明显变化时，再次运行一键配置并选择重建研究画像即可。

## 三、ntfy 通知详细教程

### ntfy 是什么

ntfy 是一个基于“主题名”的通知服务。本项目把论文摘要发送到一个随机生成的长主题，
手机和电脑订阅同一个主题后就能同时收到通知。

使用公共 `ntfy.sh` 不要求注册，也不需要在电脑上安装 ntfy 服务器。需要保存的是
一键配置显示的：

- **主题名**，例如 `paper-scout-a81f...`；
- **订阅地址**，例如 `https://ntfy.sh/paper-scout-a81f...`。

主题名相当于一串共享密码。不要截图公开，也不要改成 `papers`、姓名或课题组名称等
容易猜到的文字。论文标题、摘要或研究方向敏感时，建议使用自建 ntfy。

### 安卓手机订阅

1. 按 [ntfy 手机官方教程](https://docs.ntfy.sh/subscribe/phone/) 安装 ntfy。
   可以从 Google Play、F-Droid 或官方 GitHub APK 安装。
2. 打开 ntfy，点击右下角的“+”或“订阅主题”。
3. 服务器使用 `https://ntfy.sh`。
4. “主题”一栏只粘贴主题名，如 `paper-scout-a81f...`，不要重复填写网址前缀。
5. 点击订阅，并允许 Android 的通知权限。
6. 回到一键配置窗口，按 Enter；程序会发送一条测试通知。
7. 如果通知延迟，进入 Android 的应用设置，允许 ntfy 后台运行并取消电池优化。

一键配置还会显示 `ntfy://` 地址。在已安装 ntfy 的安卓手机上打开该地址，也可以
直接添加对应主题。

### 安卓能在 ntfy 内看到消息，但系统顶部没有通知

先判断自己遇到的是哪一种：

- **下拉通知栏里完全没有 ntfy 通知**：通常是 Android 通知权限、ntfy 主题静音、
  后台运行或通知渠道被关闭。
- **下拉通知栏里有通知，但屏幕顶部没有横幅弹出**：通常是通知渠道被设成“静音”，
  或“悬浮通知/在屏幕上弹出”没有开启。

按下面顺序检查，改完一项后重新运行一键配置发送测试通知：

#### 1. 允许 ntfy 发送系统通知

1. 长按手机桌面的 ntfy 图标。
2. 进入“应用信息 → 通知”。
3. 打开“允许通知”。
4. Android 13 及以上首次启动应用时还会询问通知权限，必须选择“允许”。
5. 如果系统提供“状态栏图标”“锁屏通知”“横幅”“悬浮通知”或“在屏幕上弹出”，
   将希望使用的项目全部打开。

Android 官方说明中，“提醒”通知会显示状态栏图标，而顶部横幅需要打开
“在屏幕上弹出”。不同品牌手机的名称和菜单位置可能不同，参见
[Android 通知设置官方说明](https://support.google.com/android/answer/9079661?hl=zh-Hans)。

#### 2. 检查 ntfy 的通知渠道

ntfy 按消息优先级创建不同的 Android 通知渠道。可从以下任一入口进入：

- ntfy → Settings/设置 → Channel settings/通知渠道设置；
- 长按 ntfy 图标 → 应用信息 → 通知 → 通知类别。

至少检查下面两个渠道：

1. **High priority/高优先级**：Daily Paper Scout 的测试通知和每日汇总使用这个
   渠道。把它设为“提醒”而不是“静音”，并打开声音、振动以及
   “悬浮通知/在屏幕上弹出”。
2. **Default priority/默认优先级**：每篇论文的详细通知使用这个渠道。如果希望
   每一篇都弹出，也为它打开“在屏幕上弹出”；如果只需要每日汇总弹一次，可以让
   这个渠道保持普通通知。

ntfy 官方说明：优先级 3 默认会响铃或振动，优先级 4/5 才默认显示顶部弹窗。程序已
将测试通知和每日汇总设为优先级 4，详细论文保持优先级 3，避免一次日报连续弹出多条
横幅。详见 [ntfy 消息优先级说明](https://docs.ntfy.sh/subscribe/phone/#message-priority)。

#### 3. 确认主题没有被静音

1. 打开 ntfy。
2. 进入 Daily Paper Scout 对应的主题。
3. 打开右上角菜单或主题设置。
4. 确认没有启用 **Mute/静音**。

主题被静音时，消息仍会保存在 ntfy 应用内，但不会产生正常的系统弹窗。

#### 4. 检查勿扰模式和系统的通知抑制

- 关闭 Android 的“勿扰模式”，或把 ntfy 加入勿扰模式例外。
- 某些系统启用了“通知音量渐降/Notification cooldown”后，短时间收到多条消息时
  会减少声音和顶部弹窗。Daily Paper Scout 会连续发送汇总和论文详情；如果希望每条
  都弹出，可在“设置 → 通知”中关闭这项功能。
- 检查当前模式是否为睡眠、专注、游戏或会议模式，这些模式也可能禁止横幅。

#### 5. 允许 ntfy 在后台及时接收

如果只有打开 ntfy 应用后才看到新消息，说明主要问题是后台接收，而不是横幅设置：

1. 进入“应用信息 → 电池”，把 ntfy 设为“不受限制/允许后台活动”。
2. 在小米、红米、华为、荣耀、OPPO、realme、vivo 等系统中，必须手动打开
   “允许自动运行/自启动/后台自启动”，并允许后台联网。只授予普通通知权限通常
   不够，系统仍可能在锁屏后停止 ntfy。
3. 不要在系统管家中一键清理 ntfy；可以把它锁定在最近任务中。
4. Google Play 版 ntfy 可在设置中启用 **Instant delivery/即时送达**（如果该选项
   可见）。它使用前台订阅服务，可能显示一个常驻的小通知。
5. F-Droid 版不使用 Firebase，官方说明它始终使用即时送达，因此不会显示这个开关。

没有即时送达时，Android 休眠可能导致通知延迟。详见
[ntfy 即时送达说明](https://docs.ntfy.sh/subscribe/phone/#instant-delivery)。

华为手机需要特别检查启动管理。你当前手机上可按以下路径操作：

1. **设置 → 电池 → 应用耗电排行 → ntfy → 启动管理**；
2. 关闭“自动管理”，切换为手动管理；
3. 打开“允许自动运行/允许自启动”；
4. 打开“允许关联启动”（如果系统显示此项）；
5. 打开“允许后台活动”。

不同 EMUI/HarmonyOS 版本的菜单位置可能不同。找不到上述入口时，可在“设置”顶部
搜索 **应用启动管理**，找到 ntfy 后关闭“自动管理”，再把“允许自启动、允许关联启动、
允许后台活动”全部打开。华为官方还建议：

- 在最近任务界面下拉 ntfy 卡片并加锁，避免一键清理；
- 在设置中搜索“电池优化”，找到 ntfy，并选择“不允许优化”；
- 关闭省电模式或低电量模式；
- 在“设置 → 电池 → 更多电池设置”中开启“休眠时始终保持网络连接”。

参见
[华为官方：手机/平板应用无法后台运行怎么办](https://consumer.huawei.com/cn/support/content/zh-cn00428704/)。
HarmonyOS 5 及以上版本可能由系统自动管理，入口和可用选项会变化，请以手机实际界面
为准。

#### 6. 最后测试

完成一键配置后，项目根目录会出现 **`测试通知.cmd`**。它是独立的通知测试程序：

1. 双击 `测试通知.cmd`；
2. 程序自动读取现有 `config.toml`，不重建研究画像、不扫描论文，也不修改计划任务；
3. 它向当前主题发送一条优先级 4 的 **Daily Paper Scout 通知测试**；
4. 保持手机锁屏或停留在其他应用中，观察是否出现顶部横幅；
5. 如果应用里出现消息但系统仍无通知，进入
   “设置 → 通知 → 通知历史记录”，查看它是否被系统静音或拦截。

测试窗口会显示实际服务器、主题和优先级。发送失败时窗口不会立即关闭，而会保留错误
信息。以后更换手机、调整通知权限或怀疑推送失效时，都可以直接运行它，不需要重新
执行完整的一键配置。

### Windows 电脑订阅

ntfy 没有必须安装的 Windows 原生客户端，推荐使用 Edge 或 Chrome 的网页/PWA：

1. 打开一键配置显示的完整订阅地址。
2. 点击 **Subscribe/订阅**。
3. 浏览器询问通知权限时选择“允许”。
4. 打开 [ntfy 设置页](https://ntfy.sh/settings)，启用
   **Background notifications**。
5. 点击 Edge/Chrome 地址栏中的“安装应用”图标，把 ntfy 安装成 PWA。
6. 打开“Windows 设置 → 系统 → 通知”，确认 Windows 没有禁止 Edge、Chrome
   或 ntfy 的通知。
7. 回到一键配置窗口按 Enter，确认收到测试通知。

浏览器后台通知仍可能要求浏览器处于运行状态；具体限制见
[ntfy 网页订阅说明](https://docs.ntfy.sh/subscribe/web/) 和
[ntfy PWA 说明](https://docs.ntfy.sh/subscribe/pwa/)。

### 没收到测试通知

依次检查：

1. 手机/电脑订阅的主题名是否与 `config.toml` 中的 `topic` 完全相同；
2. Android、Windows 和浏览器三个层面的通知权限是否都已允许；
3. 网页版是否启用了 Background notifications；
4. 安卓的 High priority 通知渠道是否设为“提醒”并允许在屏幕上弹出；
5. ntfy 主题是否被静音、系统是否限制了后台活动；
6. 网络是否能打开 `https://ntfy.sh`；
7. 重新运行一键配置，它会再次显示教程并发送高优先级测试通知。

## 四、日常使用

设置成功后无需每天打开脚本。Windows 会在设定时间运行任务；错过运行时间时，会在
电脑下次可用时补跑。日常日报读取已经保存的研究画像，因此平时不要求 Zotero 一直
打开；只有首次生成或以后重建研究画像时，才必须打开 Zotero 和 MCP Server。

报告保存在：

- `reports/YYYY-MM-DD.html`：适合浏览器阅读；
- `reports/YYYY-MM-DD.md`：适合编辑器、笔记软件或版本管理。

第一次日报可能很慢，因为 OpenCode 要分批评估所有候选论文。之后本地状态会按 DOI
去重，只处理没见过的论文。

常用手动操作：

```powershell
# 发送一条高优先级 ntfy 测试通知（也可直接双击“测试通知.cmd”）
powershell -ExecutionPolicy Bypass -File scripts/test-notification.ps1

# 立即生成一次日报
powershell -ExecutionPolicy Bypass -File scripts/run-now.ps1

# 单独修改每日运行时间
powershell -ExecutionPolicy Bypass -File scripts/install-windows-task.ps1 -Time "08:00"
```

如果移动了整个项目文件夹，请重新运行一键配置，让 Windows 任务指向新位置。

## 五、配置关注的期刊和 arXiv

### 手动增减期刊

新安装会把期刊列表放在项目根目录的 `journals.toml`。最简单的编辑方式是双击
**`编辑关注期刊.cmd`**，它会用记事本打开当前实际生效的期刊配置。

每本期刊使用一个区块：

```toml
[[journals]]
name = "Physical Review Letters"
issn = "0031-9007"
enabled = true
```

- 增加期刊：复制整个区块，修改期刊名称和 ISSN；
- 暂停关注：把 `enabled = true` 改为 `false`；
- 删除期刊：删除对应的整个 `[[journals]]` 区块；
- ISSN 应从期刊官网或 [ISSN Portal](https://portal.issn.org/) 核对；
- 保存后下一次日报自动生效，不需要重新安装。

`config.toml` 中的 `journals_file = "journals.toml"` 指定了期刊文件。旧版本配置如果
仍把 `[[journals]]` 直接写在 `config.toml` 中也继续兼容；`编辑关注期刊.cmd` 会自动
打开真正生效的文件。

### arXiv

arXiv 默认开启，至少会作为一个论文来源参与每日筛选。配置位于 `config.toml`：

```toml
[arxiv]
enabled = true
categories = [
  "cond-mat.mes-hall",
  "cond-mat.str-el",
  "cond-mat.mtrl-sci",
  "cond-mat.quant-gas",
  "physics.optics",
  "quant-ph",
]
timeout_seconds = 30
max_results = 100
```

可以按照 [arXiv category taxonomy](https://arxiv.org/category_taxonomy) 增删分类。
程序优先读取适合每日更新的 arXiv 官方分类 RSS；如果 RSS 全部失败，再尝试结构化
Atom API。请求会节流并处理限流，arXiv 暂时不可用时不会让其他期刊结果全部丢失。
arXiv 条目在报告中标记为“arXiv 预印本”；如果条目已经带 DOI，而且同一天也从期刊
来源抓到，程序会按 DOI 去重并优先保留期刊版本。

### 已发表、已接受和预印本的显示顺序

Crossref 元数据分别提供接受日期、在线发表日期和纸本发表日期。程序按以下顺序显示
入选文章：

1. **已发表**：有在线/纸本发表记录，排在最前；
2. **已接受，尚未发表**：只有接受记录，没有明确发表记录；
3. **arXiv 预印本**。

日报和 ntfy 标题都会显示状态。Crossref 出版社提交的元数据并不总是完整，所以
“已接受，尚未发表”是基于当前元数据的判断，不能代替出版社官网的最终状态。

## 六、用自己的判断校准评分

双击项目根目录的 **`校准评分.cmd`** 可以启动交互式校准：

1. 程序逐个检查配置中的期刊来源，并在窗口中显示
   `[搜索 当前来源/总来源]`。校准不要求论文必须在当天发表：默认先搜索最近 30 天，
   如果合格题目不足就继续向前搜索下一个 30 天时间段，最多回看一年。校准默认完全
   不搜索 arXiv，但每日论文推送仍继续按照 `[arxiv]` 配置运行；
2. 每轮建立一个预筛池，默认最多 60 篇；全部轮次最多让 AI 初筛 240 篇。预筛池
   会跨期刊随机抽取，避免某一本高产期刊占满候选；
3. OpenCode 分批按研究画像进行相关性评分，并核实 DOI、arXiv 或出版社官方页面。
   如果 Crossref 没有摘要，它会尝试从可靠页面补全；找不到真实论文页面或完整原文
   摘要时会淘汰，不会用搜索片段或 AI 猜测内容。快速初筛阶段不翻译长摘要，因而
   输出更短、速度更快；
4. 低于预筛相关性阈值的论文不会展示。程序从达到相关性标准的论文中随机、跨期刊
   选择，目标默认是 24 篇；不足时自动继续搜索更早日期。如果手动重新开启校准中的
   arXiv，它在最终题目中仍最多占四分之一；
5. 达到题目数量后，OpenCode 才为最终题目生成准确的中文标题和中文摘要。校准默认
   每批 4 篇，窗口分别显示 `[轮次 N｜AI 当前批次/总批次]` 和
   `[最终翻译 当前批次/总批次]`。如果某批没有返回完整 JSON，程序自动拆成更小批次
   重试；单篇仍失败时只跳过该篇，不会让已经完成的长流程整体报废。无法解析的原始
   输出保存在 `data/opencode-errors/`，便于诊断；
6. 每个来源抓取、AI 批次、搜索轮次、最终翻译、人工评分、阈值计算、记录保存以及
   完整校准都会显示实际用时；
7. 每篇题目同时显示原标题、中文标题、原文摘要、中文摘要、来源、发表状态和链接；
8. 判断过程中不会显示 AI 分数，避免锚定效应；
9. 每次提问都会完整显示四个选项：

   - `y`：值得推送，把本篇作为正样本；
   - `n`：不值得推送，把本篇作为负样本；
   - `s`：跳过本篇，本篇不参与阈值计算；
   - `q`：提前结束本轮，使用此前已经回答的内容继续计算。

10. 程序寻找最符合你选择的三个过线阈值。误推的惩罚权重是漏推的两倍，避免日报
   逐渐变成噪音；
11. 显示旧阈值、新阈值、拟合数量、误推和漏推数，由你确认是否写入；
12. 确认后更新 `config.toml`，同时把旧配置备份到 `data/config-backups/`；
13. 每次校准的论文、你的判断、AI 分数和中英文内容保存在 `data/calibration/`，
    便于复查。

默认至少需要 8 个有效回答，而且必须同时包含“值得推送”和“不值得推送”，否则不会
修改配置。样本越多、跨越的研究主题和日期越丰富，阈值越可靠；建议使用一段时间后
分几天重复校准，而不是把一次小样本当作最终标准。

可在 `config.toml` 调整每轮样本数：

```toml
[calibration]
sample_size = 24
min_answers = 8
prescreen_pool_size = 60
min_prescreen_relevance = 3
max_arxiv_fraction = 0.25
search_window_days = 30
max_search_days = 365
max_prescreen_candidates = 240
include_arxiv = false
batch_size = 4
```

其中：

- `prescreen_pool_size` 越大，AI 有更多论文可比较，但耗时和模型费用也越高；
- `min_prescreen_relevance` 是展示前的最低相关性分数，调高会减少无关题目；
- `include_arxiv = false` 表示校准完全不查询 arXiv；这不会关闭日常 arXiv 推送。
  如果以后重新开启，`max_arxiv_fraction` 再负责限制它在候选和题目中的最大比例；
- `batch_size = 4` 是校准专用 AI 批次大小。数值越小越稳定，但调用次数会增加；
- `search_window_days` 是每一轮向前搜索的天数；题目不足时会自动开始下一轮；
- `max_search_days` 和 `max_prescreen_candidates` 是安全上限。想搜索更久可以提高，
  但会显著增加网络等待时间和模型费用。

校准会调用 OpenCode，因而需要模型额度。搜索和 AI 翻译是耗时最长的两步，程序会在
开始前说明并显示逐来源、逐批次、逐轮次进度和用时。写入阈值前始终会询问，选择
`n` 可只查看建议而不修改配置。一键安装最后也会询问是否立即校准；默认 `No` 会直接使用默认参数，
以后双击 `校准评分.cmd` 仍可随时校准。

## 七、程序如何判断论文

1. Crossref 按 ISSN 查询配置中的期刊；arXiv RSS/API 按配置的分类查询当日预印本。
2. Crossref 的接受日期与在线/纸本发表日期分别保存，用于状态标记和排序。
3. OpenCode 通过只读 Zotero MCP 抽样查看收藏、标题、摘要、笔记和标注，生成可复用
   的研究画像，而不是把整个文献库塞进一次对话。
4. 每篇候选论文获得 0–10 分的相关性、简单性和趣味性评分。
5. 只有三项同时达到 `config.toml` 中的阈值才会入选。
6. OpenCode 优先查看出版社页面或开放全文，不会绕过付费墙，并在报告中标明依据是
   全文、摘要还是元数据。

本项目中的两个概念：

- **MCP**：让 OpenCode 真正查询 Zotero 内容的连接器；
- **Skill**：规定 OpenCode 如何抽样、评分和写摘要的工作规则，位于
  `.opencode/skills/daily-paper-review/SKILL.md`。

## 八、常见故障

### 提示找不到 OpenCode

- 确认 `opencode --version` 能在 Windows PowerShell 中运行；
- 如果只在 WSL 中安装，请再安装 Windows 原生版；
- 新安装后可以在向导中按 Enter 重新检测，必要时重开一键配置窗口。

### 提示 23120 端口未监听

- 保持 Zotero 桌面版打开；
- 确认 Zotero MCP Plugin 已启用；
- 确认端口是 `23120`；
- 重启 Zotero 后，在向导中按 Enter 重试；
- 检查防火墙或安全软件是否阻止 Zotero 的本机连接。

### 研究画像生成失败

- 先确认 Zotero 中确实有论文、摘要、PDF或笔记；
- 确认 OpenCode 已通过 `/connect` 配置可用模型；
- 确认模型额度和网络正常；
- 保持 Zotero 打开，再次运行一键配置。

### 自动任务没有运行

- 在 Windows“任务计划程序”中查找 `Daily Paper Scout`；
- 确认电脑没有长期关机、项目文件夹没有被移动；
- 重新运行一键配置可更新任务时间和路径。

## 九、隐私、准确性和费用

- Zotero MCP 只监听本机地址；本项目要求 OpenCode 只读访问，不修改 Zotero。
- Zotero 中被 OpenCode 读取的内容是否发送给模型供应商，取决于你的 OpenCode
  模型配置和供应商隐私政策。
- 公共 ntfy.sh 主题不是私密账号空间。随机长主题能降低被猜中的风险，但不等于端到端
  加密或严格访问控制。
- Crossref 可能延迟登记论文。默认回看三天，并通过 DOI 去重，避免重复推送。
- “接受/发表”状态依赖出版社提交给 Crossref 的字段，缺失或延迟时可能判断不准。
- arXiv 是预印本来源，内容通常尚未经过正式同行评审。
- Crossref 并非总有摘要；AI 会尽量读取公开页面，但不会绕过付费墙。
- AI 评分是发现和排序辅助，不是同行评审，也可能出现遗漏或判断错误。
- 候选数量、批次大小、期刊数量和所选模型共同决定运行时间与模型费用。

## 十、开发与测试

```powershell
py -m unittest discover -s tests -v
```

一键配置脚本支持自动化参数，例如：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup.ps1 `
  -NonInteractive -DisableNotifications -SkipProfile -SkipTask -SkipDailyRun
```
