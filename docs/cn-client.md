# 白银之城国服 PC 版 / Mainland China PC client

## 开始使用

1. 在设置中选择国服游戏目录和官方启动器 SilverPalaceLauncherCN\\Launcher.exe。多个版本并存时，请核对两项。若上层有旧副本，请选择 SilverPalaceGames\\Silver Palace。
2. 在「玩法」页找到「国服探索地图与可选脚本」。地图可以随标准启动使用。原有模组仍通过原来的开关和启动流程管理。国服模组兼容性仍为实验性。
3. Alt+D 可打开事务局。后台静音、战斗辅助、简中咖啡工坊、希尔伯特旅馆及礼物图鉴沿用原有入口。咖啡工坊和旅馆请使用 16:9 画面。

## 探索地图

「玩法」页支持直接下载或导入 Gucia Library v1.0.2 的 Web ZIP（约 183 MB）。保留 ZIP 原样，导入前程序会校验 SHA-256。下载来源和资料署名为五号 / Hyperlayer 的非官方玩家地图。

https://github.com/Mercynuonuo/gucia-library-map/releases/tag/v1.0.2

- 游戏在前台时用 Alt+M 查看地图，Esc 返回。可筛选宝箱、邮筒、收藏、任务、采集物、谜题、保险箱，或查看地下楼层和参考图。地面定位只使用前台可见的小地图。使用默认 HUD 比例与 16:9 画面。定位置信度不足、切换窗口、咖啡工坊或旅馆运行时会暂停浮窗。
- 确认的 32 个密码保留前导零。地图记录的是位置，不会跟踪搬运中的物品或副本内的动态目标。进入地下后手动选层。按实际进度勾选已收集项目，图鉴和 MCP 按勾选结果统计。关闭定位后仍可手动查看地图。
- 只有选择下载才会获取地图。导入过程只读取固定版本的 JSON 数据与图片，不执行归档中的脚本。资料与原始声明留在应用数据目录的 gucia-1.0.2，进度单独保存在 cn-map.json。截图不会保存或上传。

## 镜头、界面和衣橱（可选）

这些功能使用单独安装的第三方 UE4SS，可能影响稳定性或触发客户端限制。请先了解游戏规则，自行决定是否使用。标准启动不会停用已安装的第三方组件。无需开启这些功能即可使用地图和屏幕辅助。

1. 完全退出游戏。已验证的组合是国服资源 1.0.0.36、UE 5.4 和 UE4SS 4.0.0。请按 UE4SS 自身说明准备兼容的运行环境。事务局不下载或安装 DLL。若已有其他加载器，不要覆盖文件或混装。版本变更后需重新确认兼容性。
   https://github.com/UE4SS-RE/RE-UE4SS/releases/tag/v4.0.0
2. 在「玩法」页点「安装可选脚本」。事务局检查游戏已关闭、存在 UE4SS.dll、目标文件夹不存在，再把独立脚本放到 SilverPalace\\Binaries\\Win64\\ue4ss\\Mods\\BureauCNCamera。使用 enabled.txt，不改其他模组或 mods.txt。六个开关默认关闭。如果已有同名旧目录，退出游戏后先移到 Mods 目录之外备份。
3. 在「玩法 → 可选国服画面控制」调整探索俯仰和角色不透明。不改变滚轮、水平转角或视野。显示「已请求」代表相机接口已调用。部分版本不返回可释放的俯仰句柄，关闭后需重启游戏才能恢复。「角色不透明」会影响近距离角色和 NPC，包括观察模式。
4. 同一面板可隐藏左下角 UID、延迟及信号图标。请等状态变成「已隐藏」后再核对画面。个人资料等其他界面仍可能显示账号信息。录屏前请自行检查。字幕使用控件缩放，不复刻国际服的底图和布局。发型选项仅针对雾宁默认发型，通过骨骼近似短马尾和去卷发。字幕和发型属于实验性功能，可能随场景或角色模型失效。
5. 无响应时查看 UE4SS.log 中的 BureauCNCamera 和 [CN Camera]，确认脚本已加载。退出游戏后将 BureauCNCamera 移出 Mods 可移除脚本。单独卸载第三方底座请按其说明操作。

## English

Choose the official SilverPalaceLauncherCN\\Launcher.exe and its matching game folder in Settings. Prefer the nested SilverPalaceGames\\Silver Palace when both layouts exist. The CN exploration panel works with Standard Launch. Existing staged mods and their launch options remain available. CN compatibility of the packaged mods is experimental.

Gameplay can download or import the unmodified Gucia Library v1.0.2 Web ZIP linked above. The helper verifies the archive and imports map data and images locally. Alt+M opens the field map. Use the visible surface minimap at 16:9 with the default HUD. Select underground floors manually. Puzzle locations and the 32 published codes are static. The checklist and MCP reflect player checkmarks. The map does not follow moving objects, read quest completion or mark targets inside instances.

Optional scripts require a separate compatible UE4SS installation. Third-party components can affect stability or account access. The Bureau ships no UE4SS binaries. With the game closed, select Install optional scripts in Gameplay. Existing folders are never overwritten. The six options are initially off and appear under Gameplay → Optional CN presentation controls. If a packaged mod provides the same visual effect, use one switch at a time. Move the companion folder out of Mods while the game is closed to uninstall it. Disabling individual settings leaves the loader installed.

Exploration pitch can require a restart to reset. Solid characters includes nearby NPCs. Hide UID & ping covers the bottom HUD only. Confirm the result before recording. Subtitles and the two default Munin hair options use experimental widget scaling and bone visibility. These differ visually from the global client's packaged assets.
