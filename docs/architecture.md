# Architecture and technology proposal / 架构与技术选型

## 1. M0 推荐决议

建议以 **Python 3.11+、FastAPI + Uvicorn 单进程、原生 HTML/CSS/JavaScript、SQLite、Rclone CLI** 做 M1–M2。锁定实际构建版本前，M1 先验证 Python、Rclone 与 SQLite 的版本矩阵。开发中以系统浏览器作为前端。M5 优先验证 pywebview 薄封装、PyInstaller onedir；桌面壳为独立适配层，浏览器入口保留。是否引入 Vue、Rust 或 Qt 由实测需求重新决策。

| 方案 | 安装体积与空闲资源预期 | 维护成本 | 跨平台风险 |
| --- | --- | --- | --- |
| FastAPI + 原生 Web，浏览器启动 | 发布包需 Python 和 Rclone，浏览器复用系统安装；后台进程与浏览器内存均需统计 | 最低，同一套前端、Python 逻辑和 API | 浏览器目录选择和后台体验需适配，支持版本需测 |
| 上述方案 + pywebview | 增加平台桥接，复用 WKWebView / WebView2。缺少 WebView2 时运行时体积单列 | 较低，可复用 HTTP UI 和浏览器回退 | Windows 的 WebView2、.NET/Python 桥接和 macOS PyObjC wheel 均需三架构验证 |
| Tauri + Web UI | 纯 Rust 后端有机会减小基座；保留 Python sidecar 时仍带解释器，系统 WebView 成本仍在 | 中高，新增 Rust、前后端权限桥接和两套构建发布 | 需 Xcode 或 MSVC 构建工具及系统 WebView；更换后端将扩大 M1 |
| PySide6 + Qt Widgets | 打包 Qt 库和平台插件，厂商运行时与内存需实测 | 中等，原生文件选择和控件一致，但与 Web 原型分别维护，需审核 Qt 许可与分发 | Qt 模块、Python wheels、签名及最低目标版本逐架构验证 |

体积与资源为相对预估。M5 记录每个平台压缩产物、已安装大小、额外依赖空间、冷启动时间以及空闲应用进程树 RSS，分列浏览器模式与桌面壳。实测前暂以每个架构核心压缩产物 100 MiB、空闲 250 MiB（应用和专用 WebView 进程，不计已运行的外部浏览器）、已安装依赖下冷启动 5 秒作为评审参考。测量用三次冷启动中位数，报告设备、OS、进程范围与失标原因。

