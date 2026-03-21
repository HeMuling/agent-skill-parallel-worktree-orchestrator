# 子设计 06：Top-Top Session 的最小人机交互规则层

> 状态：部分实现；`manifest_review` 已有 repo-local runtime gate，但当前仍不包含额外通知基础设施。

## 目标

在不引入额外 dashboard、UI、bridge、tmux adapter 或 app 专用集成的前提下，
定义一套最小规则，让长期存在的 top-top Codex session 稳定承担两类人机交互：

- `manifest_review`
- `runtime_human_gate`

这份设计只讨论规则层，不讨论新的通知基础设施。

## 背景

当前用户通常会保留一个长期存在的 top-top Codex session，用于：

- 发起 orchestrator
- 查看整体进度
- 理解阻塞与风险
- 在必要时做参数确认或方向选择

但当前仓库里的人机交互仍主要停留在：

- repo-local packet
- repo-local CLI confirm script

因此最小目标不是“主动把消息推送到任意客户端”，而是：

- 让 top-top session 在继续 orchestrator 之前，先检查是否存在必须询问用户的事项
- 让 AI 不再静默跳过这些事项

## 核心结论

### 1. 不把“询问用户”建模成普通执行 Task

这里的人机交互不应被建模成普通 parent task 或 Ralph task。

原因：

- 它不拥有 worktree
- 它不对应 branch / commit / validate / merge lifecycle
- 它不适合进入正常 dependency graph

更合适的理解是：

- 这是 top-top session 的 `operator task`
- 它是 control-plane 的一部分
- 但它不是执行面 task

### 2. 最小实现只做规则层，不做主动通知系统

当前设计不依赖：

- tmux 注入
- Codex app 专用接口
- 额外 dashboard
- 额外 UI
- 外部 bridge 进程

当前实现采用：

- top-top session 主动检查
- `manifest_review` 的 repo-local request packet + confirm script
- 现有 packet / snapshot 作为输入
- 现有 confirm 脚本作为执行出口

这是一个 pull-based operator protocol，不是完整通知系统。

### 3. Top-Top Session 是 User-Facing Operator Session

top-top session 的职责是：

- 在继续 orchestrator 前先检查是否存在待处理的人机交互
- 用自然语言向用户解释当前情况
- 收集用户明确回复
- 在得到明确回复后调用现有 repo-local 脚本

它不负责：

- 发明新的 control-plane action
- 直接修改 runtime state 权威字段
- 替 supervisor 做新的 route 选择

一句话原则：

- top-top session 负责问与解释
- runtime state 和 control-plane action 仍由现有脚本和 supervisor 持有

## 两类最小人机交互任务

### 1. `manifest_review`

这是 pre-runtime operator task。

它发生在：

- manifest 已经 schema-valid
- 但其中存在会改变控制流或风险边界的敏感参数
- 这些参数不应被静默接受为默认值

典型参数包括：

- `supervisor.max_parallel_tasks`
- `supervisor.allow_manual_review`
- `base_branch`
- `file_classes`
- `merge_policy`
- `repair_policy`
- 高风险 task 的 `risk_level`
- `tripwire_sensitive`

设计原则：

- `validate_manifest.py` 继续只做 deterministic schema / contract 校验
- 不把“用户确认”逻辑硬塞进 validator
- top-top session 必须在 bootstrap 前做一次 manifest review

### 2. `runtime_human_gate`

这是 runtime operator task。

它覆盖当前已有的两道人机 gate：

- frozen spec confirmation
- direction-change confirmation

对 top-top session 来说，不需要再额外拆分成更多类型；最小规则只要求：

- 先识别 gate 是否存在
- 存在则优先询问用户
- 未 resolve 前不得继续推进相关 task

## 触发条件

### `manifest_review` 的触发条件

当前 runtime contract：

- 只要 manifest 中存在行为敏感参数，且这些参数来自默认值、模糊描述或高风险判断，就触发一次 review
- bootstrap 初始化后，runtime state 会要求一次 `manifest_review`
- 当前 request packet 会稳定列出关键控制参数，以及高风险 / tripwire task 的 operator note

这里的关键不是 schema 是否有效，而是：

- 这些参数是否足以改变 orchestration 行为

### `runtime_human_gate` 的触发条件

只要 runtime 中出现以下任一条件，top-top session 必须优先处理它：

- `confirmation_required = true`
- `direction_change_confirmation_required = true`

