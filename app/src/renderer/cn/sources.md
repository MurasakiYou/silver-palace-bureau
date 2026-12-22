# 国服探索助手

本地功能适用于 Silver Palace Bureau 1.4.3 的国服启动器配置。

- 在「玩法」页打开地图。进入游戏后可用 Alt + M 打开或关闭地图，按 Esc 返回。如快捷键已被占用，可用事务局里的按钮。
- 地面定位读取前台游戏左上角的小地图。适用 16:9 默认布局，包括 1920×1080 和 2560×1440。离开游戏前台、识别不可靠、咖啡工坊或希尔伯特旅馆运行时，浮窗会隐藏。定位不会保存截图或上传画面。
- 有明确密码的保险箱才会显示四位数字。谜题点位使用社区地图数据。地下请手动选层。勾选进度独立保存在用户设置目录的 cn-map.json。
- 国服走标准启动。地图不加载游戏模组。客户端内的透明度、镜头角度和实时机关状态仍由游戏处理。

## 资料与项目

本地地图与资料来自 [Gucia Library · 五号 / Hyperlayer v1.0.2](https://github.com/Mercynuonuo/gucia-library-map/releases/tag/v1.0.2)。本地版将点位转为只读表，底图保持原尺寸，将实景参考图缩为预览。地图资料和图片的权利归各自权利人，本地使用，不随代码发布。

小地图定位参考 [SilverMapTools](https://github.com/SonSp/Silvermaptools) 的区域范围与分级匹配思路。本地使用单独编写的 OpenCV 定位、罗盘方向估计和浮窗。离线定位复核采用 [ok-spa](https://github.com/yiboTvT/ok-spa/tree/HEAD/tests/images) 的公开画面，校验样本不随工具安装。

