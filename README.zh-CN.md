# Sync Hub

本地优先的 Rclone 文件传输管理器。在指定执行设备上管理经选定的 OneDrive、Syncthing 文件夹和获准的 SFTP 工作区。

[English](README.md)

## macOS 桌面预览包

DMG 与 ZIP 内置 Python 和 Rclone，启动后在原生窗口显示界面。[安装说明与 GitHub 构建下载](docs/install-macos.md)

## 用配置文件管理任务

在「配置文件」页上传 JSON 或 YAML。预览会列出新增、更新和停用项。应用后，导入定义以 JSON 保存；每次执行仍需单独预览。Agent 可按 [AGENTS.md](profiles/AGENTS.md)、[JSON 示例](profiles/example.json) 和 [Schema](profiles/profile.schema.json) 生成及校验配置。

同一份配置可以按设备填写目录路径，并用 `execution_node` 指定每条任务的执行设备。导入时选择本机，预览会列出本机实际路径和分配给其他设备的任务。 [多设备示例](profiles/example-multidevice.json)

## M3 受保护的本机镜像

本机 Sync 任务可预览新增、覆盖和删除。审核删除数量和比例后，通过五分钟有效的一次性确认码执行。受影响版本经验证后保留，可恢复到独立空目录。体验见 [M3 镜像与恢复](docs/user-guide-zh-CN.md#m3-受保护的镜像与恢复)。Bisync 当前提供基于隔离副本的初始化预演。

## M2 本地界面

从项目根目录运行 `python3.11 -m pip install -r requirements-web.txt` 安装依赖，再运行 `python3.11 -m synchub.web`。隔离体验步骤见 [M2 浏览器界面](docs/user-guide-zh-CN.md#m2-浏览器界面)。界面使用经过认证的环回会话，任务、预设路径、语言及外观保存在本机 SQLite。

## M1 本机引擎

Python 3.11+ 引擎支持保存和复用本机路径、检查端点、预览及执行仅新增 Copy、查看日志。本机使用 macOS ARM64 和 Rclone 1.76.0 验收。操作见 [M1 隔离体验](docs/user-guide-zh-CN.md#m1-隔离体验)。

## M0 原型

用现代浏览器打开 [prototype/preview.html](prototype/preview.html)。八个页面均采用虚构数据，可试用任务编辑、预览和确认、模拟执行和日志、中英文和亮暗主题。修改示例任务或运行模拟会保留到本次页面会话结束。浏览器允许本地存储时，保存语言和主题。

原型没有连接 Rclone。路径和引擎输出均是示例，请勿用示例指令处理真实目录。编辑原型源码后运行 `python3 prototype/build-preview.py` 更新离线原型。

## M0 交付

| 内容 | 文件 |
| --- | --- |
| 需求和 MVP 范围 | [产品需求](docs/PRD.md) |
| 选型、架构和双语 | [架构设计](docs/architecture.md) |
| 数据模型和任务结构 | [数据库设计](docs/database.md) |
| 安全和恢复 | [安全设计](docs/security-and-recovery.md) |
| macOS 与 Windows 安装和发布 | [打包设计](docs/packaging.md) · [macOS 指南](docs/install-macos.md) · [Windows 指南](docs/install-windows.md) |
| 阶段交付与验证 | [实施及验收](docs/implementation-plan.md) · [进度报告](docs/progress-report.md) |
| 操作说明 | [中文操作手册](docs/user-guide-zh-CN.md) · [English user guide](docs/user-guide-en.md) |
| 变更记录 | [CHANGELOG](CHANGELOG.md) |

M0 建议使用本地环回 FastAPI 服务、原生 JavaScript、SQLite 和 Rclone CLI。MVP 提议支持本机目录的手动、仅新增 Copy。M2 已按该方案接入本机执行引擎。原生平台支持以安装验收为准。
