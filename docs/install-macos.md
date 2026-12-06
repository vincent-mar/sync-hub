# macOS 安装指南 / macOS installation guide

## 简体中文

**当前可体验 M0 原型。** 用现代浏览器直接打开 [离线原型](../prototype/preview.html)，无需安装 Sync Hub、Python 或 Rclone。需要验证或重新生成原型时，使用本机 Python 运行 `python3 prototype/build-preview.py`。

**M5 和 M7 安装流程设计**

1. 选择对应 Apple Silicon（ARM64）或 Intel（x86_64）的版本。M5 提供 `install-macos.sh` 检测架构与依赖，所缺依赖由用户确认安装。用 `start-macos.sh` 启动源码安装版。
2. 正式 M7 版本打开对应架构的已签名、公证 DMG。将 `Sync Hub.app` 拖到用户可写的 Applications 目录，再从 Finder 启动。正式包计划自带 Python 与 Rclone。
3. 首启按系统语言，可在设置中切换中英文。后台运行是单独的用户登录选项，界面展示启用状态。
4. 更新前完成或停止任务。替换应用后，保留任务、数据库和运行日志。卸载先关闭后台选项，再移除 App。默认保留用户数据，可从应用显示的实际路径单独清理应用数据。

目标平台须通过实际安装测试后列入支持矩阵。当前 M0 仅对本机环境和浏览器原型做验证，原生包未构建。详见[发布设计](packaging.md)。

## English

**Available in M0.** Open the [offline prototype](../prototype/preview.html) in a modern browser. It requires no Sync Hub, Python, or Rclone installation. To rebuild the standalone HTML from its sources, use `python3 prototype/build-preview.py`.

**Proposed M5 and M7 installation**

1. Select the Apple Silicon (ARM64) or Intel (x86_64) build. The M5 `install-macos.sh` script will detect architecture and dependencies, then ask before installing missing dependencies. Run the source installation with `start-macos.sh`.
2. For M7, open the signed, notarized DMG for your architecture, drag `Sync Hub.app` to a writable Applications directory, and open it in Finder. Release builds are planned to bundle Python and Rclone.
3. The app defaults to the system UI language. Switch between English and simplified Chinese in Settings. The at-login background mode is optional and has its own status in the app.
4. Finish or stop runs before updating. Replace the application to update while preserving tasks, the database, and logs. To uninstall, turn off login startup and remove the app. User data is retained by default and can be explicitly removed from the path shown in Settings.

Platform support depends on installation tests. M0 covers environment and browser prototype checks. See [packaging design](packaging.md).
