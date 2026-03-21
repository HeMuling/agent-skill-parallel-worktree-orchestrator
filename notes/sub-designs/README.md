# 子设计索引

> 状态说明
>
> 这些文档是从先前的单体暂定设计草稿中按主题拆分出的子设计。
> 它们仍然是暂定设计记录，不是正式规范，也不代表当前仓库已经实现。

## 设计拆分

1. [01-流程与人工介入](/Users/hemuling/.codex/skills/agent-skill-parallel-worktree-orchestrator/notes/sub-designs/01-process-and-human-loop.md)
   关注四段流程、control plane policy / local planning policy、以及 human-in-the-loop 的两个固定关口。

2. [02-风险、标准与验证](/Users/hemuling/.codex/skills/agent-skill-parallel-worktree-orchestrator/notes/sub-designs/02-risk-criteria-and-validation.md)
   关注风险等级、criteria 体系、mandatory / advisory 划分，以及 validator outcome。

3. [03-Spec、Schema 与状态](/Users/hemuling/.codex/skills/agent-skill-parallel-worktree-orchestrator/notes/sub-designs/03-spec-schema-and-state.md)
   关注 frozen spec 的权威载体、字段分层、继承规则、spec lifecycle 与 execution lifecycle。

4. [04-Agent、角色与上下文](/Users/hemuling/.codex/skills/agent-skill-parallel-worktree-orchestrator/notes/sub-designs/04-agents-roles-and-context.md)
   关注专业角色、功能型 subagent、session lane、role files，以及 token 使用原则。

5. [05-修复、路由与 Merge Surface](/Users/hemuling/.codex/skills/agent-skill-parallel-worktree-orchestrator/notes/sub-designs/05-remediation-and-merge-surface.md)
   关注 failure type、remediation route、fresh worktree、以及 `Class A/B/C` 对默认路由的影响。

## 使用方式

- 如果要讨论流程总控，从 `01` 开始。
- 如果要讨论“什么算通过/失败”，看 `02`。
- 如果要落 schema 和 runtime state，优先看 `03`。
- 如果要设计 AI 协作和 token 策略，优先看 `04`。
- 如果要落 repair / replay / resolution / fresh worktree 规则，优先看 `05`。