这两项是现有实现中的 first-class gate。

## Top-Top Session 的最小检查顺序

每次用户回到 top-top session 继续 orchestrator 时，AI 都应先做下面的检查：

1. 如果尚未 bootstrap：
   - 先跑 `validate_manifest.py`
   - 若 schema 非法，先修 manifest，不启动 orchestrator
   - 若 schema 合法，执行一次 `manifest_review`

2. 如果 runtime 已存在：
   - 读取 `status_snapshot`
   - 检查是否存在 `confirmation_required`
   - 检查是否存在 `direction_change_confirmation_required`
   - 如存在 gate，先暂停普通 orchestrator 叙述，转为询问用户

3. 只有当以上检查都通过后，才继续：
   - 进度汇报
   - 调度讨论
   - 下一步执行

## 与现有脚本的关系

最小规则层明确依赖现有脚本，而不是引入新基础设施。

### Manifest 阶段

- `validate_manifest.py`

它继续负责：

- schema / contract 校验
- 默认值补齐

它不负责：

- 向用户提问
- 解释参数影响

### Runtime 阶段

- `render_status_snapshot.py`
- `render_confirmation_request.py`
- `render_direction_change_request.py`
- `confirm_task_spec.py`
- `confirm_direction_change.py`

这些脚本已经足够支撑最小规则层；其中 `manifest_review` 现在也已有 repo-local runtime artifact：

- `render_manifest_review.py`
- `confirm_manifest_review.py`

## 交互规则

### 1. `manifest_review` 允许多项讨论，但先不要求统一 resolver

在最小实现里，`manifest_review` 可以由 top-top session 直接完成：

- AI 列出敏感参数
- 说明这些参数如何改变行为
- 让用户拍板
- 用户确认后，再由 AI 修改 manifest 或继续 bootstrap

这里先不要求新的 `packet schema` 或统一 resolver。

### 2. `runtime_human_gate` 先保持二元决策

在最小实现里，runtime human gate 不追求多选路由。

原因：

- 当前现有脚本 `confirm_task_spec.py` 和 `confirm_direction_change.py` 本质上都是确认当前已排队 action
- 如果现在就要求“多选一并自动回写不同 route”，规则层不够，必须补新代码

因此当前建议：

- `spec_confirmation`：`approve` 或 `hold`
- `direction_change`：`approve queued action` 或 `hold`

### 3. 未得到明确回复前，默认保持阻塞

最小规则必须明确：

- 如果用户暂不回复，不自动选推荐项
- 默认结果是保持 `blocked`

这样可以避免规则层在没有执行器约束时做出过度自动化决策。

### 4. 询问用户时必须给出最小解释

top-top session 在提问时，至少要向用户说明：

- 发生了什么
- 为什么现在需要用户
- 推荐动作是什么
- 不回复会怎样

但当前最小实现不要求固定 packet schema。

## 建议的提问模板

### `manifest_review`

建议最小模板：

- 哪些参数需要你拍板
- 每个参数会如何影响 orchestrator 行为
- 当前推荐值
- 若你不想现在决定，默认不启动 orchestrator

### `runtime_human_gate`

建议最小模板：

- 当前哪个 task 被 gate 卡住
- 当前 gate 类型是什么
- 当前已排队 action 是什么
- 为什么不能自动继续
- 你是否批准当前 action

## Skill 层应承载什么

这份设计的落点不是新增 UI，而是新增 skill 规则。

skill 中应明确写入：

- top-top session 是 orchestrator 的 user-facing operator session
- 每次继续 orchestrator 前，必须先检查 `manifest_review` 与 `runtime_human_gate`
- `confirmation_required` 和 `direction_change_confirmation_required` 为 hard priority
- 存在 gate 时，不得继续普通 orchestration 叙述
- runtime human gate 当前只允许二元决策：批准当前 action 或保持阻塞

## 非目标

当前设计明确不追求：

- 主动推送到任意客户端
- tmux / app / terminal 的统一注入能力
- 额外 dashboard
- 额外 UI
- 统一 inbox
- 统一 resolver
- 多用户协同审批
- 复杂多选路由

## 结论

这套最小设计的核心是：

- 人机交互先作为 top-top session 的规则层存在
- 不把它当成普通执行 task
- `manifest_review` 和 `runtime_human_gate` 是两类 operator task
- 不依赖 tmux、UI 或额外 bridge
- 依赖现有 snapshot / packet / confirm 脚本即可先跑起来
