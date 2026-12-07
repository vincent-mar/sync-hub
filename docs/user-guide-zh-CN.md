# Sync Hub 操作手册

[English](user-guide-en.md)

## 体验 M0

1. 用现代浏览器打开 [离线原型](../prototype/preview.html)。在“同步任务”中选择一条示例任务，点击“预览变更”。
2. 查看模拟的新增、更新、删除、冲突和传输量。使用“执行”模拟 Copy，随后打开“运行日志”。在任务运行状态下可用“停止”。
3. 从“详情”查看和复制示例命令、检查模拟连接、复制或编辑任务。新建时可选模板，也可从两个示例目录选择源和目标。
4. 选择 Grok Bot 示例任务预览双向流程。阅读桥接说明，确认已查看计划，再输入界面显示的示例确认码。
5. 使用右上角语言切换，或在“系统设置”选择系统、中文或英文及亮暗外观。目录、远程节点、计划和工作流页面可查看拟议布局。

原型中的运行、连接结果和路径是虚构数据。浏览器不会访问这些路径。请勿执行原型给出的命令。页面刷新后恢复示例任务和日志；浏览器允许时保存语言和外观。

## MVP 操作规划

在运行引擎和基础界面完成后，可登记本机目录、创建仅新增 Copy、查看 Dry Run、执行、停止和查看结果。首次写入前必须预览。Preview 发现同名差异时阻止写入；检查目录映射后可生成新计划。安全限制和更高风险模式见[安全与故障恢复](security-and-recovery.md)。

## M1 隔离体验

原型的“目录管理 → 添加路径”可保存示例地址，任务的源和目标下拉框重复选用。在任务“详情”，把左侧源文件夹拖到右侧目标，预览在短动效后打开。也可点击目标或用键盘选择“预览变更”，模拟运行仍从预览页面执行。

本机引擎可在 Python 3.11+ 和 Rclone 1.76.0 环境使用。以下示例只在独立临时目录产生数据。暂存与目标须位于同一卷，便于安全发布。把预览输出中的 ID 填入最后一条命令。

```bash
trial=$(mktemp -d)
mkdir "$trial/源目录" "$trial/目标目录"
printf 'demo\n' > "$trial/源目录/研究资料.txt"
python3.11 -m synchub --state "$trial/app" --language zh-CN preset-set source "$trial/源目录"
python3.11 -m synchub --state "$trial/app" --language zh-CN preset-set target "$trial/目标目录"
python3.11 -m synchub --state "$trial/app" --language zh-CN preview source target
python3.11 -m synchub --state "$trial/app" --language zh-CN run PLAN_ID
```

使用相同的 `--state` 可运行 `presets`、`check source target`、`runs` 或 `logs ID`。终端运行期间用 Ctrl+C 停止。历史和日志保存在应用状态目录。预览和执行记录中的命令引用当次临时文件，仅用于诊断。原型和 M1 终端引擎分别运行。

## M2 浏览器界面

在项目目录安装 `requirements-web.txt`。以下启动示例限制目录选择器在独立的临时目录内浏览。建议用单独的 Python 虚拟环境安装依赖。

```bash
python3.11 -m pip install -r requirements-web.txt
trial=$(mktemp -d)
mkdir "$trial/源目录" "$trial/目标目录"
printf 'demo\n' > "$trial/源目录/研究资料.txt"
python3.11 -m synchub.web --state "$trial/app" --browse-root "$trial"
```

1. 用启动器打开的本地链接建立会话。在“目录管理”添加两个路径，可浏览选择，也可输入测试目录的绝对路径。每个预设使用稳定 ID，例如 `source` 和 `target`。
2. 在“同步任务”选择这两个预设。任务详情中把源文件夹拖到目标，或点击“预览变更”。结果包含预计新增和同名冲突；有冲突时无法执行。
3. 审阅清单后选择“执行复制”。可从运行界面停止，在“运行日志”查看记录。关闭标签页后可从任务页重新查看本地服务中仍在运行的任务。
4. 在“系统设置”选择语言和主题。重新启动后将恢复已保存的偏好和任务。

在任务**详情**可使用**差异检查**。结果显示仅在一端的文件、内容不同和相同文件，不写入两端，可在运行日志中重新打开。命令行可用 `compare source target`。

新任务默认采用本机、手动、仅新增 Copy。目录预设和本机状态保存在指定的应用数据目录。

## M3 受保护的镜像与恢复

1. 用独立测试目录体验。在任务里选择 **单向镜像**，设置允许删除的最大数量和百分比。默认须同时满足 10 个文件和目标范围内文件的 5%。
2. 拖拽或点击 **预览变更**。查看三种清单与删除限额。源为空、检测到目录风险或超限时，界面阻止执行。
3. 审阅后申请确认码，在五分钟内输入，点击 **执行镜像**。确认码仅适用于当前会话、任务修订与计划。执行前的复查发现变化时，请重新预览。
4. **运行日志 → 从备份恢复**。选择一个预先登记的独立空目录，复查清单后点击 **恢复文件**。镜像源、镜像目标及其父子目录均无效。恢复只新增文件。
5. 在任务详情中选择 **双向初始化预演**，查看两端独有文件和同名冲突。该操作只在隔离副本运行，未启用双向写入。

终端命令为 `sync-preview 源 目标`、`sync-run 计划ID`、`recovery-preview 镜像运行ID 恢复预设` 和 `recover 恢复计划ID`。`bisync-preview 源 目标` 可启动双向初始化预演。运行时使用同一个 `--state`。

## 让 Agent 生成并导入同步任务

把 [AGENTS.md](../profiles/AGENTS.md)、[JSON 示例](../profiles/example.json) 和 [Schema](../profiles/profile.schema.json) 交给 Agent，然后描述要同步的目录和方向。让它保留已有目录及任务的 ID，并把新增任务写进同一份配置。含真实本机路径的配置可存为 `profiles/名称.local.json`，避免纳入版本库。

在桌面端的「配置文件」页选 JSON 或 YAML，查看新增、更新、停用，再应用配置。当前一次只激活一份配置，其中列出的任务由该文件管理。导入另一份配置时，未列出的配置任务会停用，运行历史仍可查。既有手动任务保持独立。可以复制当前 JSON 给 Agent 继续修改。

Agent 可在本机调用桌面应用的可执行文件，预览并应用经你确认的变更。将下列命令中的路径和摘要替换为实际值。

```bash
"/Applications/Sync Hub.app/Contents/MacOS/SyncHub" --profile-preview profile.json
"/Applications/Sync Hub.app/Contents/MacOS/SyncHub" --profile-apply profile.json --confirm REVIEW_DIGEST
```

`--profile-export` 输出当前 JSON，`--profile-schema` 输出机器可读的 Schema。源码版对应 `python3.11 -m synchub profile-preview`、`profile-apply`、`profile-export`、`profile-schema`。导入不会传输文件，首次写入仍从任务中做 Dry Run。

### 多台设备共用一份配置

让 Agent 以版本 2 的 JSON 为模板，为每个逻辑目录填写各台设备的路径，为每条任务填写 `execution_node`。导入时选择本机的设备 ID，核对本机实际路径和任务变化。使用命令行时，预览及应用命令都加上 `--device macbook`，并替换为本机的 ID。导出的 JSON 会保留其他设备的定义，设备选择则保存在本机。 [多设备 JSON 示例](../profiles/example-multidevice.json)
