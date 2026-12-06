# M0 阶段报告

日期：2026-12-07。阶段：M0 方案与原型。M1 等待用户确认。

## 交付内容

- 产品需求覆盖五种设备角色、两类同步区域、八个界面、五款任务模板，以及 MVP 和长程范围。
- 推荐技术栈、桌面封装比较、环回服务、执行与调度架构、SQLite 数据字典和任务定义示例。
- 双语资源机制、安装包与升级回滚设计、安全防护和恢复、M0 至 M7 可测验收。
- 八页离线 GUI 原型、中英文 README、操作指南和安装说明。原型采用虚构数据，不读取同步区。

## 环境与验证结果

| 项目 | 结果 |
| --- | --- |
| 本机平台 | macOS 26.2（25C56），Darwin ARM64 |
| 发现的工具 | Git 2.50.1，系统 Python 3.9.6，另有 Python 3.11.15，Node 22.23.2，npm 10.9.8，Rclone 1.76.0 ARM64 |
| 依赖检查方式 | 系统和版本查询。Rclone 只读取版本信息 |
| 浏览器交互 | Chrome 158.0.8127.108 从磁盘加载原型；八页导航、中英文、亮暗主题、创建 Unicode 任务、Copy 预览与完成日志、Bisync 确认流程和停止均已观察通过 |
| 问题修复 | 原型表单的隐藏字段遮蔽表单标识，导致提交刷新页面。修正后复测任务保存和确认码提交 |
| 资源及构建 | 中英各 153 个键及参数一致，JavaScript 语法、离线 HTML 重建及内嵌资源一致性通过 |
| 数据库样例 | 使用 Python SQLite 3.53.1 内存库验证 DDL、关联、默认 Copy、Unicode、去重和限制约束。任务 JSON 样例可解析 |
| 交付方式 | 当前工作区的 .git 创建被沙箱拒绝。使用隔离的临时 Git 工作树创建本地提交，提供可克隆 Git bundle，并按用户指定地址推送 main |
| 未测平台 | Intel Mac、Windows 10 x64、Windows 11 x64 的原生安装均未验证。本机 ARM64 也未测试任何原生安装包 |

复验原型可直接打开 `prototype/preview.html`。用 `python3 prototype/build-preview.py` 重建离线原型，用 `node --check prototype/app.js` 检查 JavaScript 语法。数据库示例可复制至 SQLite 内存数据库重复执行。M0 没有修改真实 OneDrive、Syncthing、Rclone 或远端配置，也没有运行文件传输。

## 待确认与开发入口

1. 确认 Python/FastAPI、原生 JavaScript、SQLite 和 Rclone 的组合，以及 M5 优先试验 pywebview/PyInstaller 的打包方向。
2. 确认 M1–M2 仅新增、手动、本机目录 Copy 的 MVP 边界。
3. 确认 Windows 10 以安全更新状态和实测通过作为支持条件。Mac Intel、Windows x64 和各签名测试机在 M5 落实。
4. 确认后，M1 首先用临时目录验证 Rclone 运行和日志契约，继续实现安全路径解析、预览、仅新增 Copy、受控取消和日志脱敏。
