<div align="center">

<img src="app/src/renderer/assets/icon-256.png" width="112" alt="白银之城 事务局 图标">

# 白银之城 事务局 · Silver Palace Bureau

**《白银之城》(Silver Palace) PC 版的模组管理器与便利工具箱。**<br>
战斗辅助（自动化解与闪避）· 希尔伯特旅馆自动通关 · 锁箱密码 · 咖啡工坊自动游玩 · 礼物图鉴 · 探索清单 ·
以及标记、字幕、镜头和雾宁短马尾等模组（自游戏 1.0.1.9 起暂停）。

[![最新版本](https://img.shields.io/github/v/release/MurasakiYou/silver-palace-bureau?label=%E4%B8%8B%E8%BD%BD&color=e2c18b)](https://github.com/MurasakiYou/silver-palace-bureau/releases/latest)
[![下载量](https://img.shields.io/github/downloads/MurasakiYou/silver-palace-bureau/total?label=%E4%B8%8B%E8%BD%BD%E9%87%8F&color=80ddc3)](https://github.com/MurasakiYou/silver-palace-bureau/releases)
![Windows 10/11](https://img.shields.io/badge/%E5%B9%B3%E5%8F%B0-Windows%2010%20%7C%2011-1f6feb)
[![MCP](https://img.shields.io/badge/AI-MCP-b9a6ff)](docs/mcp.md)
[![MIT](https://img.shields.io/badge/%E8%AE%B8%E5%8F%AF-MIT-lightgrey)](LICENSE)

[English](README.md) · **简体中文**

<img src="docs/images/hero-zh.png" alt="事务局界面：战斗辅助与希尔伯特旅馆、玩法开关、探索清单" width="100%">

</div>

> [!WARNING]
> **游戏更新 1.0.1.9（2026-12-16）会在启动时卸载所有模组，游戏内模组已暂停。** 各类标记、字幕增强、镜头解锁、隐藏 UID、角色不透明和雾宁发型在当前版本都不起作用，而且游戏会记录它发现的模组文件，所以事务局不再开启它们，并提供一键关闭已安装的模组。所有在游戏外运行的功能仍可正常使用：**战斗辅助、希尔伯特旅馆、锁箱密码、咖啡工坊自动游玩和图鉴**。进展见 [issue #2](https://github.com/MurasakiYou/silver-palace-bureau/issues/2)。

## 下载

| 文件 | 适用 |
|---|---|
| [**Silver-Palace-Bureau-Setup.exe**](https://github.com/MurasakiYou/silver-palace-bureau/releases/latest/download/Silver-Palace-Bureau-Setup.exe) | 推荐。安装版，带开始菜单快捷方式。 |
| [Silver-Palace-Bureau-portable.zip](https://github.com/MurasakiYou/silver-palace-bureau/releases/latest/download/Silver-Palace-Bureau-portable.zip) | 免安装版：解压到任意位置，运行 `Silver Palace Bureau.exe`。 |

适用于官方启动器（`SilverPalaceLauncherGlobal`）安装的 **国际服 PC 客户端**，已在游戏版本 **1.0.1.11** 上测试。
支持任意分辨率和窗口模式，并自动适配 Windows 显示缩放。

## 功能

| | 功能 | 说明 |
|---|---|---|
| 🧭 | **探索标记** | 在屏幕上（可穿墙）标出 100 米内最近的 5 个宝箱、迷失包裹、小游戏和未发现的思维图钉；附近没有时，标出全城最近的一个。在**集群噩梦**中（那里没有小地图）标出剩下的全部宝箱（需同时开启谜题道具标记）。打开后标记自动消失。 |
| 🔌 | **谜题道具标记** <sup>测试</sup> | 谜题进行中，标出它要你寻找的每个物品：**电激核心**（关闭故障电网、打开误锁电门）、**重现街景**的物件、**古迹修复**的碎片、**重启极锥**的电胞。物品归位后标记消失。 |
| ⚔️ | **战斗辅助** <sup>测试</sup> <sup>新</sup> | 适用于简化模式。战斗开始时自动锁定并按住普通攻击，在慢动作提示时自动**化解**和**闪避**，战斗结束后松开。切换到其他窗口时也能继续战斗。游戏中按 **F9** 开关。支持任意游戏语言。 |
| 🏨 | **希尔伯特旅馆自动通关** <sup>测试</sup> <sup>新</sup> | 替你完成一次希尔伯特旅馆：开始战斗、战斗、选择最好的奖励卡、在商店花掉入住招待券（品质优先）、走向下一扇门并结算。按 **F10** 停止。需要英文游戏文本。 |
| 🔐 | **锁箱密码** <sup>测试</sup> <sup>新</sup> | 靠近觅闻锁箱时，保险箱的 4 位密码显示在小地图旁。通过识别小地图实现，不改动任何游戏文件，当前游戏版本可用。支持任意游戏语言。 |
| 💬 | **字幕增强** | 对话字幕放大到 120%，说话人姓名以金色显示在上方，并加上柔和的深色衬底。 |
| 🙈 | **隐藏 UID 与延迟** | 去掉左下角的 UID 和网络延迟，适合直播、录像和截图。 |
| 🎥 | **解锁镜头俯仰** <sup>测试</sup> | 上下视角可达 89.9°，不再受 35° 仰角 / 60° 俯角限制。 |
| 🧍 | **角色不透明** <sup>测试</sup> | 镜头靠近时角色不再变透明。 |
| 💇 | **雾宁：短马尾 · 去掉胸前卷发** <sup>测试</sup> | 女主角的两个独立开关：长马尾改为短而分明的发束；去掉肩前的螺旋卷发。 |
| ☕ | **咖啡工坊自动游玩** | 在游戏任意位置启动：自动前往咖啡工坊，游玩**峰值营业**并领取奖励，直到**空闲行程**降到你设定的下限。可设置每天在你离开电脑时自动运行一次。 |
| 🗺️ | **探索清单** | 各街区还剩多少宝箱和迷失包裹，游戏中实时更新。 |
| 🎁 | **礼物图鉴** | 每个角色的心仪礼物、增加的默契度，以及在内幕交换用古董币购买的价格，中英双语。 |
| 🤖 | **支持 AI 助手** | 内置 [MCP 服务器](docs/mcp.md)，Claude、ChatGPT、Cursor 等 AI 助手可以查看和切换你的模组。 |

战斗辅助、希尔伯特旅馆、锁箱密码和咖啡工坊自动游玩只读取屏幕并像真人一样按键，从不改动游戏的文件、内存或网络通信。
战斗辅助、希尔伯特旅馆和咖啡工坊自动游玩每次启动时会请求一次管理员权限：游戏以管理员身份运行，Windows 只允许同等权限的程序向它发送输入。
<sup>测试</sup> = 我测试可用，仍在收集更多反馈。[欢迎告诉我使用情况。](https://github.com/MurasakiYou/silver-palace-bureau/issues/new/choose)

## 快速开始

1. **下载并运行** `Silver-Palace-Bureau-Setup.exe`。Windows SmartScreen 可能提示“未知发布者”（程序未做代码签名）：
   点击 **更多信息 → 仍要运行**。
2. **打开事务局。** 它会自动找到游戏。找不到时，在 **设置 → 游戏目录 → 更改目录** 中选择 `SilverPalaceLauncherGlobal` 文件夹。
3. **打开你想要的功能。** 游戏中按 **Alt+D** 呼出面板（可在设置中更改快捷键）。

在 **设置 → 语言** 中可切换简体中文。开启 **设置 → 开机自启** 后，每次玩游戏快捷键都随时可用。

## 工作原理

- 模组是普通的虚幻引擎 5 **pak / IoStore 文件**，游戏启动时从 `Content\Paks` 加载，和其他 UE5 模组一样。
  事务局负责放入和移除，**每个文件复制前后都做 SHA-256 校验**，并且绝不删除不是它安装的文件。
- **游戏运行时**的改动会排队，游戏一关闭就应用。即时开关的模组读取游戏 `Saved\Bureau` 目录中的一个小标记文件。
- **脚本类模组**只替换游戏某个 Lua 脚本里的一个函数，脚本的其余部分保持原样。源码在 [`builder/`](builder/)。
- **咖啡工坊机器人**读取屏幕画面，像玩家一样发送普通的鼠标点击和按键，不读写游戏内存。详见[它的玩法](docs/coffeehouse-notes.md)。
- 事务局本身从不读写游戏内存、不注入游戏、不触碰网络通信。唯一的联网行为是可关闭的“检查 GitHub 上是否有新版本”。

## 配合 AI 助手使用（MCP）

事务局内置 [Model Context Protocol](https://modelcontextprotocol.io) 服务器，AI 助手可以回答“白日大道还剩哪些宝箱？”
或执行“打开探索标记”。在事务局中：**设置 → AI 助手 → 复制 MCP 配置**，粘贴到你的客户端（Claude Desktop、Claude Code、
Cursor、ChatGPT 桌面版、VS Code 等）后重启即可。

工具：`get_status`、`set_mod`、`exploration_left`、`gift_guide`、`coffee_bot`。详见 [docs/mcp.md](docs/mcp.md)。

## 常见问题

<details>
<summary><b>会被封号吗？</b></summary>

在网络游戏中使用任何模组或自动化工具都可能违反用户协议，没有人能保证绝对不会被封号。我能说明的是：事务局不碰游戏内存和网络通信，
模组只改变你自己的游戏画面，咖啡工坊机器人以接近真人的节奏操作。请自行判断，风险自负。
</details>

<details>
<summary><b>游戏更新后出现异常。</b></summary>

当白银之城的版本高于模组的适配版本时，事务局会显示提示。请关闭受影响的模组（游戏关闭时会被移除），然后到
[发布页](https://github.com/MurasakiYou/silver-palace-bureau/releases) 查看更新；事务局有新版本时也会提醒你。旧版本安装的文件会自动更新。
</details>

<details>
<summary><b>提示“Windows 阻止写入游戏目录”。</b></summary>

游戏装在受保护的目录（例如 `C:\Program Files`）。退出事务局，右键选择 **以管理员身份运行**。这样咖啡工坊机器人启动时也不会再弹出权限提示。
</details>

<details>
<summary><b>咖啡工坊机器人无法启动或迷路。</b></summary>

- 请在 Windows 权限提示中点“是”：游戏以管理员身份运行，机器人也必须如此。
- 目前它识别的是**英文**游戏界面，需要 **16:9** 窗口或全屏（分辨率不限）。中文界面支持在计划中。
- 关闭遮挡游戏顶部或右侧的悬浮窗（帧数显示等）。
- 日志和无法识别的画面截图在 `%APPDATA%\Silver Palace Bureau\coffee`，反馈问题时请附上。
</details>

<details>
<summary><b>杀毒软件报 coffee-bot.exe。</b></summary>

机器人是用 PyInstaller 打包的 Python 程序，部分杀毒软件习惯性误报。它由 [`automation/`](automation/) 通过
[`scripts/release.ps1`](scripts/release.ps1) 构建，每个版本都附带 SHA-256 校验值。
</details>

<details>
<summary><b>如何卸载？</b></summary>

先关闭所有模组（游戏关闭时会立即移除），再在 Windows 设置 → 应用 中卸载事务局。设置和日志在 `%APPDATA%\Silver Palace Bureau`。
不用事务局时：从 `...\Silver Palace\SilverPalace\Content\Paks` 删除以 `pakchunk0-` 开头、`_99_P` 结尾的文件即可。
</details>

<details>
<summary><b>支持国服、Epic/Steam 版、主机或手机吗？</b></summary>

目前针对官方启动器安装的国际服 PC 客户端构建和测试。其他 PC 版本如果文件一致可能也能用：请手动选择游戏目录，并在 issue 中告诉我结果。
主机和手机不支持。
</details>

## 反馈问题

[提交 issue](https://github.com/MurasakiYou/silver-palace-bureau/issues/new/choose)，写明你的操作、预期结果，并附上
**设置 → 关于 → 打开日志文件夹** 中的日志。请不要发布你的 UID、账号名或带个人信息的完整截图。想法和问题欢迎在
[讨论区](https://github.com/MurasakiYou/silver-palace-bureau/discussions) 交流，中文英文都可以。

## 自行构建

应用使用 Electron（`app/`），机器人和模组构建脚本使用 Python（`automation/`、`builder/`）。详见 [docs/building.md](docs/building.md)。

## 法律声明

事务局是玩家自制的非官方工具，与 Silver Studio、乐元素 (Happy Elements)、Elementa 无关，也未获其认可或赞助。
“白银之城 / Silver Palace”及全部游戏内容归其所有者。本仓库源码采用 MIT 许可，不包含游戏文件：机器人的识别模板只是游戏界面的小块截图，构建脚本也只引用它们修改的少数脚本函数。
如权利人希望修改或移除任何内容，请[提交 issue](https://github.com/MurasakiYou/silver-palace-bureau/issues)，我会尽快回应。
