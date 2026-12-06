# Windows 安装指南 / Windows installation guide

## 简体中文

**当前可体验 M0 原型。** 在现代浏览器打开 [离线原型](../prototype/preview.html)，无需安装 Sync Hub、Python 或 Rclone。

**M5 和 M7 安装流程设计**

1. 选择经过验收的 Windows x64 产物。脚本 `install-windows.ps1` 在普通用户权限下检测本机架构与依赖。缺失依赖需确认后安装；使用 `start-windows.ps1` 启动源码安装版。遵守当前系统与单位执行策略。
2. M7 正式包提供签名 `Setup.exe`。安装向导默认使用系统界面语言，可切换简体中文或英文。安装后从开始菜单运行 `SyncHub.exe`。WebView2 缺失时可按引导安装，或通过系统浏览器启动。
3. 用户可选择让 Windows Task Scheduler 在登录时启动本地服务。应用显示实际调度归属及服务状态。
4. 更新前完成或停止任务并运行签名的新版安装器。新版沿用任务、数据库和运行日志。使用系统应用设置卸载，默认保留应用数据；如需清理，先核对应用显示的数据目录。

Windows 11 x64 为首选验证目标。Windows 10 x64 兼容性按系统版本和安全更新状态单独验证。在 M0 未测试 Windows 包。详见[发布设计](packaging.md)。

## English

**Available in M0.** Open the [offline prototype](../prototype/preview.html) in a modern browser. It requires no Sync Hub, Python, or Rclone installation.

**Proposed M5 and M7 installation**

1. Select a tested Windows x64 build. The M5 `install-windows.ps1` script will detect architecture and dependencies with standard-user permissions. It will ask before installing missing dependencies. Launch a source installation with `start-windows.ps1` under your system and organization's script policy.
2. For M7, use the signed `Setup.exe` release installer. The wizard starts in the system UI language and offers English or simplified Chinese. Open `SyncHub.exe` from Start. If WebView2 is unavailable, follow the runtime installation prompt or start the UI in the system browser.
3. Users can opt into an at-login Task Scheduler trigger for the local service. The application reports its scheduling owner and service status.
4. Finish or stop runs before updating with the newer signed installer. Tasks, the database, and logs stay in the user data folder. Uninstall through Windows app settings. User data is retained by default, with an explicit cleanup option for the application data directory.

Windows 11 x64 is the primary test target. Windows 10 x64 compatibility depends on edition, build, and security servicing. M0 includes no Windows installer testing. See [packaging design](packaging.md).
