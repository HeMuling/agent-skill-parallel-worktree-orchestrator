# 子设计 04：Agent、角色与上下文

> 状态：核心 role contract 已实现；本文记录当前落地与设计取舍。

## 目标

定义专业角色、功能型 subagent、runtime lane、role files，以及 token 使用策略。

## 当前实现对照

已经落地：

- `professional_role + functional_role` 已进入 task spec / prompt contract。
- `role_contract.py` 会按 stage 解析 role bundle，并把 supporting roles、expected artifact、escalation rule 一起注入 prompt。
- repo-stable `roles_root` 已由 bootstrap materialize，当前内置了 professional / functional 两组 role files。
- `plan_review`、`criteria_alignment`、`taskization_draft`、`taskization_commit`、`worker`、`validator`、`repair`、`semantic_replay`、`resolution` 都已经有 stage-aware role profile。

当前设计取舍：

- “是否值得分出独立 sidecar subagent”当前主要仍是 prompt / contract 级表达。
- 当前设计不要求新增 runtime lane，也不要求自动 agent fan-out；supporting roles 先作为 prompt bundle 生效。

## 角色拆分

当前把“角色”拆成两条轴：

### 专业角色

表示需要哪种专业判断，例如：

- `Software Engineer`
- `Data Scientist`
- `ML Engineer`
- `Research Scientist`

### 功能型 Subagent

表示当前负责什么，例如：

- `plan-reviewer`
- `criteria-designer`
- `red-team reviewer`
- `taskizer`
- `validator`
- `integrator`

## 组合原则

实际运行中的 subagent 应被理解为：

- `professional_role + functional_role`

例如：

- `Research Scientist + plan-reviewer`
- `ML Engineer + red-team reviewer`
- `Software Engineer + integrator`

## 与四段流程的关系

当前不把“专业角色”“subagent”“四段流程”做一一绑定。

更合适的是把它们当成几条正交轴：

- `stage`
- `professional_role`
- `functional_role`
- `agent_instance`
- `runtime_lane`

其中：

- 四段流程回答“现在处在哪一步”
- 专业角色回答“需要哪种专业判断”
- 功能型角色回答“当前谁来做什么”
- subagent 回答“是否值得分出独立 agent”
- runtime lane 回答“工作发生在哪条车道”

## 默认 agent blueprint

当前更适合作为 blueprint 的组合单元：

- `stage + professional_role + functional_role + scope + expected_artifact + escalation_rule`

### Plan Review

- 功能职责：`plan-reviewer`、`red-team reviewer`、必要时 `feasibility reviewer`
- 专业角色按任务类型选择
- 输出应是 review artifact，不是最终 task

### Criteria Alignment

- 功能职责：`criteria-designer`、`user-alignment drafter`、高风险时 `risk reviewer`
- 可以有多个 sidecar subagent
- 对外沟通由 supervisor 统一整合

### Taskization

- 功能职责：`taskizer`、`dependency mapper`、`execution planner`
- 只能消费已冻结的 criteria

### Execution & Validation

- 功能职责：`worker`、`validator`
- 高风险时增加 `independent reviewer` 或 `red-team validator`
- 执行者与验证者不应完全是同一逻辑身份

## Runtime Lane

当前 orchestrator 的 session role 是运行通道，不是专业角色：

- `orch-supervisor`
- `task-<semantic_name>`
- `repair-<semantic_name>`
- `replay-<semantic_name>`
- `resolution-<semantic_name>`

原则：

- 保持现有 lane 稳定
- 不因为引入专业角色就新增 tmux session 类型

## 多 Agent 协作

当前采用 manager-style orchestration：

- supervisor 负责调度、整合、路由和决策
- subagent 负责局部职责
- task worker 不应自行决定全局流程切换

## Role Files

当前设计倾向把 role files 放在 repo 的稳定目录，而不是 `.orchestrator/` 这种 runtime 目录。

原因：

