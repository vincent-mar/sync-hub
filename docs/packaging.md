# 安装与发布设计 / Packaging and release design

M0 设计方案。M5 交付脚本和桌面包，M7 签名、验收并正式发布。

## 构建与发布方式

| 目标 | M5 产物和测试 | M7 发布及系统集成 |
| --- | --- | --- |
| macOS ARM64 | 原生 arm64 runner 与实机验证；PyInstaller onedir `Sync Hub.app`；`install-macos.sh`、`start-macos.sh` | 独立 arm64 DMG，Developer ID 签名和公证，验证 stapling 与干净机器 Gatekeeper；用户登录后后台用 LaunchAgent |
| macOS x86_64 | 原生 Intel 构建或具等效可溯源构建能力的 runner，Intel 实机验收；独立 x86_64 APP 与同一脚本 | 独立 x86_64 DMG，签名、公证和实机验证；若后续考虑 universal2，需全部 native wheels 和 Rclone 切片均通过 |
| Windows 11 x64 | Windows x64 原生 runner；PyInstaller onedir 含 `SyncHub.exe`，作为无需独立 Python 的应用入口；`install-windows.ps1`、`start-windows.ps1` | Authenticode 签名 `Setup.exe`，建议 Inno Setup，普通用户向导和卸载条目；Task Scheduler 使用已登录用户账户 |
| Windows 10 x64 | 候选兼容目标。优先验证符合单位安全政策且仍处于有效安全更新条件的环境 | 记录 edition、build 与更新状态。符合安全政策且实测通过后列入支持矩阵 |
| Windows ARM64 / Linux | Windows ARM64 与 Linux 桌面不在首发矩阵。Linux SFTP 仅作端点 | 独立评估和验收 |

PyInstaller 的发布产物随平台构建。onedir 便于处理依赖、运用签名工具和验证每个文件，Windows 的 EXE 依赖同包文件布局。macOS 与 Windows 用户级签名和公证凭证是正式发布前置。Windows WebView2 缺失时提供经用户授权的官方运行时安装引导，亦可回退系统浏览器。桌面壳实测若未达到稳定性和维护门槛，继续提供相同核心的系统浏览器启动方案，并在 M5 重新确认壳选型。Windows 10 常规 22H2 服务已结束，兼容报告必须标明具体版本和支持条件。

[PyInstaller](https://pyinstaller.org/en/stable/operating-mode.html) · [Apple 公证](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution) · [WebView2 分发](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution) · [Inno Setup 语言检测](https://jrsoftware.org/inno-setup/documentation/topic_setup_languagedetectionmethod.htm) · [Windows 生命周期](https://learn.microsoft.com/windows/release-health/supported-versions-windows-client)

## 源码安装、一键启动与依赖

- 脚本读取平台及原生架构。Mac 在翻译环境用 OS 硬件检测辨别 ARM64 与 x86_64，Windows 识别原生系统架构和当前进程架构。安装检测 Python、Rclone 与按需 WebView2。缺失时给出中英文提示和可信安装入口；脚本有显式选项并经同意后安装依赖。默认用普通用户权限，用户可选择应用目录。
- 源码安装把 Python 环境和依赖锁定在应用专属目录。正常启动自动定位运行环境，不要求配置全局 PATH。正式产物封装 Python，内置逐架构、版本固定且校验来源的 Rclone 与许可证；系统 Rclone 可由用户明确选择并验证兼容，应用记录实际二进制与版本。应用包与运行数据使用不同根。
- 已有 Rclone 配置由用户显式选择，应用自身不创建或覆盖其文件。默认本地任务用应用自有空配置文件与受控工作环境。远端运行器通过经授权的隔离副本或显式受控配置槽位处理需要刷新凭证的后端，生产文件权限为用户私有，凭证和重载行为预先说明。Rclone 版本检测无需列出用户远端。
- macOS 数据路径使用系统解析的 Application Support 目录；Windows 使用 LocalAppData Known Folder。应用使用 OS API 获得路径，可在设置中看见。更新安装仅替换程序。检测到数据目录或安装目录位于登记的同步根内时给出诊断。
- 安装器首次按 OS UI 语言优先序使用中文或英文，允许覆盖选择；错误、权限、升级、缺失依赖、卸载和清理说明由资源管理。正式 Windows 安装器带中英文向导。macOS DMG 附双语安装说明，应用首启提示和脚本双语，Finder 与 Gatekeeper 的系统对话框由系统供给。

## 更新、回滚与卸载

发布清单提供按 OS、CPU、版本和构建定义的文件名、SHA-256、签名身份及变更。默认由用户触发更新，优先使用本地签名安装包。自动化更新延期到基于明确签名信任模型的后续决策。更新前须等待运行结束或经选择停止，停用调度认领，备份 DB 与所需状态，再在独立路径安装签名版本。版本及数据库迁移验证成功后恢复已选调度策略。失败时使用旧程序和匹配的 DB 快照回滚，保留运行日志和恢复材料；回滚期间保持计划禁用。保留任务、设置、日志和应用自管远端状态。

卸载先停止应用管理的后台注册和进程，再删除应用文件及快捷方式。默认保留用户数据。显式清理须展示实际路径、确认用户意图、检查标记与边界，并只移除 Sync Hub 所属应用数据；外部同步目录、用户 Rclone 配置及用户独立备份由用户自行管理。macOS 登录项和 Windows Task Scheduler 项按用户可撤销，由同一运行器管理。办公室按企业 IT 批准方式部署，任何受限依赖使用已批准来源。

[Apple Service Management](https://developer.apple.com/documentation/servicemanagement/) · [Windows Task Scheduler](https://learn.microsoft.com/windows/win32/taskschd/task-scheduler-start-page)

## 0.3.0 桌面预览实装

提前交付 macOS 预览。构建使用系统 Clang 和 WKWebView 启动器，封装可重定位 Python 3.11、资源和已固定版本的 Rclone。这样桌面预览不依赖额外的 Python GUI 封装库，保留同一套本地环回服务。构建脚本在实际架构上检测每个原生二进制，最低系统要求取这些依赖的最大值。运行时配置和日志与程序包分开。

构建入口为 `packaging/macos/build.py`。构建机需要对应架构的可重定位 Python 3.11、Clang 和授权分发的 Rclone。默认将构建物放在 `dist`，包括 App、DMG、ZIP 和 SHA-256。GitHub 工作流按架构下载并核验 Rclone，生成并测试两个 macOS 架构的预览包，然后上传 Actions Artifacts。发布时可从已经通过构建验收的产物中选出对应安装包，签名、公证后附加到 GitHub Release。

[Apple 分发签名与磁盘镜像](https://developer.apple.com/documentation/xcode/packaging-mac-software-for-distribution) · [GitHub Actions Artifacts](https://docs.github.com/en/actions/tutorials/store-and-share-data) · [GitHub Releases](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases)
