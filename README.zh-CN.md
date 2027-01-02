<div align="center">

<img src="app/src/renderer/assets/icon-256.png" width="112" alt="白银之城 事务局 图标">

# 白银之城 事务局 · Silver Palace Bureau

**《白银之城》(Silver Palace) PC 版便利工具箱。**<br>
探索标记 · 战斗辅助（自动化解与闪避）· 希尔伯特旅馆自动通关 · 咖啡工坊自动游玩 ·
探索清单与礼物图鉴 · 少量自带模组。可与 Aurora Launcher 一起使用。

[![最新版本](https://img.shields.io/github/v/release/MurasakiYou/silver-palace-bureau?label=%E4%B8%8B%E8%BD%BD&color=e2c18b)](https://github.com/MurasakiYou/silver-palace-bureau/releases/latest)
[![下载量](https://img.shields.io/github/downloads/MurasakiYou/silver-palace-bureau/total?label=%E4%B8%8B%E8%BD%BD%E9%87%8F&color=80ddc3)](https://github.com/MurasakiYou/silver-palace-bureau/releases)
![Windows 10/11](https://img.shields.io/badge/%E5%B9%B3%E5%8F%B0-Windows%2010%20%7C%2011-1f6feb)
[![MCP](https://img.shields.io/badge/AI-MCP-b9a6ff)](docs/mcp.md)
[![MIT](https://img.shields.io/badge/%E8%AE%B8%E5%8F%AF-MIT-lightgrey)](LICENSE)

[English](README.md) · **简体中文**

<img src="docs/images/launcher-zh.png" alt="事务局启动器：带 6 个模组启动白银之城（仅限本次），以及模组开关" width="100%">

</div>

> [!NOTE]
> **想用 GameBanana 上的模组？** 请使用 Daturaxoxo 的 [Aurora Launcher](https://github.com/Daturaxoxo/Aurora)。
> 事务局不是模组管理器，而是一套工具，无论你用什么方式启动游戏都能配合使用。已经在用 Aurora？在设置中开启
> **我使用 Aurora Launcher**，事务局自带的模组也会通过 Aurora 加载（见[常见问题](#常见问题)）。不用 Aurora 时，
> 事务局的 **启动** 按钮会通过 Aurora 的加载器 Everlight 只在本次游戏加载自带模组，游戏关闭后自动移除。

## 下载

[**下载 Windows 安装程序**](https://github.com/MurasakiYou/silver-palace-bureau/releases/latest/download/Silver-Palace-Bureau-Setup.exe)

关闭游戏和事务局后运行安装程序。原免安装版用户安装后请从开始菜单启动事务局，设置会自动保留。后续版本点击 **更新并重启** 即可。

适用于 **国际服 PC 客户端**，已在游戏版本 **1.0.1.11** 上测试。**国服（1.0.0.36）** 为**实验性支持**。
支持任意分辨率和窗口模式，并自动适配 Windows 显示缩放。

## 功能

- **日常奖励**从开放世界进入城市地产、待办事项和侦探行令。单独选择**城市地产协助**只处理地产，领取库存收益，并通过一键协助再次派遣已完成协助的队伍。
- **养成与合成**在已打开的界面操作。助手识别到战斗暂停菜单时会停止，请先退出战斗再重新启动助手。输入已选角色或动机的等级变化（如 `1>20`）、突破后的等级上限（如 `50/60`）或手法英文名。请先核对消耗。合成时选择配方，将数量设为 1，再输入产物英文名和目标数量。
- **内幕交换购买**支持 19 种素材。显示目标素材，或打开详情并将数量设为 1，在事务局中选择相同素材及目标数量。启动前请核对古董币总价。助手逐次核对数量和价格，最后确认购买一次。
- 新助手需要**英文游戏界面和 16:9 画面**。可在后台运行，请保持游戏窗口开启且不要最小化。后台点击会短暂移动鼠标并复位，请避免同时拖动。按 F10 停止。操作后请在游戏内核对结果。
- **1.7.0 后台运行**：咖啡工坊无需模组即可在后台赶路、营业和领奖。要在希尔伯特旅馆全程后台移动，请先在探索中开启**希尔伯特旅馆导航**，再带模组启动。该模组会在入住期间将房间导航信息写入游戏本地缓存。标准启动依靠画面识别，需要转动视角时会提示切回前台。战斗辅助也能识别手柄肩键提示。
- **图鉴 → 角色技能指南**收录 20 位角色的起手、循环和各等级技能数值。离线可查，支持中英文，可固定最多四位角色并保留所选技能等级切换查看。连招仅供参考。

| | 功能 | 说明 |
|---|---|---|
| ▶️ | **带模组启动** | 选好模组，点击 **启动白银之城**。事务局把模组和 Everlight 复制进游戏目录，打开官方启动器，并在游戏关闭后清理（即使事务局先被关闭也会清理）。两次游戏之间游戏目录里不留任何东西。 |
| 🧭 | **探索标记** | 在屏幕上（可穿墙）标出 100 米内最近的 5 个探索目标，附近没有时标出当前地图层最近的一个。包括宝箱、迷失包裹、邮筒、画作、唱片、部分典籍馆藏、街谈巷议、小游戏和未发现的思维图钉。NPC 位置加载后才会显示标记，对话可能需要满足前置条件。在**集群噩梦**中（那里没有小地图）标出剩下的全部宝箱（需同时开启谜题道具标记）。 |
| 🔌 | **谜题道具标记** | 谜题进行中，标出它要你寻找的每个物品：**电激核心**（关闭故障电网、打开误锁电门）、**重现街景**的物件、**古迹修复**的碎片、**重启极锥**的电胞。物品归位后标记消失。 |
| ⚔️ | **战斗辅助** | 适用于简化模式。战斗开始时自动锁定并按住普通攻击，在慢动作提示时自动**化解**和**闪避**（键盘、Xbox 或 PlayStation 手柄），战斗结束后松开。切换到其他窗口时也能继续战斗。游戏中按 **F9** 开关。支持任意游戏语言。 |
| 📅 | **日常奖励与城市地产协助** <sup>测试</sup> <sup>新</sup> | 领取库存收益，再次派遣已完成协助的队伍。日常奖励还会领取待办事项和侦探行令奖励。需要英文游戏界面和 16:9 画面，按 **F10** 停止。 |
| 🛠️ | **养成、合成与内幕交换购买** <sup>测试</sup> <sup>新</sup> | 打开对应界面，核对消耗后再启动养成、合成或素材购买。需要英文游戏界面和 16:9 画面，按 **F10** 停止。 |
| 📖 | **角色技能指南** <sup>新</sup> | 离线查看 20 位角色的起手、推荐循环和各等级技能数值，支持英文和简体中文。 |
| 🏨 | **希尔伯特旅馆自动通关** <sup>测试</sup> | 替你完成一次希尔伯特旅馆：开始战斗、战斗、选择最好的奖励卡、在商店花掉入住招待券（品质优先）、走向下一扇门并结算。可选：在最后一个房间消耗精力领取住宿激励。按 **F10** 停止。支持英文和简体中文，适用 16:9 画面（含 2560×1440）。 |
| 🃏 | **红藤秘弈自动通关** <sup>测试</sup> | 逐个牌组打通你还没通关的红藤秘弈关卡：选择出牌和弃牌、买卖知情者、使用火漆印章，失败后自动重试，并会自己前往牌桌。我实测通关 19 关、失败 4 次，每关约 6-11 分钟。按 **F10** 停止，停下的关卡之后会接着打。支持英文和简体中文，适用 16:9 画面，请让游戏保持在最前。 |
| 🔐 | **保险箱密码** | 觅闻锁箱的任务目标里直接显示保险箱的 4 位密码。随“启动游戏”加载，游戏中即时开关。 |
| 🔇 | **后台静音** | 切到其他窗口时把游戏静音，切回时恢复声音，通过 Windows 音量合成器实现。 |
| 💬 | **字幕增强** | 对话字幕放大到 120%，说话人姓名以金色显示在上方，并加上柔和的深色衬底。 |
| 🙈 | **隐藏 UID 与延迟** | 去掉左下角的 UID 和网络延迟，适合直播、录像和截图。 |
| 🎥 | **解锁镜头俯仰** | 上下视角可达 89.9°，不再受 35° 仰角 / 60° 俯角限制。 |
| 🧍 | **角色不透明** | 镜头靠近时角色不再变透明。 |
| 💇 | **雾宁：短马尾 · 去掉胸前卷发** | 女主角的两个独立开关：长马尾改为短而分明的发束；去掉肩前的螺旋卷发。 |
| ☕ | **咖啡工坊自动游玩** | 在游戏任意位置启动：自动前往咖啡工坊，游玩**峰值营业**并领取奖励，直到**空闲行程**降到你设定的下限。可设置每天在你离开电脑时自动运行一次。 |
| 🗺️ | **探索清单** | 显示各街区宝箱、迷失包裹、邮筒、画作和唱片的剩余数量与总数，下水道单独统计。图鉴加载后，还会统计已知位置的典籍馆藏和街谈巷议条目的解锁进度。游戏中实时更新。 |
| 🎁 | **礼物图鉴** | 每个角色的心仪礼物、增加的默契度，以及在内幕交换用古董币购买的价格，中英双语。 |
| 🤖 | **支持 AI 助手** | 内置 [MCP 服务器](docs/mcp.md)，Claude、ChatGPT、Cursor 等 AI 助手可以查看和切换你的模组。 |

战斗辅助、希尔伯特旅馆、红藤秘弈和咖啡工坊自动游玩只读取屏幕并像真人一样使用键鼠，从不改动游戏的文件、内存或网络通信。
它们每次启动时会请求一次管理员权限：游戏以管理员身份运行，Windows 只允许同等权限的程序向它发送输入。
<sup>测试</sup> = 我测试可用，仍在收集更多反馈。[欢迎告诉我使用情况。](https://github.com/MurasakiYou/silver-palace-bureau/issues/new/choose)

## 快速开始

1. **下载并运行** `Silver-Palace-Bureau-Setup.exe`。Windows SmartScreen 可能提示“未知发布者”（程序未做代码签名）：
   点击 **更多信息 → 仍要运行**。
2. **打开事务局。** 它会自动找到游戏。找不到时，在 **设置 → 游戏目录 → 更改目录** 中选择 `SilverPalaceLauncherGlobal` 或 `SilverPalaceLauncherCN` 文件夹。
   如果启动器单独安装，请按提示选择官方 `Launcher.exe`。之后可在 **设置 → 游戏目录 → 选择启动器** 中更改。
3. **打开你想要的功能，然后点击“启动白银之城”**，在官方启动器中点击开始游戏。首次带模组启动时会从 Aurora 的 GitHub
   下载 Everlight。游戏中按 **Alt+D** 呼出面板（可在设置中更改快捷键）。

在 **设置 → 语言** 中可切换简体中文。开启 **设置 → 开机自启** 后，每次玩游戏快捷键都随时可用。

### 希尔伯特旅馆断点续跑

点击**停止**或按 **F10** 后，如果仍在同一局旅馆中，选择**继续本局**。助手会重新识别当前画面，恢复房间进度、战斗和选卡统计、购买数量、招待券余额及本房间的商店完成状态。此功能无法恢复游戏存档。选择**开始新一局**会清空本局统计。两种启动方式都使用当前设置。若停止前已经尝试消耗精力领取奖励，续跑后会跳过再次领取。

排查卡门等问题时，在**自动化 → 希尔伯特旅馆**开启**导航诊断日志**，点击**打开日志文件夹**查看 `hilbert.log`。助手识别画面时，约每 3 秒额外记录一次运行状态、房间进度、目标位置和识别耗时。默认关闭，可在运行中切换，开启后持续生效，需手动关闭。

命令行可用 `helper.exe hilbert --resume-current`，并指定与上次相同的 `--log-file`。助手从日志同目录的 `status.json` 读取记录。在该目录创建或移除空文件 `watch-now` 也可开关诊断日志。

## 工作原理

- 模组是普通的虚幻引擎 5 **pak / IoStore 文件**。开关只负责选择。**启动** 时把它们复制到 `Content\Paks\BureauMods`，
  把 Everlight 放进 `Binaries\Win64\Everlight`，再放一个加载它的小包装 DLL（默认 `dbghelp.dll`），然后打开官方启动器。
  **每个文件复制前后都做 SHA-256 校验**。
- **Everlight 不属于事务局。** 首次带模组启动时，事务局从 [Aurora 的 GitHub](https://github.com/Daturaxoxo/Aurora) 下载固定提交中的文件，
  任一文件 SHA-256 不符就拒绝使用。游戏运行时，它修改游戏启动时的 pak 检查，让 `BureauMods` 文件夹保持加载。它遵循 Aurora 自己的许可协议，
  加载器和方法的功劳归 Aurora 团队。
- **游戏关闭时**，事务局删除模组、Everlight 和包装 DLL（只删与自己文件逐字节一致的）。如果事务局先被关闭，会由一个后台小脚本完成。
  每次启动前它都会检查游戏 exe；若模组尚未在该版本上测试，会先提醒你，再由你选择标准启动或仍要带模组启动。
- 即时开关的模组读取游戏 `Saved\Bureau` 目录中的一个小标记文件，所以在游戏中可以立即切换。
- **脚本类模组**只替换游戏某个 Lua 脚本里的一个函数，脚本的其余部分保持原样。源码在 [`builder/`](builder/)。
- **咖啡工坊机器人**读取屏幕画面，像玩家一样发送普通的鼠标点击和按键，不读写游戏内存。详见[它的玩法](docs/coffeehouse-notes.md)。
- 事务局本身从不读写游戏内存、不触碰网络通信。带模组启动时，Everlight 会修改游戏内存中的代码（仅限模组检查）。
  事务局的联网行为只有可关闭的“检查 GitHub 上是否有新版本”和一次性的 Everlight 下载。

## 配合 AI 助手使用（MCP）

事务局内置 [Model Context Protocol](https://modelcontextprotocol.io) 服务器，AI 助手可以回答“白日大道还剩哪些宝箱？”
或执行“打开探索标记”。在事务局中：**设置 → AI 助手 → 复制 MCP 配置**，粘贴到你的客户端（Claude Desktop、Claude Code、
Cursor、ChatGPT 桌面版、VS Code 等）后重启即可。

工具：`get_status`、`set_mod`、`exploration_left`、`gift_guide`、`coffee_bot`。详见 [docs/mcp.md](docs/mcp.md)。

## 常见问题

**使用 Aurora Launcher？**

在设置 → 模组加载器中开启**我使用 Aurora Launcher**。在事务局选择模组，再从 Daturaxoxo 开发的 [Aurora Launcher](https://github.com/Daturaxoxo/Aurora) 启动游戏。事务局在游戏关闭时同步 `AuroraMods` 中的自有文件，游戏中仍可使用即时开关。关闭此设置即可移除事务局的模组文件。

<details>
<summary><b>会被封号吗？</b></summary>

在网络游戏中使用任何模组或自动化工具都可能违反用户协议，没有人能保证绝对不会被封号。我能说明的是：模组只改变你自己的游戏画面，
自动化功能都在游戏外运行。**带模组启动是风险最高的部分**：自 1.0.1.9 起它需要 Everlight 在内存中修改游戏的模组检查，而游戏受 AntiCheatExpert 保护。
我测试时可以正常使用，也没看到 pak 模组的封号报告，但这不是保证。想稳妥一些，就只用 **标准启动** 和游戏外的功能。风险自负。
</details>

<details>
<summary><b>游戏更新后出现异常。</b></summary>

游戏 exe 变化后，事务局会在加载模组前提醒你：模组可能无法加载，也可能被游戏检测到。想稳妥请用 **标准启动**；
选择 **仍要带模组启动** 后，在 exe 再次变化前不会重复提醒。也可以到
[发布页](https://github.com/MurasakiYou/silver-palace-bureau/releases) 查看更新；事务局有新版本时也会提醒你。若某个模组更新后显示异常，下次游戏前把它关掉即可。
</details>

<details>
<summary><b>提示“Windows 阻止写入游戏目录”。</b></summary>

游戏装在受保护的目录（例如 `C:\Program Files`）。退出事务局，右键选择 **以管理员身份运行**。这样各个辅助程序启动时也不会再弹出权限提示。
</details>

<details>
<summary><b>咖啡工坊机器人无法启动或迷路。</b></summary>

- 请在 Windows 权限提示中点“是”：游戏以管理员身份运行，机器人也必须如此。
- 使用**英文**或**简体中文**（实验性支持）游戏界面，窗口或全屏均需 **16:9**，包括 2560×1440。请在可以快速移动的大世界启动。如果导航卡住，可手动打开「峰值营业」。
- 关闭遮挡游戏顶部或右侧的悬浮窗（帧数显示等）。
- 日志和无法识别的画面截图在 `%APPDATA%\Silver Palace Bureau\coffee`，反馈问题时请附上。
</details>

<details>
<summary><b>杀毒软件报 helper.exe。</b></summary>

辅助程序是用 PyInstaller 打包的 Python 程序，部分杀毒软件习惯性误报。它由 [`automation/`](automation/) 通过
[`scripts/release.ps1`](scripts/release.ps1) 构建，每个版本都附带 SHA-256 校验值。
</details>

<details>
<summary><b>如何卸载？</b></summary>

先关闭游戏（游戏关闭时事务局会还原游戏目录），再在 Windows 设置 → 应用 中卸载事务局。设置、日志和下载的 Everlight 在 `%APPDATA%\Silver Palace Bureau`。
手动清理（游戏关闭时）：删除 `Content\Paks\BureauMods`、`Binaries\Win64\Everlight`，以及事务局放在 `SilverPalaceClient-Win64-Shipping.exe` 旁和
`Silver Palace` 文件夹中的 `dbghelp.dll`（或 `winhttp.dll` / `winmm.dll`）。事务局 1.0/1.1 安装的文件在 `Content\Paks` 中，以 `pakchunk0-` 开头、`_99_P` 结尾；1.2 会自动删除它们。
</details>

<details>
<summary><b>支持国服、Epic/Steam 版、主机或手机吗？</b></summary>

国服为实验性支持：模组开关和启动按钮与国际服相同，但模组基于国际服文件制作。新旧客户端并存时，事务局优先选择 `Silver Palace\SilverPalaceGames\Silver Palace`。
如有需要，可在设置中选择对应的官方启动器。国服 1.0.0.36 目前只确认了角色反虚化和探索标记。其他模组如有异常，请先关闭并提交 issue。
Epic 和 Steam 版尚未验证，主机和手机不支持。
</details>

## 反馈问题

[提交 issue](https://github.com/MurasakiYou/silver-palace-bureau/issues/new/choose)，写明你的操作、预期结果，并附上
**设置 → 关于 → 打开日志文件夹** 中的日志。请不要发布你的 UID、账号名或带个人信息的完整截图。想法和问题欢迎在
[讨论区](https://github.com/MurasakiYou/silver-palace-bureau/discussions) 交流，中文英文都可以。

## 自行构建

应用使用 Electron（`app/`），机器人和模组构建脚本使用 Python（`automation/`、`builder/`）。详见 [docs/building.md](docs/building.md)。

## 法律声明

事务局是玩家自制的非官方工具，与 Silver Studio、乐元素 (Happy Elements)、Elementa 无关，也未获其认可或赞助。
“白银之城 / Silver Palace”及全部游戏内容归其所有者。本仓库源码采用 MIT 许可。Everlight 归 Aurora 团队所有，由程序从其仓库下载，本仓库从不包含它。本仓库也不包含游戏文件：机器人的识别模板只是游戏界面的小块截图，构建脚本也只引用它们修改的少数脚本函数。
如权利人希望修改或移除任何内容，请[提交 issue](https://github.com/MurasakiYou/silver-palace-bureau/issues)，我会尽快回应。
