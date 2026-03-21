# 子设计索引

> 状态说明
>
> 这些文档是从先前的单体暂定设计草稿中按主题拆分出的子设计。
> 它们仍然是暂定设计记录，不是正式规范，也不代表当前仓库已经实现。

## 设计拆分

1. [01-流程与人工介入](./01-process-and-human-loop.md)
   关注四段流程、control plane policy / local planning policy、以及 human-in-the-loop 的两个固定关口。

2. [02-风险、标准与验证](./02-risk-criteria-and-validation.md)
   关注风险等级、criteria 体系、mandatory / advisory 划分，以及 validator outcome。

3. [03-Spec、Schema 与状态](./03-spec-schema-and-state.md)
   关注 frozen spec 的权威载体、字段分层、继承规则、spec lifecycle 与 execution lifecycle。

4. [04-Agent、角色与上下文](./04-agents-roles-and-context.md)
   关注专业角色、功能型 subagent、session lane、role files，以及 token 使用原则。

5. [05-修复、路由与 Merge Surface](./05-remediation-and-merge-surface.md)
   关注 failure type、remediation route、fresh worktree、以及 `Class A/B/C` 对默认路由的影响。

6. [06-Top-Top Session 的最小人机交互规则层](./06-user-notification-and-decision-inbox.md)
   关注长期存在的 user-facing 顶层 session，如何在不引入额外 UI / adapter 的前提下，先把 `manifest_review` 与 runtime human gate 作为 operator protocol 落到 skill 规则里。

## 使用方式

- 如果要讨论流程总控，从 `01` 开始。
- 如果要讨论“什么算通过/失败”，看 `02`。
- 如果要落 schema 和 runtime state，优先看 `03`。
- 如果要设计 AI 协作和 token 策略，优先看 `04`。
- 如果要落 repair / replay / resolution / fresh worktree 规则，优先看 `05`。
- 如果要设计 top-top session 的最小人机交互规则、参数确认与 human gate 检查顺序，优先看 `06`。

## 当前状态速览

- `01`：核心流程已实现；top-top session 的最小人机协作规则已由 `06` 补充，但仍未引入额外 UI / bridge。
- `02`：核心 risk / criteria / validator contract 已实现；独立 reviewer 当前仍主要体现为 prompt / contract 级约束。
- `03`：大部分已实现；当前采用 `taskization_commit -> freeze_spec` 的简化路径，没有单独 manifest commit artifact。
- `04`：核心 role contract 已实现；supporting roles 当前仍以 prompt bundle 形式生效，而不是额外 runtime lane。
- `05`：核心已实现；本地 remediation 已有 first-class runtime artifact，`Class A auto_resolve_doc` 也已具备“已对齐 overlap 允许 merge”闭环。
- `06`：规则层与最小 runtime gate 已落地；`manifest_review` 现已具备 repo-local packet / confirm / snapshot 汇总，但仍不包含额外通知基础设施。
