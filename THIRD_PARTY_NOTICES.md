# 第三方开源致谢与许可声明（Third-Party Notices）

本项目在设计与实现过程中派生并参考自以下开源项目与资源，特此致谢：

## 1. astrbot_plugin_elves_world
- **原作者**：DITF16
- **项目地址**：https://github.com/DITF16/astrbot_plugin_elves_world
- **许可证**：GNU Affero General Public License v3.0 (AGPL-3.0)
- **使用说明**：本项目保留并演进了其精灵养成、回合制战斗、迷雾地图探索与默认图鉴/技能/区域/首领/物品设定，并在此基础上移除了独立 FastAPI Web 服务与聊天管理员指令，重构为全「精灵」前缀独立指令、修复多项核心逻辑缺陷，并全新实现了与 AstrBot v4.30 原生风格一致的内嵌 WebUI 管理面板。本项目继续沿用 **AGPL-3.0** 协议开源。

## 2. AstrBot 插件内嵌面板与同系列插件规范
- **参考**：AstrBot v4.30 插件内嵌视图（`views/` + `AstrBotPluginView` bridge + `context.register_web_api`）与作者维护的 `astrbot_plugin_fishing`、`astrbot_plugin_cultivation` 面板样式和指令前缀规范。

## 3. 内置字体资源
- `assets/fonts/NotoSansSC-Regular.ttf`（Google Noto Sans SC，SIL OFL 1.1）与 `assets/fonts/seguiemj.ttf`，沿用自上游项目用于跨平台一致的探索地图图片渲染。
- `assets/fonts/DouyinSansBold.otf`（抖音美好体，SIL OFL 1.1），用于渲染 `精灵帮助` 指令帮助图片。
