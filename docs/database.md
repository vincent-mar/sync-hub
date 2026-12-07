# 数据库与任务配置

## 1. 存储原则

每个设备独立使用本地 SQLite。SQLite 保存任务定义、节点与映射、执行摘要、授权摘要、工作流和调度事实。详细日志、预览清单、应用临时物和 Bisync 历史分目录保存，SQLite 仅持有相对文件标识、摘要及范围。使用参数化 SQL、外键、短写事务、busy timeout 和可用且已验证的 WAL。数据库目录必须在本地卷并位于同步根之外。统一 UTC 毫秒时间戳、本地化显示，调度单独保存 IANA 时区。ID 采用 UUID 字符串，任务和映射使用单调递增的修订号。

[SQLite WAL 约束](https://www.sqlite.org/wal.html)

0.3.2 的配置导入将完整定义写入 `profiles/{sha256}.json`。`active_profile` 记录 JSON 摘要及本机所选设备，`profile_directories` 与 `profile_tasks` 将稳定配置键映射到本机预设和任务 ID。应用配置在同一 SQLite 事务内更新活动版本和本机定义，并撤销受影响任务的旧预览。其他设备的定义保存在导出的 JSON 中。本机选择、凭证和运行历史独立存储。

## 2. 数据字典

| 表 | 核心字段与约束 | 阶段 |
| --- | --- | --- |
| `schema_migrations` | 版本、应用时间、迁移摘要；版本主键 | M1 |
| `app_settings` | 键、类型化 JSON、更新时间；语言和主题用稳定枚举 | M2 |
| `nodes` | ID、名称、平台、架构、角色、能力策略版本、本机标记。每个数据库恰有一个本机节点，其他只作登记 | M2 |
| `remotes` | ID、节点、别名、后端类型、命名空间身份、外部配置槽位、授权范围、状态。与节点及别名唯一对应，私钥与凭证存于系统密钥库或现有配置 | M3/M6 |
| `directories` | ID、逻辑名称、唯一稳定 slug、用途、敏感数据策略、归档标记 | M2 |
| `directory_mappings` | 目录 ID、节点 ID、修订、端点类型、本地绝对路径或远端引用与相对根、卷或后端身份、探测结果；同一目录和节点最多一个生效映射 | M2，远端自 M3 |
| `tasks` | ID、当前修订、名称、描述、分组、两端目录和相对路径、模式、方向、执行节点、策略 JSON、归档时间；保存时校验组合，Copy 为默认 | M2 |
| `task_revisions` | 主键为任务 ID 与修订。不可变的可执行定义快照、创建时间、配置格式版本 | M2 |
| `plans` | 预览 ID、任务和修订、节点、执行意图、规范摘要、版本、生成时间、有效状态、风险摘要、清单文件及证据完整度 | M1 本地计划，M2 持久化 |
| `approvals` | ID、计划 ID、绑定摘要、会话引用、签发与过期、已用时间和尝试次数；重启时作废未使用授权 | M3 |
| `runs` | ID、预览/任务修订引用、触发器、执行意图、节点、时间、运行状态、受控进程身份、脱敏命令、Rclone 版本、退出码、结果代码、日志相对标识及最后事件序号 | M1 文件摘要，M2 SQLite |
| `run_leases` | 运行 ID、端点身份、路径前缀、读写模式、领取时间；领取前同一写事务检查重叠 | M3 |
| `bisync_state` | 任务 ID、唯一执行节点、端点指纹、状态目录、历史摘要、最后正常运行、状态健康；每个任务一套生效状态 | M3 |
| `workflows` / `workflow_steps` | 工作流修订、任务／位置、失败策略；步骤位置按工作流修订唯一 | M4 |
| `workflow_runs` / `workflow_step_runs` | 触发快照、状态、步骤位置、任务运行引用；每次流程的每步只认领一次 | M4 |
| `schedules` / `schedule_firings` | 目标类型与 ID、执行节点、规则、时区、调度所有者、开关、下一次时间；触发记录带唯一 `occurrence_key` 和认领状态 | M4 |

索引覆盖任务节点与活动状态、计划任务与修订、运行任务与开始时间、锁命名空间、待处理调度和触发键。任务删除采用归档，保留已引用的不可变修订、结果和日志。最近执行来自 `runs`，下次执行来自生效调度，导出任务时均剔除。停止运行保留历史；过期清理只影响 Sync Hub 隔离的日志和清单，运行中或诊断保留的项不清理。

## 3. 关键关系与约束草案

以下 SQL 是 M2 规划示例，可在内存 SQLite 加载，用于验证关系、外键和默认模式。其余字段及 M3–M4 扩展见数据字典，生产迁移由对应阶段交付。

```sql
PRAGMA foreign_keys = ON;

CREATE TABLE nodes (
  id TEXT PRIMARY KEY NOT NULL,
  name TEXT NOT NULL,
  is_local INTEGER NOT NULL CHECK (is_local IN (0, 1))
);
CREATE UNIQUE INDEX one_local_node ON nodes(is_local) WHERE is_local = 1;

CREATE TABLE directories (
  id TEXT PRIMARY KEY NOT NULL,
  slug TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL
);
CREATE TABLE directory_mappings (
  directory_id TEXT NOT NULL REFERENCES directories(id),
  node_id TEXT NOT NULL REFERENCES nodes(id),
  rev INTEGER NOT NULL CHECK (rev >= 1),
  absolute_path TEXT NOT NULL,
  volume_identity TEXT,
  PRIMARY KEY (directory_id, node_id)
);
CREATE TABLE tasks (
  id TEXT PRIMARY KEY NOT NULL,
  active_rev INTEGER NOT NULL CHECK (active_rev >= 1),
  archived_at_ms INTEGER,
  FOREIGN KEY (id, active_rev)
    REFERENCES task_revisions(task_id, rev) DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE task_revisions (
  task_id TEXT NOT NULL REFERENCES tasks(id),
  rev INTEGER NOT NULL CHECK (rev >= 1),
  node_id TEXT NOT NULL REFERENCES nodes(id),
  source_id TEXT NOT NULL REFERENCES directories(id),
  target_id TEXT NOT NULL REFERENCES directories(id),
  name TEXT NOT NULL,
  mode TEXT NOT NULL DEFAULT 'copy' CHECK (mode IN ('copy','sync','bisync','check')),
  definition_json TEXT NOT NULL CHECK (json_valid(definition_json)),
  PRIMARY KEY (task_id, rev)
);
CREATE TABLE plans (
  id TEXT PRIMARY KEY NOT NULL,
  task_id TEXT NOT NULL,
  task_rev INTEGER NOT NULL,
  plan_digest TEXT NOT NULL,
  generated_at_ms INTEGER NOT NULL,
  UNIQUE (id, task_id, task_rev),
  FOREIGN KEY (task_id, task_rev) REFERENCES task_revisions(task_id, rev)
);
CREATE TABLE runs (
  id TEXT PRIMARY KEY NOT NULL,
  plan_id TEXT,
  task_id TEXT NOT NULL,
  task_rev INTEGER NOT NULL,
  request_id TEXT NOT NULL UNIQUE,
  started_at_ms INTEGER,
  finished_at_ms INTEGER,
  state TEXT NOT NULL CHECK (state IN
    ('queued','running','stopping','succeeded','failed','cancelled','interrupted','blocked')),
  exit_code INTEGER,
  FOREIGN KEY (task_id, task_rev) REFERENCES task_revisions(task_id, rev),
  FOREIGN KEY (plan_id, task_id, task_rev) REFERENCES plans(id, task_id, task_rev)
);
CREATE INDEX runs_task_time ON runs(task_id, started_at_ms DESC);
```

单事务创建任务和修订；编辑以预期修订更新，过时编辑返回冲突。保存应用和外部计划文件时先落盘临时文件，再原子移动，DB 提交后公开引用，启动时回收已核验的孤立临时文件。启动认领、确认消费和锁领取同事务，外部进程启动后持久记录可验证身份。从异常重启恢复时，未知运行结果一律标记中断并隔离到进程状态得到确认。DB 迁移前使用 SQLite 备份 API 保存一致快照，检查恢复兼容性，未知高版本打开为不可写。映射、过滤或策略更改会作废旧预览与授权。

## 4. 版本化任务定义示例

refs 使用 UUID 或通过导入映射得到的稳定 slug。以下演示本地、停用调度的 Copy 定义。运行时间、状态、绝对路径和平台调度句柄来自本机数据。

```json
{
  "schema_version": 1,
  "id": "d8470a95-d7e4-4df3-b190-5691116c6ab8",
  "revision": 1,
  "name": "Public assets",
  "description": "",
  "group": "resources",
  "source": {"directory_ref": "onedrive", "relative_path": "Templates"},
  "target": {"directory_ref": "syncthing", "relative_path": "Templates"},
  "mode": "copy",
  "direction": "source_to_target",
  "executor_ref": "personal-gateway",
  "filters": {"preset": "safe-v1", "exclude_patterns": ["**/*.tmp"]},
  "options": {"transfers": 2},
  "backup": {"strategy": "none"},
  "conflicts": {"policy": "block_overwrite"},
  "deletion": {"max_count": 0, "max_ratio": 0},
  "schedule": {"enabled": false, "kind": "manual"}
}
```

相对路径以 `/` 分段，保存 Unicode，拒绝 `..`、绝对路径、NUL 和导致语义不明确的分隔符。反向单向任务交换端点后持久化，避免存在两种互相矛盾的源定义；Bisync 为 `bidirectional`，Check 默认为 `compare`。过滤支持有序经校验的排除规则，高级选项为经验证的类型化字段。低版本未知字段提示迁移，高版本未知或单字段不符时拒绝载入。调度规则使用 `manual`、`interval`、`daily`、`at_startup`、`after_success` 等辨别类型；工作流绑定任务引用，由本地校验循环依赖。

导出清单带格式版本、导出器版本和任务、逻辑目录、节点角色、调度与工作流定义。绝对路径、认证、Rclone 配置位置、物理主机凭证、确认及运行状态均从导出中剔除。导入时先预览冲突，验证名称和引用，显式重新绑定，每次导入将任务执行与调度置为待审，Bisync 须重新走受控流程。
