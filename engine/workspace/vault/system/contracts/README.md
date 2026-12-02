---
type: System Contract
title: Workspace Artifact Contracts
---

# Workspace Artifact Contracts

本目录是 Workspace 笔记结构的唯一规范来源。每种权威 Markdown 只对应一个 YAML
Contract；Dashboard、Templater、Codex Skills、后台服务和验证器共同读取或遵守它。

- `base.yaml` 定义所有笔记共有的字段、类型和不可复用的状态含义。
- 每个 `<artifact>.yaml` 只定义该类型额外的路径、字段、状态和区域。
- `status` 只表示内容成熟度，不表示学习进度、项目进度或后台任务进度；缺失时按 OKF 规则视为 `stable`。
- `regions.required_ai` 必须使用成对的 `ai:auto` 标记；`regions.optional_ai` 允许旧笔记或纯人工笔记没有标记，但一旦出现就必须完整成对。自动 AI 只能写这些区域。
- `regions.required_human` 中的标记区域由用户拥有，自动 AI 不覆盖。
- 后台排队、运行、重试和错误详情只保存在 Vault 外的 State；Markdown 只保存长期有意义的内容状态。
- `generated` 只在内容真正生成成功后写入，不能表示排队或占位。
- 未知 YAML 字段必须保留；新增状态必须先修改 Contract 和验证器，再写入笔记。
- 临时扩展字段可以被保留，但只要 Dashboard、Skill 或程序开始读取某个字段，它就必须进入对应 Contract 并声明类型；不能让隐藏的代码约定长期游离在规范之外。

## 时间与核验读取

`temporal` 字段接受 ISO 字符串以及 YAML 原生日期、日期时间；`datetime` 字段按各自类型约束读取。
投影将合法时间值转换为 ISO 字符串，保留 `studied_at` 的日期精度和完成语义，不改写原笔记。
新写入的日期时间包含明确时区；历史无时区值继续可读，不自动补充本机时区。

`verified` 仅消费已有的明确核验记录。有效事件包含非空 `by` 与合法 `at`，可记录实际核验人或核验流程。
判断生成内容已经核验，需要核验事件与生成事件均具有明确时区，且核验时间不早于生成时间；
比较时使用 UTC。空事件、非法时间或无法确定先后的时间继续显示待核验，Dashboard 提供字段诊断，
Engine 记录对应路径和字段的警告。单篇笔记的异常核验元数据不阻断其他笔记的目录投影。

## Synced document input

`document-import-request.yaml` 描述用户提交的文件和处理选择；新申请位于
`system/imports/`，`file` 指向 `sources/originals/<sha256>/<filename>` 中的完整原件。
带相对路径的申请使用 `request_version: 5`，必须明确 `action: store` 或 `convert`，
`relative_path` 保存主文件在本次选择范围中的规范相对路径。
`attachments` 为列表，每项包含 `relative_path`、`file`、`file_sha256` 和 `size_bytes`，
分别表示附件在同一选择范围中的相对路径、Vault 原件路径、SHA-256 和字节数。
附件 `file` 必须位于所声明哈希对应的原件目录，单个文件大于 0 且不超过 64 MiB。
原件与附件先保存并核验，再写入申请。接收时等待全部声明文件到达并核验。
版本 4 的单文件申请继续读取，缺省相对路径采用原文件名。
`store` 只带资料归属，不带 `quality`、`method`、`generate`，也不创建转换任务。
`convert` 必须带完整转换选项。缺少版本和动作的旧申请保留转换语义。
Source 的 `text` 仅在正文存在时写入；无正文原件是正常资料，不创建空白 Source Text。
Markdown 自动读取原文，前置 YAML 连同分隔符保存于正文的 YAML 代码块。
原件、申请和回执使用同一套 Vault 同步。`transport: file-store` 和 `original_store`
仅用于读取迁移前的历史申请，新写入禁止使用；旧 `inbox/uploads/` 申请仍可接收。
`document-import-receipt.yaml` 是 Engine 结果投影，不是执行权威，也不触发原件删除。