[FastAPI 部署](https://fastapi.tiangolo.com/deployment/manually/) · [pywebview 依赖](https://pywebview.flowrl.com/guide/installation.html) · [Tauri 构建环境](https://tauri.app/start/prerequisites/) · [Qt for Python 打包](https://doc.qt.io/qtforpython-6/deployment/deployment-pyside6-deploy.html)

## 2. 组件及边界

```mermaid
flowchart LR
  UI["Browser / desktop shell"] --> API["Loopback API + event stream"]
  API --> Task["Task Manager"]
  API --> Dir["Directory Registry"]
  API --> Remote["Remote Manager"]
  API --> Locale["Localization Manager"]
  Scheduler --> Workflow["Workflow Manager"]
  Workflow --> Task
  Task --> Guard["Safety Guard / plan & locks"]
  Dir --> Guard
  Remote --> Guard
  Guard --> Builder["Command Builder"]
  Guard --> Engine["Execution Engine"]
  Builder --> Engine
  Engine --> Rclone["Rclone CLI"]
  Engine --> Logs["Log Manager"]
  Logs --> API
  Task --> DB["Local SQLite"]
  Guard --> DB
  Logs --> DB
  Config["Configuration Manager"] --> DB
```

- **Directory Registry / Remote Manager** 解析逻辑根、相对路径、执行节点、卷身份及远端能力。端点经类型化接口输出。只接受经过许可的已配置远端别名。连接检查在工作队列中执行，有超时和取消。SQLite 存引用，授权文件或系统密钥库保管凭证。
- **Task Manager** 校验定义、版本和启动前置条件。**Safety Guard** 生成、复验并绑定计划，计算风险，持有路径级读写锁。**Command Builder** 从已验证模型生成命令、Rclone 版本/能力门槛和自有过滤文件。应用内部只传参数数组。可复制的命令由 POSIX 或 PowerShell 引用器从同一数组生成，显示和复制前验证无凭证。
- **Execution Engine** 拥有唯一进程管理权。MVP 全局串行，API 和未来 Scheduler 均提交同一路径；M3 才允许互不重叠的运行并发。使用 `subprocess` 参数数组及 `shell=False`，显式受信任二进制、受控环境和工作目录。拒绝可注入配置、重写端点、绕过过滤、改变删除或认证方式的参数。Windows 按路径类型校验驱动器语法，通过实际子进程验证 Unicode。取消优先发送适用平台的温和停止信号，超时后终止受控进程树并标记部分变更风险，不能重用未知进程身份。
- **Log Manager** 同时读 stdout/stderr，限制内存、行长和持久化容量，先脱敏，再持久化，以序号回放。Rclone 原始文本保持原语言，可解析的统计另外映射。未知值为 `null`，终态有 `exit_code` 或明确的启动错误。
- **Scheduler / Workflow Manager** 指定运行者，采用持久化触发键、唯一认领和顺序依赖。系统后台与 UI 连接同一个守护进程。**Configuration Manager** 负责迁移、备份、导入导出与版本兼容。**Localization Manager** 保管语言目录和偏好。
- 测试通过注入文件系统、时钟、执行器和远端探测适配器隔离副作用。集成测试使用唯一临时目录、自带空 Rclone 配置，SFTP/Syncthing 使用隔离测试实例或协议响应夹具。

## 3. 执行、API 与进度

解析任务 → 检查能力、路径和过滤 → 用 Dry Run 与端点检查生成计划 → 按风险确认 → 获取执行锁 → 在锁内复查 → 执行获准的计划 → 写入日志和结果 → 释放锁。低风险也需要首次人工 Dry Run 和当前计划。详细安全规则见[安全与恢复](security-and-recovery.md)。

M1 使用 SQLite 保存具名本地路径预设、计划与运行索引。Rclone 对校验过的文件清单在独立工作区执行 Dry Run 和暂存 Copy；校验暂存文件与目标计划后，逐个利用同卷硬链接原子发布。目标已有同名路径时系统调用失败。日志保留实际子进程命令，绑定当次隔离工作区。M2 在此基础上接入 Web 界面。

接口前缀 `/api/v1`。读资源包括 `GET /tasks`、`/directories`、`/runs/{id}` 及 `/bootstrap`。写接口包括 `POST /tasks`、`POST /tasks/{id}/connection-checks`、`POST /tasks/{id}/previews`、`POST /tasks/{id}/runs` 与 `POST /runs/{id}/stop`。修改定义需要版本前置条件，执行请求具备幂等键，并返回运行或预览 ID。事件流 `GET /runs/{id}/events` 使用已认证同源 SSE，可从 `Last-Event-ID` 回放。断线先重连，历史超过保留范围时通过快照恢复。进度由可证实的 Rclone JSON 日志或统计解析，合同测试涵盖实际支持的版本。错误结构为稳定 `code`、`params` 和可选 `diagnostic_id`。

服务固定监听 `127.0.0.1`，使用随机端口。启动器创建一次性随机引导票据，经 URL fragment 交给同源页面并立即清理，再用严格 Host 和 Origin 校验创建内存会话。状态变更要求同源、会话和 CSRF 令牌。HTTP 回环 cookie 使用 HttpOnly 和 SameSite=Strict，cookie 名含实例标识；每次 API 请求还须精确匹配回环 Host/端口，敏感响应禁缓存。SSE 同源 Cookie 认证，端口和 Origin 边界同样受校验。保持禁用 CORS，资源本地打包、严格 CSP、禁外部导航及 iframe，日志及文件名用纯文本渲染。此模型防网页误调用、跨站及 DNS rebinding；同一 OS 账户下的恶意进程不在此边界。业务服务密钥不得出现在启动日志。

## 4. 国际化

首启读取 OS 的 UI 语言优先序。macOS 使用首选语言顺序，Windows 使用用户首选 UI 语言列表。按 BCP 47 规范化后匹配 `zh-Hans`、`zh-CN`、`zh-SG` 到 `zh-CN`，`en-*` 到 `en`，未知列表回退 English。偏好 `language = system | en | zh-CN` 由 SQLite 保存，解析时保留可扩展的语言注册清单。浏览器原型用 `navigator.languages` 模拟该策略。切换即时重绘当前视图，保留表单内容、选择、活动日志和运行。

`locales/en.json`、`locales/zh-CN.json` 使用同键资源，支持带命名参数的格式化函数和浏览器 `Intl` 日期、数字、复数。主题和无障碍标签、空态、后端错误、风险提示及模板名称同样通过键传递。用户文本、路径、Rclone 命令及诊断原文保持原样，脱敏片段用稳定占位符。日志用稳定代码存储和按当前语言渲染。安装脚本使用独立双语清单，原生安装程序通过平台资源机制载入同一术语。CI 校验键、占位符、资源非空值、可见文案和两个语言的关键路径；新增语言只注册并提供资源。保存和展示 Unicode 原文，端点身份使用平台规则处理大小写、卷身份和规范化；避免以改写 Unicode 形式的路径去访问文件系统。

## M2 实装记录

本地界面使用单进程 FastAPI/Uvicorn，原生 JS 与离线原型共用主题、语言资源和文件夹拖拽组件。SQLite 保管任务、预设、计划、运行和偏好。M2 的事件传输采用带序号的增量查询，浏览器重连时可重新打开活动任务；SSE 仍可随后在该契约上提供。真实运行从任务的当前预览启动，编辑时作废先前计划。

## M3 本机变更保护

本机 Sync 的 Dry Run 核对来自 Rclone，暂存传输也由 Rclone 完成。Safety Guard 在独立的本机工作区计算计划并持有执行锁，Execution Engine 将已经核验的变更逐个发布。这样可以限制目标端暴露于明确批准的有限路径。备份保存在受保护的同卷应用目录。

确认码摘要绑定内存会话、任务修订及预览摘要，使用单调时钟五分钟有效，五次输入失败作废。计划提交后在 SQLite 一次消费。重启后不能复用旧码。恢复作为独立、仅新增的计划保存，二次写入只能进入已登记的空恢复目录。
