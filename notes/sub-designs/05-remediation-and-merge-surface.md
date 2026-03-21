# 子设计 05：修复、路由与 Merge Surface

> 状态：暂定设计记录，未实现。

## 目标

定义 failure type、remediation route、fresh worktree 的触发条件，以及 `Class A/B/C` 如何影响默认路由。

## 失败类型

当前最核心的失败类型包括：

- `implementation defect`
- `evidence deficit`
- `spec ambiguity`
- `plan flaw`
- `tripwire violation`

## 总体修复原则

当前采用：

- 便宜优先
- 但必须尊重污染隔离

两条核心判断：

- 当前问题是否还能在现有语义下修复
- 当前 worktree / provenance 是否已经被污染

## 最小 remediation 路由矩阵

### `implementation defect`

- pre-commit、局部、spec 未变：`follow-up in same session`
- 已有 formal commit，但仍属局部实现问题：`same worktree remediation Ralph task`
- 涉及共享面：`repair` 或 `replay`

### `evidence deficit`

- 默认不先改实现
- 先在当前 worktree 或 sidecar validator 中补证据
- 同一 `spec_version` 下连续两次 `inconclusive` 且仍无清晰证据路径：升级到 `spec resolution`

### `review_failed(local)`

- 默认 `same worktree remediation Ralph task`
- 若问题位于共享面，则按 file class 进入 `repair` 或 `replay`

### `review_failed(structural)`

- 默认进入 `resolution`
- 若暴露的是标准不清，则进入 `spec resolution`
- 若暴露的是 task 边界/依赖问题，则回到 `Plan Review` / `Taskization`

### `spec ambiguity`

- 默认回 `alignment_pending`
- 进入 `spec resolution`

### `plan flaw`

- 若仍可保留当前 task 边界：回到 `alignment_pending`
- 若当前 task 边界、依赖或 merge surface 已失效：`invalidated -> draft`

### `tripwire violation`

- 立即 `invalidated`
- 若 provenance、提交历史或衍生产物已污染：默认 `fresh worktree`
- 仅在 pre-commit 且污染未发生时，才允许在当前 worktree 清理后重来

## Follow-Up 的使用边界

只有在同时满足以下条件时，才适合最轻量的 follow-up：

- criteria 没变
- 不属于共享面问题
- 未触发 rejection / tripwire
- 不存在 provenance 污染
- 不需要用户重新确认
- 问题局部且可验证

## Fresh Worktree 的正式触发条件

默认需要 `fresh worktree` 的情况：

- 已触发 hard invalidation，且当前分支语义已不可信
- 已产生 commit 或衍生产物，且 provenance 被污染
- 当前 task 边界已失效，不再适合继续在原 worktree 上修补
- 需要保留失败路径作为审计证据，同时从干净基线重新开始

## Resolution

`resolution` 不应混合承担完全不同的问题。

至少区分：

- `execution resolution`
- `spec resolution`

如果短期内不增加新 lane，则在 resolution report 中保留：

- `resolution_scope = execution | spec`

## 最小 Report 契约

当前只定义 supervisor 真正需要消费的最小 report 结构。

### Validator Report

最小字段：

- `report_kind = validator`
- `task_id`
- `ralph_task_id`
- `spec_version`
- `outcome`
- `summary`
- `recommended_route`
- `evidence_paths`
- `gates_run`

条件字段：

- `failure_scope`
  - 仅 `review_failed` 时需要
  - 值为 `local | structural`
- `missing_evidence`
  - 仅 `inconclusive` 时需要
- `failed_review_items`
  - 仅 `review_failed` 时需要
- `triggered_rejections`
  - 仅 `invalidated` 时需要

用途：

- 直接驱动 route 选择
- 不承担长篇解释责任
- 长解释默认保留在单独 artifact 中

### Resolution Report

最小字段：

- `report_kind = resolution`
- `task_id`
- `spec_version`
- `resolution_scope`
- `resolution_case_id`
- `attempt_index`
- `outcome`
- `summary`
- `recommended_route`
- `proposed_actions`
- `remaining_blockers`

补充规则：

- 当 `resolution_scope = spec` 时，可以附带 `proposed_spec_changes_path`
- spec 变更建议不直接内嵌在 resolution report 正文中

## Outcome 的消费规则

### `passed`

- 允许进入当前 Ralph task 的完成路径
- 不阻止 formal commit
- 不阻止进入下一个 Ralph task
- 不阻止 merge

### `inconclusive`

- 阻止 formal commit
- 阻止进入下一个 Ralph task
- 阻止 merge
- 默认优先补证据，而不是改实现

### `review_failed`

- 阻止 formal commit
- 阻止进入下一个 Ralph task
- 阻止 merge
- `local` 默认走当前 worktree remediation
- `structural` 默认进入 `resolution`，必要时回 `alignment` 或 `Plan Review`

### `invalidated`

- 立即停止消费当前结果
- 阻止 formal commit
- 阻止进入下一个 Ralph task
- 阻止 merge
- 默认要求重新规划，必要时 fresh worktree

## File Class / Merge Surface

当前 skill 已有：

- `Class A`
- `Class B`
- `Class C`

这一维度不仅影响 merge，也影响风险下限与 remediation route。

### `Class A`

- 默认风险下限为 `medium`
- final write 由 supervisor 负责
- worker 可以给出实现建议或 `supervisor_updates`
- 不应把最终闭环建立在 worker 直接修改 Class A 文件之上

### `Class B`

- 默认风险下限为 `medium`
- 出现 shared conflict 或结构性 review failure 时，优先进入 `semantic replay`
- merge routing 默认比 Class C 更谨慎

### `Class C`

- 不额外抬高默认风险下限
- 默认适用正常 parent-task worktree 闭环
- 默认适用 `follow-up` 或 `same worktree remediation Ralph task`

## 结论

这套子设计的核心是：

- remediation route 不只看 failure type，也看 file class
- `follow-up` 是最便宜路径，但前提严格
- `fresh worktree` 是少数 hard case 的正式路线，不是通用修复工具
- `Class A/B/C` 已经足够承担 merge surface 对控制流的影响
