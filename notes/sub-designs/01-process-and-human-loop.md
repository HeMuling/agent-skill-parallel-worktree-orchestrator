# 子设计 01：流程与人工介入

> 状态：核心流程已实现；本文记录当前落地与交互取舍。

## 目标

定义这套设计的总控流程，以及用户默认只在什么时刻参与。

## 当前实现对照

已经落地：

- `Plan Review -> Criteria Alignment -> Taskization Draft -> Taskization Commit -> Execution & Validation` 已经是 runtime 中的 first-class stage machine。
- `关口 A` 已落地为 frozen spec confirmation gate；未确认前 supervisor 不会派 execution prompt。
- `关口 B` 已落地为 direction-change confirmation gate；`invalidated`、`reopen_draft`、`reopen_taskization`、`require_fresh_worktree` 等路径会先产出确认包，再等待用户放行。

当前交互面：

- 用户确认仍然通过 repo-local `confirm_task_spec.py` / `confirm_direction_change.py` 完成。
- top-top session 的最小 operator protocol 已由 `06` 补充。
- 当前设计接受“无额外 UI / bridge”的最小规则层方案，而不是把 conversation-native reply bridge 作为当前阶段前置条件。

## 四段流程

当前设计把 `plan -> task -> execution` 重构为四段：

1. `Plan Review`
2. `Criteria Alignment`
3. `Taskization`
4. `Execution & Validation`

基本原则：

- 先审查计划，再对齐标准，再任务化，最后执行验证。
- 这四段是顺序关系，不是自由跳选。
- 不是每一段都要复杂展开，风险低时可走轻量路径。

## 每段的职责

### 1. Plan Review

目标是审查 plan 本身，而不是立刻生成 task。

关注点：

- 目标是否清楚
- 是否有隐藏假设
- 是否有漏洞、shortcut、spec gaming 风险
- 是否有不可验证要求
- 是否缺少边界、非目标、依赖或风险说明

输出更偏向 review artifact，而不是执行 spec。

### 2. Criteria Alignment

目标是和用户对齐“什么才算对”，不是只讨论“怎么做”。

这一阶段关注：

- `acceptance_criteria`
- `rejection_criteria`
- `review_checklist`
- `evidence_required`
- `risk_level`
- `non_goals`
- `assumptions`
- `remediation_policy`

### 3. Taskization

目标是把已经对齐的可执行工作转成 parent task 和 Ralph task。

原则：

- 不能在 taskization 阶段偷偷改写已经冻结的标准
- task 不只是“做什么”，还要保留“在什么约束下做、如何验证”

### 4. Execution & Validation

目标不是单纯运行 gate，而是完成三层判断：

- `gates`
- `criteria check`
- `review pass`

只有这些都通过，结果才能进入正式消费路径。

## 两层策略

当前设计把系统明确分成两层：

- `control plane policy`
- `local planning policy`

### Control Plane Policy

这层规则应尽量写死，并由代码和 schema 强制执行。

它负责：

- 四段流程的大框架
- `spec 未 frozen 不执行`
- outcome 对 commit / next Ralph / merge 的阻断
- 状态机和路由底线
- 继承规则
- 风险等级需要用户确认
- `invalidated` 是 hard stop

### Local Planning Policy

这层尽量留给 AI 在约束内自主决定。

它负责：

- review 的局部展开顺序
- criteria 的具体措辞
- taskization 的局部切分
- 是否值得拉起 sidecar reviewer
- advisory review item 的具体内容
- `inconclusive` 时先补什么证据
- `review_failed(local)` 时先补什么局部缺陷

一句话原则：

- 边界、状态、升级条件写死
- 局部策略、拆分细节、表达方式交给 AI

## Human-In-The-Loop

当前设计默认只保留两个固定关口，不把用户参与分散到大量中间步骤。

### 关口 A：Frozen Spec 首次确认

用户在每个 parent task 的 frozen spec 首次形成前参与一次。

确认内容：

- 目标理解是否正确
- `acceptance_criteria`
- `rejection_criteria`
- `risk_level`
- `non_goals`
- 必要时的 `assumptions`

这里不要求用户逐个确认 Ralph task，也不要求阅读完整 review 过程。

### 关口 B：Hard Stop 或方向改变

当自动控制流无法安全继续、需要改变方向或承担新风险时，用户再次参与。

典型触发：

- `invalidated`
- `tripwire violation`
- 无法在现有信息下解决的 `spec ambiguity`
- 导致 task 边界重划的 `plan flaw`
- 需要 `fresh worktree` 且意味着明显返工或路线改变

## 默认不打扰用户的情况

以下情况默认由 AI 自主处理：

- 普通 `implementation defect`
- 普通 `inconclusive`，只要证据路径清楚
- `review_failed(local)`，只要 spec 没变
- 轻量 remediation Ralph task
- sidecar reviewer 的启动与否
- advisory review item 的处理
- prompt / role / task 切分细节

## 当前结论

这套设计里，用户默认只在两个时刻参与：

- frozen spec 首次确认
- hard stop / 方向改变

除此之外，控制平面负责守边界，AI 负责在边界内自主规划。
