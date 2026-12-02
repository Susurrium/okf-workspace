# 架构与数据

[文档入口](../../README.md#文档入口) · [接口](../INTERFACES.md) · [部署](../DEPLOYMENT.md) · [Vault Contracts](../../engine/workspace/vault/system/contracts/README.md)

本文件维护系统边界、组件职责、数据归属与核心运行不变量。Artifact 精确字段、枚举、路径和可写区域由 Contracts 定义；API/CLI 协议见接口文档；安装、同步与恢复流程见部署指南。

[![系统总览](visualizations/overview.svg)](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html#system)

## 交互式架构视图导览

[Archify 交互架构查看器（在线）](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html)（离线克隆可直开 [visualizations/index.html](visualizations/index.html)）按**“3 张宏观全景 + 5 张细节聚焦”**组织 8 张可独立打开的原生交互图，节点附有仓库路径与行号；生成与校验方法见[开发指南](../DEVELOPMENT.md#架构可视化)。

| 分组 | 视图 | 图型 | 回答的核心问题 |
| --- | --- | --- | --- |
| 宏观全景 | [系统全景与信任边界](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html#system) | Architecture | 入口、进程、Vault 同步域、State 非同步域与外部服务的整体边界 |
| 宏观全景 | [客户端宿主与 Engine 模块](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html#components) | Architecture | Dashboard（Apex/Tasks）、Claudian 隔离层与 Engine 全模块（含检索底座）的分工 |
| 宏观全景 | [信息流与数据契约](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html#information) | Dataflow | 多元输入如何经人工决策进入 Vault 长期内容、State 运行态及检索回读 |
| 细节聚焦 | [文件导入与多引擎转换](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html#intake) | Workflow | 跨端原件归档、v5 申请核验、5 路转换分发、QC 门禁与双落点回执 |
| 细节聚焦 | [订阅同步与源管理](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html#feeds) | Architecture | 双 forced-command SSH 边界、四流路由、惰性 Digest、五态决策与 CAS 源管理 |
| 细节聚焦 | [AI 交接与权限沙盒](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html#ai-bridge) | Sequence | `okfBridge v1` 固定 Codex 交接、Prompt/沙盒审批与显式 AI API 写入保护 |
| 细节聚焦 | [后台语义任务状态机](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html#semantic-lifecycle) | Lifecycle | 异步检索/生成超时、发布前可取消边界、原子发布及失败重试回路 |
| 细节聚焦 | [部署、双环境隔离与灾备](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html#deployment) | Architecture | `OKF`/`OKF-Test` 隔离、受管进程生命周期、LiveSync、外部解析与三层备份 |

---

<a id="system-overview"></a>

## 系统概览与安全边界

[查看交互图：系统全景与信任边界 ↗](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html#system)

Vault Markdown/YAML 和原件保存长期语义内容；Engine 在 Vault 外的本机 State 保存凭据、执行记录、缓存与索引。用户可从 Obsidian 编辑器、Dashboard、Claudian、终端或浏览器进入同一工作空间，各入口使用独立的权限与执行机制。

| 入口 | 执行者和文件去向 |
| --- | --- |
| Obsidian 原生文件、链接、编辑器和属性 | 人可直接创建、阅读和编辑 Vault 笔记及普通任务。使用日记或模板时按已配置路径初始化。原生保存不依赖 Dashboard 或 Engine API。 |
| Dashboard | 从 Vault 读取领域视图并直接完成简单人工等价编辑；跨资料发布、文件转换、订阅同步和后台任务等调用 Engine API。 |
| Claudian 功能区、命令面板或已打开的会话 | Claudian 直接打开会话并运行所选 Provider；Dashboard 的公开 Bridge 是携带任务与上下文的可选 Codex 交接入口。 |
| 终端 `okf` 和 Windows 计划任务 | CLI 按命令直接调用领域模块，处理笔记、导入、检索、订阅或维护。桌面 Dashboard 持有本地 API 生命周期，CLI 有独立执行入口。 |
| Web Clipper | 浏览器模板先写 Web Capture（不调用 AI、不持有 token）。用户选择保留后，由 Engine 发布为 Source 与 Source Text。 |

原生保存与领域发布产生的文件均可被 Dashboard 观察刷新、被 Engine 增量索引、并经 LiveSync 双向复制到各设备。检索始终以索引定位候选，再回读磁盘上的真实 Markdown 文件。

### 安全与信任边界

| 边界维度 | 约束机制 |
| --- | --- |
| 本地 API 与进程生命周期 | `okf-server` 拒绝绑定非 loopback 地址；`/health` 外全部接口要求 State 内 `Bearer` token；CORS 仅放行明确本地来源；桌面端通过 `--exit-on-stdin-close` 随宿主退出。 |
| 跨 Vault 写入防呆 | 配置了 Vault fingerprint 的 Dashboard 在写入前核对服务身份并随请求发送 `X-OKF-Vault-Fingerprint`，Engine 拒绝身份不匹配的写入。 |
| 路径与并发保护 | 规范路径拒绝绝对路径、目录穿越、Windows drive/UNC/ADS 及设备名；笔记与布局写入采用读取快照版本校验，并发冲突返回 HTTP 409 并保留原文件。 |
| 远端最小权限 | AI Daily 同步与订阅管理分别使用两条专用 forced-command SSH alias（只读 `feed-export.v1` 与 CAS 写 `source-admin.v1`）；MarkItDown 子进程无网络隔离；自建 MinerU 受 GPU 与回环监听守卫保护。 |
| 双环境强隔离 | 正式环境 `OKF` 与固定测试环境 `OKF-Test` 严格隔离 Vault、State、凭据、API 端口（8765/8766）、Obsidian profile、同步数据库与全局计划任务归属。 |

---

<a id="module-boundaries"></a>

## 组件宿主与模块边界

[查看交互图：客户端宿主与 Engine 模块 ↗](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html#components)

### Dashboard 统一宿主

`okf-workspace-dashboard` 是唯一工作台插件构建，将 OKF 领域层、内嵌 Apex 与内嵌 Tasks 收敛于同一宿主：

- **OKF 领域层**：负责直接读取 Vault 生成领域视图、通过 `ArtifactEditPolicy` 限制可直写字段、管理本地 Engine 进程（`local-service.ts`）、驱动 single-flight 增量索引（`index-sync.ts`）、轮询语义任务通知及分页快照缓存。转换、跨文件发布、后台语义操作及 State 访问统一交由 Engine，不复制 Engine 状态机。
- **内嵌 Apex**：作为源码子树（`dashboard/apex/`）嵌入，统一托管工作台布局（`side` / `stacked` / `immersive`）与习惯、记账、阅读、专注等原生服务，同时严格排除上游独立 RSS、PM 模型、技能库和外部调度入口（采用边界见 [Dashboard UPSTREAM](../../dashboard/UPSTREAM.md)）。
- **内嵌 Tasks**：直接扫描和回写任务原笔记，并将配置单向导出到 `system/views/Tasks.md` 供 Engine 生成有限任务投影。

### Engine 模块分层

Engine 采用清晰的单向分层，避免模块间循环依赖：

- **入口层（`api/`、`cli.py`、`server.py`）**：提供本地 REST API 与 `okf` CLI 两种独立入口，共享同一套领域实现。
- **业务编排层（`notes/`、`importers/`、`feeds/`、`ai/`、`semantic/`、`projections/`、`dashboard/`）**：分别处理人工笔记与 Web Capture、文档入库与转换、Feed 同步与决策、显式 AI 工作流、后台语义任务以及视图投影。Intake 与 Feeds 互不直接调用实现，跨模块流程由应用层组合。
- **共享领域底座**：
  - **Sources（`sources/`）**：独占 Source / Source Text 的身份去重、进程内元数据加速查找与成对原子发布。
  - **Retrieval（`retrieval/`）**：维护 SQLite FTS5（`unicode61`）、分块、双链图谱与可选 `fastembed` 向量索引；默认排除 `dashboard: true` 工作台与 `.dashboard-backup/`；上下文读取器（`context.py`）始终回读真实 Markdown。
- **Foundation（`okf/`）与运维模块**：提供 Contracts、无损 frontmatter、路径安全、关系解析、时间/核验读取、原子文件操作、校验器、迁移与治理。
- **独立与外部服务**：`services/markitdown/` 是独立部署的异步转换服务，`integrations/mineru/` 保存自建 MinerU 接入与运行守卫资产；旧 `services/originals/` 仅用于历史恢复。

### Claudian 接入

[查看交互图：AI 交接与权限沙盒 ↗](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html#ai-bridge)

Claudian（`okf-claudian`）拥有独立功能区按钮、新建会话和内联编辑命令，管理多 Provider runtime、认证与会话；核心与共享模块不导入任何 OKF 业务代码，OKF 适配严格隔离在 `claudian/src/integrations/okf/`（`OkfBridge.ts`、`OkfPromptPolicy.ts`）。

- 用户直接发起的会话使用所选 Provider；Dashboard 通过冻结协议 `okfBridge v1` 交接时，校验路径与动作，**固定选择 Codex**（永不静默回退到 Claude），保留同名 Source 与 Source Text 的双角色上下文 chip，默认仅预填输入框由用户确认发送。
- 直接会话与交接会话共享部署到 Vault 的 Workspace Kit（根 `AGENTS.md`、`.agents/skills/` 下的受管 Skills 与 `system/` 规范），交互上下文受提示模式（`okf-native` / `claudian-full` / `custom-replace`）、作用域 AGENTS、所选 Skill、历史记录和传入文件/选区共同影响。
- 源码接入边界见 [Claudian UPSTREAM](../../claudian/UPSTREAM.md)，公开协议与提示模式见[接口](../INTERFACES.md#bridge)。

---

<a id="data-ownership"></a>

## 信息流与数据归属

[查看交互图：信息流与数据契约 ↗](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html#information)

| 数据 | 所有者与存储 |
| --- | --- |
| Capture、文件申请/回执 | Intake；Vault 保存内容和显示投影，执行状态在 State |
| 原件与附件 | 用户长期内容；Intake 核验，LiveSync 复制完整字节至 `sources/originals/` |
| Source 身份、用途、正文 | Sources（`sources/records/` 与 `sources/extracts/`） |
| Feed cache、Digest、决定回执 | Feeds（缓存/游标/回执在 State；打开完整期次时惰性创建 Vault Digest） |
| Course、Lesson、Study Guide | Workspace Learning（`learning/`） |
| Wiki、Wiki Map | Workspace Knowledge（`knowledge/`） |
| Project、日志、Decision | Workspace Projects（`projects/`） |
| Daily、Reflection、Review | Workspace Life（`life/`） |
| 个人资料、偏好和约束 | 用户明确维护的 Vault `self/` 内容 |
| 转换、语义操作与索引 | Vault 外本机 State；长期结果原子发布到 Vault |
| Claudian 设置与会话元数据 | Vault 的 `.claudian/`，设备会话元数据按设备分目录 |
| Provider 原生会话记录 | Claudian 从对应 Provider 的原生会话存储读取 |
| Contracts、模板、Views、Policies、Skills | Engine 可部署资源（受管 Skills 位于 `.agents/skills/`） |
| Apex 习惯、记账、阅读、专注及实例配置 | 原生服务、JSON / plugin data |
| 顶部常用操作、显示开关与 Capture 草稿 | Dashboard 本机插件配置（`data.json`，排除同步）；草稿按默认/课程/项目上下文隔离 |
| 工作台布局、便签、清单、安全副本 | Dashboard/Apex 工作台 Markdown（顶层 `dashboard: true`） |

### 本机 State 存储与恢复

语义任务和转换记录由所属 Store 原子持久化为权威 JSON；`State/indexes/operations/` 与 `State/indexes/conversions/` 保存可重建的 SQLite 查询目录（支持快照版本一致性分页与增量拉取）。记录写入先标记派生更新未完成，再原子保存 JSON 并更新目录；中断后从 JSON 核对恢复，目录损坏保留诊断副本后自动重建；领取任务仍重读候选记录，且所有恢复操作不改写 Vault。Sources 的身份加速缓存限于进程内元数据，命中后重读候选；Feeds 先用期次元数据定位条目，再加载对应正文。

### Artifact 与公共字段

外部兼容读取要求 YAML 可解析且 `type` 非空，容许未知类型、扩展字段与断链；Workspace 自产文件严格遵循 Profile v3。普通编辑执行局部校验，部署、迁移和专项审计执行完整 Profile 校验。精确字段与路径统一查阅 [Contracts](../../engine/workspace/vault/system/contracts/README.md)。根 `index.md` 是人工导航，`log.md` 是无 YAML 的连续项目日志，二者分别承担导航与过程记录。

### 人工内容与 AI 写入

人工监督下的讨论、整理与可见生成按正常内容保存。无人值守后台生成、长期复用且未检查的 Wiki 标注生成来源与时间（`generated`）；核验记录（`verified`）对应实际核验人或核验流程。学习完成由用户明确确认，生成、阅读、讨论或答题**不自动写入 `studied_at`**。后台只替换目标 Contract 允许的 `ai:auto` 区域，完整保留人工区域（`human:notes`）和未知字段；交互修改遵循用户授权与沙盒策略。

### Source 与用途

资料身份与课程/项目无关，按原件哈希或规范 URL 识别，首次来源渠道（`ingested_via`）保持不变；用途按 `purpose + course + project` 幂等合并。正式用途仅清理无上下文或与本次课程/项目匹配的待决定项，其他已确认用途和待决定项保留。“现在生成”另外建立后台任务，“稍后生成”只保存用途不建空白目标；Feed 未决策条目留在候选缓存。普通 Capture 成功整理到长期目标后删除，明确丢弃进入本地回收站；Web Capture 先确定性发布为 Source 与 Source Text（图片异步镜像，失败保留远端链接）。调用语义见[接口](../INTERFACES.md#web-clipper)。

---

## 核心运行机制

### 文件导入与多引擎转换

[查看交互图：文件导入与多引擎转换 ↗](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html#intake)

Dashboard 先将主文件及关联附件按 SHA-256 归档到 `sources/originals/<sha256>/`，再写入带相对路径的 v5 申请 `system/imports/<uuid>/request.md`（兼容历史 v4 单文件申请）。桌面 Engine 等待声明文件经 LiveSync 到齐，并在接受时核验字节长度与 SHA-256。CLI 与本地上传 API 直接提交导入，共享同一原件存储、格式路由、QC 与发布流程。

`store` 仅登记原件与资料（无正文不建空白 Source Text）；`convert` 优先复用已发布正文，必要时按格式与配置路由到五种方式之一：`markdown-native`（原文读取，原 YAML 进正文代码块）、`mineru-cloud`（默认，带页/图级自适应补充 OCR）、`markitdown-service`、显式启用的 `mineru-self-hosted` 或 `ai-direct`（Codex 沙盒自主调用文档工具）。仅发布正文实际引用的附件。成功结果持久化到 State 后清理转换工作副本，保留完整 export 与 QC；失败保留恢复依据（仅 QC 通过且发布失败可续发，换方式显式产生新 revision）。同步接收器另行将结果投影为 Vault 中的 `receipt.md` 供各设备展示。协议与重试细节见[转换协议](../INTERFACES.md#conversion)。

### 订阅读取、保留与源管理

[查看交互图：订阅同步与源管理 ↗](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html#feeds)

Feed cache、独立游标与用户决定回执位于本机 State。AI Daily 通过专用只读 forced-command SSH alias（`feed-export.v1`）增量拉取 `hotspot`、`news`、`learning` 与独立游标的 `papers` 四条 stream，整页校验落盘后才推进游标；PkuHoleObserver 获取 TreeHole 快照。新增、启停与移除来源由另一把专用 forced-command SSH alias（`source-admin.v1`）处理，实行“先预览缓存，再以 CAS revision + idempotency key 确认”。

Engine 提供 Digest 路径和正文；Dashboard 仅在用户打开完整期次时创建缺失文件，已有笔记由 Engine 刷新。Today、Reading 和 Digest 共享条目与决定身份，支持五种离散动作（`learn-now` / `learn-later` / `wiki-now` / `source-only` / `ignore`）。明确保留会发布或复用 Source 及可用正文，启用语义自动化且选择“现在生成”时才额外入队后台任务。数据流与失败边界见[订阅协议](../INTERFACES.md#feeds)。

### AI 交互与显式执行

[查看交互图：AI 交接与权限沙盒 ↗](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html#ai-bridge)

除 Claudian 可见会话与 `okfBridge v1` 交接外，Engine 的显式 AI 接口直接执行问答、自测或受控笔记编辑。检索先刷新增量索引并定位候选，再回读真实 Markdown；问答和自测返回内容与 `actual_reads`，受控笔记编辑经快照版本校验（并发变化返回 409）仅写目标允许的 `ai:auto` 区域，并支持改动摘要与撤销（`/undo`）。入口见[领域 API](../INTERFACES.md#领域-api)。

### 后台语义任务状态机

[查看交互图：后台语义任务状态机 ↗](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html#semantic-lifecycle)

可见交接与后台生成共享同一套 Contracts 和 Skills。后台学习材料（Study Guide）与 Wiki 生成经 `POST /semantic/operations` 按“来源 + 用途 + 课程/项目上下文”去重入队，由独立语义 Worker 按真实阶段推进：`queued → retrieving（12s 子进程上限）→ generating（600s 只读 Codex 子进程上限）→ publishing（校验、加锁、原子发布）→ indexing → completed`。进入 `publishing` 前可随时取消并终止子进程；失败保留 Source 且不生成残缺占位笔记，可按已保存参数重试。

### 部署、多端同步与双环境隔离

[查看交互图：部署、双环境隔离与灾备 ↗](https://susurrium.github.io/okf-workspace/architecture/visualizations/index.html#deployment)

正式部署由版本包（Engine wheel + 锁文件 + 两套插件成品 + 运维脚本）安装并生成 `deployment-receipt.json` 哈希回执；Windows 计划任务仅由指定正式环境持有（每日维护 02:30、Feed Sync 06:50）。LiveSync（Caddy + CouchDB）跨设备双向复制 Vault 笔记、完整原件（≥64 MiB）与导入申请/回执，排除本机 State、Dashboard `data.json`、`.git/`、`.trash/` 与全部凭据。灾备由可选本机 Git checkpoint、Windows 端 Restic 与服务端 CouchDB 逻辑快照 + Restic 共同构成。详见[部署指南](../DEPLOYMENT.md)。

---

## 专题数据契约补充

以下两项数据规则由多个组件共同依赖，在此作为单一规范正文维护（对应锚点由接口文档与上游采用策略引用）。

### 项目类别

`project_category` 的字符串类型由 Project Contract 定义，仅保存在项目主页；保存时首尾去空白后须为 1–80 个 Unicode 字符，不含控制字符、区分大小写且无固定枚举。缺失为未分类，清除删除字段，多主题使用 tags，AI 不推断类别。类别修改保护路径、正文、状态、任务和扩展字段，批量修改逐项检查原值。看板分组、置顶与手动顺序属于视图状态；跨类别/状态列分别修改类别/状态字段。

### 任务与工作台

Dashboard 内嵌 Tasks，勾选或改期写回任务原笔记。Tasks 配置单向导出到 `system/views/Tasks.md`，供 Engine 投影读取。完整查询由 Dashboard/Tasks 执行，Engine 会报告无法解释的全局查询。工作台清单归所属工作台，普通任务和清单均排除不适用的来源及备份；人工操作见[任务](../USER-GUIDE.md#任务)。

工作台由顶层 YAML 布尔值 `dashboard: true` 识别，路径和注册表不决定身份。缺失 schema 兼容旧工作台，正整数为兼容版本；非空 Artifact type 与工作台标记并存、非布尔标记、非法 schema 或 YAML 都报错并保留原文件。Engine 发布器拒绝工作台目标，迁移逐字节保留工作台及异常身份文件。

工作台文件名保留 Unicode，改展示名保留路径，取消注册保留文件。注册表缺失时从有效 frontmatter 恢复，排除隐藏目录、安全副本和根 index；按路径排序，优先 dashboard，否则首项。显式登记但尚未同步的路径保留；存储读取失败停止恢复。默认检索与索引排除工作台和根 `.dashboard-backup/`，显式附加时读取当前正文；工作台继续参与备份恢复。

#### 工作台布局

布局由 Dashboard 保存到所属工作台 frontmatter，保留未知字段和正文。

| 字段 | 语义 |
| --- | --- |
| `layout` | `side`、`stacked`、`immersive`；缺失时跟随插件默认布局 |
| `immersive` | 卡片列表；显式空列表与缺失分别保留 |
| 卡片 `id` | `section:<稳定 ID>`、`card:<卡片 ID>`、`widget:<组件键>`；旧名称仅在唯一匹配时转换 |
| `w`、`cap` | 1–12 列、3–240 个 10px 网格行，行跨度包含底部间距；运行时 `h` 保存为 `cap` |
| `x`、`y` | 可选非负整数坐标，同时存在且 `x + w <= 12` |
| `fixed`、`hidden` | 可选布尔值：保留指定高度、隐藏卡片 |

沉浸式成员属于当前工作台，左右/上下布局使用全局开关；移出组件保留实例配置和共享服务。顶部常用操作与当前工作台的快捷按钮分别保存；顶部、侧栏、网格入口的显示状态各自控制，同一 Capture 上下文共享会话和固定重试目标。原生字段优先于旧 `workbench_layout`，旧字段仅在内存转换，明确保存后写原生字段并保留旧字段及扩展。旧上游粗网格高度读取时换算。不支持的布局、重复 ID、非法尺寸/坐标报错。布局经 frontmatter API 局部写入，检查身份及卡片旧值；不同卡片可并发合并，同卡片和顺序冲突拒绝覆盖。
