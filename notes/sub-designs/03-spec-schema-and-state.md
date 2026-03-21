# 子设计 03：Spec、Schema 与状态

> 状态：暂定设计记录，未实现。

## 目标

定义 frozen spec 的权威载体、字段放置位置、继承规则，以及 spec / execution 两条状态线。

## 权威载体

当前设计正式采用“两层权威”：

- `manifest`
  - 负责 orchestration 级信息
  - 包括任务结构、依赖、worktree 语义、file class、基础运行配置
- `versioned task spec`
  - 负责每个 parent task 当前冻结的执行契约
  - 是 `acceptance / rejection / evidence / review / risk` 的权威来源
- `runtime state`
  - 只负责指出当前正在使用哪一版 frozen spec，以及当前执行状态

原则：

- 不把所有冻结内容直接堆进 manifest
- worker / validator / supervisor 执行期读取当前 frozen spec

## 字段分层

### Artifact

承载详细分析、review 过程、对齐过程和长说明。

包括：

- `findings`
- `risk_register`
- `risk_drivers`
- `assessment_confidence`
- `candidate_*`
- `open_questions`
- 对齐记录
- rationale
- reviewer comments

### Versioned Task Spec

承载执行期真正需要的冻结契约。

### Runtime State

承载运行时状态、版本指向、报告位置和路由信息。

## Freeze 的最小门槛

进入 `frozen` 前，至少需要以下信息已经确定：

- `acceptance_criteria`
- `rejection_criteria`
- `evidence_required`
- `risk_level`
- `tripwire_sensitive`
- `non_goals`
- `assumptions`
- `remediation_policy`

还必须满足：

- 风险等级已经过用户确认
- 关键 review findings 已吸收进 spec、转化为约束，或被明确拒绝并记录
- `open_questions` 已清空、关闭，或转化为明确的 `assumptions`
- 当前 parent task 的 Ralph task 结构已经足够支撑执行

## Parent Task / Ralph Task / Artifact 的分工

### Parent Task

持有完整结果定义和主要风险约束。

### Ralph Task

只持有局部执行闭环所必需的最小切片。

### Worker Prompt

默认只注入当前 Ralph task 所需的最小执行切片。

### Validator / Reviewer Prompt

必要时再看到更完整的父级约束。

## 最小字段集合

### Parent Task 最小冻结字段

- `acceptance_criteria`
- `rejection_criteria`
- `review_checklist`
- `evidence_required`
- `non_goals`
- `assumptions`
- `remediation_policy`
- `risk_level`
- `tripwire_sensitive`
- `source_ref`

### Ralph Task 最小冻结字段

- `title`
- `gates`
- `acceptance_criteria`
- `evidence_required`
- `stop_conditions`
- `source_ref`

### Runtime State 最小新增字段

- `spec_status`
- `spec_version`
- `frozen_spec_path`
- `spec_invalidated_reason`
- `resolution_scope`

## 继承规则

当前设计采用“parent 定义全局约束，Ralph 只做最小补充”。

### Parent-Only

- `rejection_criteria`
- `non_goals`
- `remediation_policy`
- `risk_level`
- `tripwire_sensitive`

### Inherit + Append

- `acceptance_criteria`
- `review_checklist`
- `evidence_required`
- `assumptions`

### Ralph-Local

- `gates`
- `stop_conditions`
- 局部 `acceptance_criteria`
- 局部 `evidence_required`

组合语义：

- `effective_acceptance = parent + ralph_local`
- `effective_evidence = parent + ralph_local`

原则：

- 默认不允许 Ralph 覆盖 parent 的冻结约束
- 如果确实要覆盖，应视为 spec 变更

## Taskization Draft 与 Taskization Commit

当前把 taskization 理解为两层：

- `taskization draft`
- `taskization commit`

原则：

- spec 未完全冻结前，可以先形成 task 草案
- 只有 spec 已冻结后，task 才能进入正式可执行 spec / manifest

## 双状态线

### Spec Lifecycle

当前只保留最小状态：

- `draft`
- `alignment_pending`
- `frozen`
- `invalidated`

### Execution Lifecycle

继续沿用当前 orchestrator 的主运行态：

- `pending`
- `running`
- `repair_in_progress`
- `resolution_in_progress`
- `semantic_replay_required`
- `ready_to_merge`
- `merged`
- `complete`
- `failed`

## Spec Status 的最小转移

- `draft -> alignment_pending`
  - review 结束，已形成可对齐的 criteria 草案
- `alignment_pending -> frozen`
  - 关键 criteria、风险等级和必要控制已确认
- `frozen -> alignment_pending`
  - 执行中发现 `spec ambiguity`
- `frozen -> invalidated`
  - 触发 tripwire、发现根本性 spec flaw、或当前定义被明确否决
- `invalidated -> draft`
  - 基于新认识重新起草

## 事件归属

### 更接近 execution 的事件

- test fail
- build fail
- gate fail
- 局部实现错误
- 证据缺失但标准未变

### 更接近 spec 的事件

- acceptance / rejection 需要修改
- 用户发现目标理解错误
- review 发现 plan flaw
- 触发 tripwire
- 需要重新界定 `non_goals` 或 `assumptions`

## Spec Version

`spec_version` 的用途：

- 每次 freeze 成功后递增
- worker / validator report 记录所基于的 `spec_version`
- 若 spec 已变更，旧版本报告默认不能直接消费

补充规则：

- `spec_version` 不匹配的报告不得直接驱动 commit、进入下一个 Ralph task 或 merge
- 旧版本报告最多只能作为参考材料

## Resolution Scope

`resolution` 不应混合承担完全不同的问题类型。

当前区分：

- `execution resolution`
- `spec resolution`

如果短期内不新增 lane，则至少在 resolution report 中保留：

- `resolution_scope = execution | spec`

该字段：

- 作为 runtime / report 字段保留
- 不进入 frozen spec
- 不作为 manifest 字段
