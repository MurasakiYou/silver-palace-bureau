"use strict";
// Simplified Chinese, using the game's own Chinese terms (from its c_zh text table).
// Static text is translated once at start; app.js wraps the text it sets in t().
const ZH = {
  "Silver Palace": "白银之城",
  "The Bureau": "事务局",
  "Settings": "设置",
  "Close (Esc)": "关闭 (Esc)",
  "Close": "关闭",
  "Interface": "界面",
  "Gameplay": "玩法",
  "Wardrobe": "衣橱",
  "Automation": "自动化",
  "Compendium": "图鉴",
  "Native subtitles": "字幕增强",
  "Larger dialogue text on a dark backdrop": "对话字幕放大，并加上深色衬底",
  "Hide UID & ping": "隐藏 UID 与延迟",
  "Removes the UID and latency from the bottom-left corner, for streams and screenshots": "去掉左下角的 UID 和网络延迟，适合直播和截图",
  "Exploration": "探索",
  "Exploration markers": "探索标记",
  "Marks up to 5 chests, Lost Packages, mini-games and undiscovered Cognito Pins within 100 m, or the nearest one in the city. In Collective Nightmares, every chest left (needs Puzzle item markers too). Switches instantly while you play.":
    "标出 100 米内最多 5 个宝箱、迷失包裹、小游戏和未发现的思维图钉；附近没有时，标出全城最近的一个。在集群噩梦中标出剩下的全部宝箱（需同时开启“谜题道具标记”）。游戏中即时开关。",
  "Puzzles": "谜题",
  "Puzzle item markers": "谜题道具标记",
  "Marks what a running puzzle sends you to find: Electrified Cores, Streetscape Recreation objects, Ruins Restoration shards and Spinotrode Voltacells. Each marker goes once its item is in place. Switches instantly while you play.":
    "标出进行中的谜题要你寻找的物品：电激核心、重现街景的物件、古迹修复的碎片和重启极锥的电胞。物品归位后标记自动消失。游戏中即时开关。",
  "Show safe passcodes": "显示保险箱密码",
  "The Challenger's Lockbox objective shows that safe's passcode. Switches instantly while you play.": "觅闻锁箱的任务目标直接显示该保险箱的密码。游戏中即时开关。",
  "Camera": "镜头",
  "Free camera pitch": "解锁镜头俯仰",
  "Look up and down to 89.9° instead of the 35° up / 60° down limit": "上下视角可达 89.9°，不再受 35° 仰角 / 60° 俯角限制",
  "Solid characters": "角色不透明",
  "Characters no longer turn transparent when the camera is close. Switches instantly while you play.": "镜头靠近时角色不再变透明。游戏中即时开关。",
  "Munin": "雾宁",
  "Short ponytail": "短马尾",
  "Reshapes the long ponytail into short, separate locks": "把长马尾改成短而分明的发束",
  "No front curl": "去掉胸前卷发",
  "Removes the drill curl in front of her shoulder": "去掉肩前的螺旋卷发",
  "Coffeehouse": "咖啡工坊",
  "Peak Service bot": "峰值营业自动游玩",
  "Works from anywhere in the game: travels to the Coffeehouse, plays Peak Service and claims rewards until Free Time is down to your floor. Moving your mouse pauses it. Needs the game in English, in a 16:9 window or full screen.":
    "在游戏任意位置启动：自动前往咖啡工坊，游玩峰值营业并领取奖励，直到空闲行程降到你设定的下限。移动鼠标即暂停。需要英文游戏界面，16:9 窗口或全屏。",
  "Keep Free Time ≥": "保留空闲行程 ≥",
  "Spend Free Time": "消耗空闲行程",
  "Run once a day": "每天运行一次",
  "Spends all Free Time once you have been away from the PC for 5 minutes, at or after the time below. The game must be open.":
    "到达下方时间后，只要电脑闲置 5 分钟，就消耗全部空闲行程。游戏需保持打开。",
  "Not before": "不早于",
  "Left to find": "尚未找到",
  "Appears once you have been in the city with Exploration markers on.": "开启探索标记并进入城区后显示。",
  "Updates while you play. Hidden mini-games are missing until you trigger them.": "游戏中实时更新。隐藏的小游戏在触发前不会列出。",
  "Favourite gifts": "心仪礼物",
  "Trust per gift, and its price in Antique Coins at the Curio Exchange. The 2,000-coin gifts give the most Trust for your coins.":
    "每件礼物增加的默契度，以及在内幕交换用古董币购买的价格。2,000 古董币的礼物最划算。",
  "Game folder": "游戏目录",
  "Looking for Silver Palace…": "正在查找白银之城…",
  "Change folder": "更改目录",
  "Language": "语言",
  "Overlay shortcut": "呼出快捷键",
  "Change shortcut": "更改快捷键",
  "Startup": "启动",
  "Start with Windows": "开机自启",
  "Waits in the tray, so the shortcut works as soon as Silver Palace is open": "在托盘中待命，打开白银之城后即可用快捷键呼出",
  "Close with Silver Palace": "随游戏关闭",
  "Applies queued mods and exits after the game closes": "游戏关闭后应用排队中的模组并退出",
  "AI assistants": "AI 助手",
  "Let Claude, ChatGPT, Cursor or any MCP client check and switch your mods. Copy the config into your client's MCP settings.":
    "让 Claude、ChatGPT、Cursor 等支持 MCP 的客户端查看和切换你的模组。把配置粘贴到客户端的 MCP 设置中即可。",
  "Copy MCP config": "复制 MCP 配置",
  "How to use": "使用说明",
  "About": "关于",
  "Check for updates": "检查更新",
  "Asks GitHub for the latest release now and then. Nothing else is sent.": "不时向 GitHub 查询最新版本，不发送任何其他信息。",
  "Report a problem": "反馈问题",
  "Open log folder": "打开日志文件夹",
  "GitHub page": "GitHub 主页",
  "Quit Bureau": "退出",
  "Waiting for Silver Palace…": "等待白银之城启动…",
  // set by app.js
  "Beta": "测试",
  "Off": "关闭",
  "Active": "已启用",
  "Hidden": "已隐藏",
  "Installs on exit": "退出游戏后安装",
  "Removes on exit": "退出游戏后移除",
  "Update ready": "可更新",
  "Unknown files": "未知文件",
  "Not built": "缺少文件",
  "Not set up": "未安装",
  "Running": "运行中",
  "Stopping": "正在停止",
  "Stop": "停止",
  "Done": "已完成",
  "left": "剩余",
  "Chests": "宝箱",
  "Lost packages": "迷失包裹",
  "personal gift": "专属礼物",
  "Enabled": "已开启",
  "Stock game files": "原版游戏文件",
  "queued for game exit": "项待游戏关闭后应用",
  "mods active": "个模组已启用",
  "Queued: changes apply when Silver Palace closes and take effect on the next launch.": "已排队：关闭白银之城时自动应用，下次启动生效。",
  "Silver Palace was not found. Choose its folder in Settings.": "未找到白银之城，请在设置中选择游戏目录。",
  "Choose folder": "选择目录",
  "Silver Palace has been updated since these mods were built. If something looks wrong, switch that mod off and check for a Bureau update.":
    "这些模组构建后白银之城已更新。如有异常，请关闭对应模组并检查事务局更新。",
  "A new version of the Bureau is available:": "事务局有新版本：",
  "Download": "下载",
  "Game version": "游戏版本",
  "mods built for": "模组适配版本",
  "Silver Palace was not found in that folder.": "该目录中没有找到白银之城。",
  "Copied. Paste it into your MCP client's settings.": "已复制，请粘贴到 MCP 客户端的设置中。",
  "Press keys… (Esc cancels)": "请按下快捷键…（Esc 取消）",
  "Example: Alt+D, Alt+Q, Ctrl+Shift+S, or F7": "例如：Alt+D、Alt+Q、Ctrl+Shift+S 或 F7",
  "Global shortcut set to": "快捷键已设为",
  "Could not register shortcut.": "无法注册该快捷键。",
  "Up to date": "已是最新版本",
  "Version": "版本",
  "Windows blocked writing to the game folder. Quit the Bureau and run it as administrator (right-click → Run as administrator).": "Windows 阻止写入游戏目录。请退出事务局，然后右键“以管理员身份运行”。",
  "Choose your Silver Palace folder in Settings first.": "请先在设置中选择白银之城的游戏目录。",
};

let LANG = "en";
const t = (s) => (LANG === "zh" && ZH[s]) || s;

/** Pick the language ("en", "zh", or "" for Windows' language) and translate the page's static text. */
function setLanguage(choice, locale) {
  LANG = choice || (/^zh/i.test(locale || "") ? "zh" : "en");
  document.documentElement.lang = LANG === "zh" ? "zh-CN" : "en";
  if (LANG !== "zh") return;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node; (node = walker.nextNode());) {
    const key = node.nodeValue.trim();
    if (key && ZH[key]) node.nodeValue = node.nodeValue.replace(key, ZH[key]);
  }
  for (const el of document.querySelectorAll("[title],[aria-label]")) {
    for (const attr of ["title", "aria-label"]) {
      const v = el.getAttribute(attr);
      if (v && ZH[v]) el.setAttribute(attr, ZH[v]);
    }
  }
}