- `.orchestrator/` 更接近 materialized runtime
- runtime 目录更容易被 bootstrap / refresh 影响
- repo 自己的角色定义应作为长期资产被版本管理

## Role Files 的最小加载契约

每个 subagent 默认只读取最小必要上下文：

- 1 个 `professional role`
- 1 个 `functional role`
- 1 个相关 plan slice 或 task brief
- 0 到 1 个上一阶段摘要 artifact

不建议：

- 给单个 subagent 同时加载过多 role files
- 把整份 plan 和全部讨论历史重复喂给多个 subagent
- 在 role file 中嵌入过多 repo 背景和长篇说明

当前 role file 更适合只保留：

- 关注点
- 禁忌
- 输出契约
- 升级条件

## Token 使用原则

当前采用 `artifact-first`，而不是 `prompt-first`。

核心原则：

- 每一阶段先生成结构化产物
- 下一阶段优先读取结构化产物
- subagent 只接收和自己职责直接相关的 plan 切片、role file path、上一阶段摘要
- 不重复把整份 plan 和整段讨论喂给每个 agent

建议保留的中间产物包括：

- `plan_review.json`
- `criteria_packet.json`
- `decision_log.md`
- `task_spec.json`
- `validation_report.json`

## 最小 Prompt 注入策略

当前采用：

- path-first
- slice-first
- role-minimal

原则：

- prompt 默认传路径和最小切片，不重复内嵌大段正文
- 每类 agent 只读取完成自己职责所需的最小输入
- 详细 review 过程、长 rationale 和全量历史默认保留在 artifact 中

### Worker Prompt

默认只注入：

- `task_id`
- `ralph_task_id`
- `spec_version`
- `frozen_spec_path`
- 当前 Ralph task 的最小执行切片
- 当前生效的父级红线摘要
  - `rejection_criteria`
  - `non_goals`
  - 局部相关的 `acceptance_criteria`
  - 局部相关的 `evidence_required`
- `allowed_write_roots`
- 上一次尝试的短摘要
- 当前应写入的 report path

默认不注入：

- 全量 review 过程
- 全量 risk register
- 全量历史报告
- 与当前 Ralph task 无关的 criteria

### Validator Prompt

默认只注入：

- `task_id`
- `ralph_task_id`
- `spec_version`
- `frozen_spec_path`
- 本次待验证产物路径
- 当前 effective criteria slice
- required review items
- mandatory evidence list
- file class 摘要
- validator report 输出路径

默认不注入：

- 全量 plan
- 全量父级 spec 正文
- advisory review item 的长解释

只有在 `risk_level = high` 或 `tripwire_sensitive = true` 时，才默认展开更多审查上下文。

### Supervisor Prompt

默认只注入：

- 当前 runtime snapshot 的短摘要
- 最新 report 的结构化摘要
- `spec_status`
- `spec_version`
- `resolution_scope`
- `file_class`
- 当前候选 route
- 是否卡在 user gate

默认不注入：

- 源码细节
- 全量 spec 正文
- 全量 reviewer prose

supervisor 只有在需要做冻结、路由或升级判断时，才进一步读取更深的 artifact。

### Sidecar Review / Alignment Prompt

默认只注入：

- 相关 plan 切片
- 1 个 `professional role`
- 1 个 `functional role`
- 必要的上游 artifact 摘要
- 明确的输出契约

不建议：

- 把整份 plan 和全部讨论历史重复喂给 sidecar
- 给 sidecar 同时加载多个角色包
- 让 sidecar 直接承担控制平面决策

## Control Plane Policy 与 Local Planning Policy

系统分两层：

- `control plane policy`
- `local planning policy`

### Control Plane Policy

由代码与 schema 强制执行，尽量写死。

### Local Planning Policy

留给 AI 在预算和边界内自主决定。

一句话原则：

- 边界、状态、升级条件写死
- 局部策略、拆分细节、表达方式交给 AI
