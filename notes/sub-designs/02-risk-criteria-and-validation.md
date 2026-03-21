# 子设计 02：风险、标准与验证

> 状态：核心 contract 已实现；本文记录当前落地与设计取舍。

## 目标

定义风险等级、criteria 体系、validator outcome，以及哪些规则应作为通过/失败的核心判断依据。

## 当前实现对照

已经落地：

- `risk_level / tripwire_sensitive / assessment_confidence / risk_drivers / required_controls` 已经进入 frozen task spec。
- 风险等级已经驱动流程负载：
  - `low`: 单 `plan-reviewer`，较轻 validator 维度
  - `medium`: `plan-reviewer + targeted-sidecar`，要求独立 validation
  - `high`: `plan-reviewer + red-team reviewer`，validator 覆盖全部 review dimensions
- supervisor 在消费 `plan_review` 和 `validator` report 前，已经会检查这些风险派生出的必需 coverage。

当前设计取舍：

- “独立 reviewer” 目前保持为 contract / prompt 级要求，不新增独立 runtime lane。
- 风险强度通过 required coverage、supporting roles 和 validator contract 体现，而不是通过新增 session 类型体现。

## 风险等级

当前采用轻量风险结构：

- `risk_level`: `low | medium | high`
- `tripwire_sensitive`: `true | false`
- `assessment_confidence`: `low | medium | high`
- `risk_drivers`: 最多 3 条
- `required_controls`: 最多 3 条

原则：

- 风险等级先由 agent 评估
- 必须给出判断依据
- 风险等级需要用户确认
- 用户未确认前，默认按更保守路径执行

## 风险分层

### `low`

- 目标清楚
- 影响局部
- 可逆
- gate 明确
- 不易出现 shortcut / spec gaming

### `medium`

- 存在一定歧义或隐藏前提
- 有共享影响但 blast radius 有限
- 证据要求不只是一条测试结果
- 存在若干关键失败模式

### `high`

- 用户意图容易被误解
- 边界敏感
- rollback 成本高或失败不易观察
- 结果容易“形式完成、实质偏离”
- 对共享面、评估有效性或后续任务影响大

## 风险等级与流程负载

### `low`

- `Plan Review`：单 reviewer
- `Criteria Alignment`：短 decision packet
- `Execution & Validation`：基础 worker + validator

### `medium`

- `Plan Review`：主 reviewer + 1 个定向 sidecar
- `Criteria Alignment`：用户确认后冻结
- `Execution & Validation`：增加独立 validation 视角

### `high`

- `Plan Review`：主 reviewer + red-team reviewer
- `Criteria Alignment`：必须显式用户确认
- `Taskization`：只在 criteria 冻结后进入
- `Execution & Validation`：独立 validator，必要时加独立 reviewer

## Criteria 体系

当前设计同时使用：

- `acceptance_criteria`
- `rejection_criteria`
- `review_checklist`
- `evidence_required`
- `non_goals`
- `assumptions`
- `remediation_policy`

职责边界：

- `acceptance_criteria`：正向通过条件
- `rejection_criteria`：硬性红线
- `review_checklist`：必须检查的风险点
- `evidence_required`：用于支撑 pass/fail 的证据
- `non_goals`：明确不追求什么
- `assumptions`：标准成立依赖的前提
- `remediation_policy`：默认补救方式

## Mandatory / Advisory

### 固定为 Mandatory / Hard Stop 的

- `acceptance_criteria`：默认全部 mandatory
- `rejection_criteria`：默认全部 hard stop
- `evidence_required`：默认全部 mandatory

### 允许 Mixed 的

- `review_checklist`

当前设计只允许 checklist item 级别的轻量标记：

- `required`
- `advisory`

不建议把 `evidence_required` 大量做成 advisory，因为那会削弱 validator 的判定基础。

## Validator Outcome

当前采用四级结果：

- `passed`
- `inconclusive`
- `review_failed`
- `invalidated`

### `passed`

- acceptance 通过
- mandatory evidence 齐备
- required review item 通过
- 未触发 rejection / tripwire

### `inconclusive`

- 当前证据不足以判断通过
- 不能因为“看起来差不多”而放行

### `review_failed`

- required review item 未通过
- 但尚未达到 hard invalidation

### `invalidated`

- rejection 或 tripwire 已触发
- 当前结果不应继续作为有效结果消费

## Validator Outcome 的消费规则

### `passed`

- 允许当前 Ralph task formal commit
- 允许进入下一个 Ralph task
- 若父级条件也满足，则允许进入 `ready_to_merge`

### `inconclusive`

- 不允许 formal commit
- 不允许进入下一个 Ralph task
- 不允许进入 merge
- 默认进入补证据路径

### `review_failed`

- 不允许 formal commit
- 不允许进入下一个 Ralph task
- 不允许进入 merge
- 必须先 remediation，再重新验证

### `invalidated`

- 是 hard stop
- 当前结果不得继续消费
- 不允许 formal commit
- 不允许进入下一个 Ralph task
- 不允许进入 merge

补充规则：

- 只要 outcome 不是 `passed`，supervisor 就不能把该轮结果消费为完成态
- merge 前还要求当前被消费结果的 `spec_version` 一致

## Review 维度

当前使用更通用的 review 维度，而不是为单个案例特化：

- `objective validity`
- `boundary integrity`
- `evidence quality`
- `robustness`
- `integration safety`
- `operational fitness`

## 当前结论

这套子设计的核心是：

- 风险等级决定 review 强度
- `acceptance / rejection / evidence` 决定结果边界
- validator 使用四级结果，而不是简单 pass/fail
- `review_checklist` 是唯一允许混合 `required/advisory` 的部分
