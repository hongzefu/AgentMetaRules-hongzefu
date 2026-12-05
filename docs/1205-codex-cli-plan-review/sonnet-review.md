审查对象：1205-claude-codex-cli-plan.html @ 27e45ec（只读，未跑任何脚本）。共 8 条 finding，其中 3 条 blocking。

**F1（blocking）第 26 条模型白名单没列入修订，与计划自身冲突**
- 原文 A（计划 1.5 与第四节）：第 26 条只改「操作电脑」一项为「默认 opus 或 Sol」；3.1 / 3.2 让 Claude 主会话自动调用 Sol（review）、Astra（think / chat / draw）、Luna（explore）。
- 原文 B（`AGENTS.md` 第 26 条，行 395 附近，以及 `CLAUDE.global.md` 角色表）：「Claude Code 除画图外不派 Fable／Astra 或白名单外模型」；操作电脑一项「opus 或更高……按当前白名单落地即为 opus」。
- 为什么不能同时成立：不改这句，第 38 条的 Sol 审查、Astra 的 think / chat、Luna 的 explore 都违反第 26 条。K9 的「Sol」也与「白名单落地即 opus」冲突。第四节、1.5、1.6 和 S2 的验收都没列这一处。
- 最小改法：第四节、1.5、1.6 增加一条「第 26 条『不派 Fable／Astra 或白名单外模型』加例外：经第 38 条的 Codex CLI 调用 Sol / Astra / Luna，不属于 Claude Agent 子代理派发」。同时把「白名单落地即 opus」那句一并改。

**F2（blocking）K9 要求 Sol 操作电脑，但角色表里没有对应角色，沙箱也对不上**
- 原文 A（K9 与 3.2）：「用户点名交给 Codex 时用 Sol」。
- 原文 B（3.1 / 1.1）：Sol 只有 `review` 一个角色，沙箱 `read-only`；`--role` 只有 review、draw、think、explore，draw 是 Astra。
- 为什么不能同时成立：「Sol 操作电脑 / 发邮件」没有角色可用。用 review 就受 read-only 限制，与 K7「不加额外限制」、第一部分黄框 1 的论证（审查只读是第 26 条既有规定）冲突。操作电脑不是审查。照此实施时脚本无法发出这类调用。
- 最小改法：在 3.1 / 1.1 增加第六个角色（例如 `operate`：Sol、强度 medium 起、沙箱沿用 config.toml、仅用户点名时），或明确写「Sol 操作电脑经 tui 方式，沙箱沿用 config」。同步改验收表的「五个角色」。

**F3（blocking）阶段 A 的判定行要由还没写出来的脚本产生，闸门时点倒置**
- 原文 A（闸门总表）：「阶段 A 三项补验｜B 之前｜`CODEX_CALL=PASS role=draw …`、`LONG_REVIEW`、`CODEX_TUI=PASS …`」。步骤表 A 在 B 之前，A 也是主会话自做。
- 原文 B（1.1 与步骤 B）：`CODEX_CALL=` 由 `codex_call.py verify` 打印，而脚本在 B（S1）才写。「五角色实跑」要等「S1 合入后」。另外 `LONG_REVIEW`、`SANDBOX_PROBE`、`SKILL_LIVE` 没有任何产生者（1.1 的四个子命令都不打印）。`CODEX_TUI` 在 `collect` 里也没写明由谁打印。
- 为什么不能同时成立：A 在脚本存在之前无法产出这些判定行。验收表里的 `SANDBOX_PROBE`、`CODEX_TUI` 也没有实现主体。
- 最小改法：把 A 改为手工核对会话记录并手写判定行（或把 A 挪到 S1 合入之后），并在 1.1 注明 `SANDBOX_PROBE`、`CODEX_TUI`、`LONG_REVIEW` 的产生者，或写明由主会话人工填写。

**F4（非 blocking）提示词头第 4 条加了限制，与「只重申、不另加条件」「不给 Codex 任何额外限制」不一致**
- 原文 A（黄框 2）：「提示词头只重申、不另加条件」；K7「电脑控制与浏览器保留；不给 Codex 任何额外限制」。
- 原文 B（1.2 第 4 条）：「本任务不需要操作电脑、浏览器点按或对外发送……确有需要时只起草……不执行」。
- 理由：这实际是对 Codex 电脑控制 / 浏览器的行为限制，不只是重申第 30 条，范围也大于第 30 条（浏览器点按并不都属对外发送）。第 3 条（只派 Luna）才是 K2 本身的内容。
- 最小改法：第 4 条只保留「对外发送先写终稿给用户确认，见第 30 条」；操作电脑与浏览器那半句改写成「默认不由你操作，任务正文写明才做」，并在黄框里如实说明这是 K10 的「默认不派」落到提示词里。

**F5（非 blocking）chat 角色在多处定义不一致**
- 原文 A（3.1）：chat 沙箱「沿用 config.toml」，由用户直接对话。
- 原文 B（1.1 / 1.2）：`--role {review,draw,think,explore}` 不含 chat；tui 参数「同上」，却没说 tui 对 review / think / explore 怎么设沙箱、effort、approval；提示词头写「一次性子任务……用简体中文交回」，对用户对话的 chat 不适用。
- 理由：验收表写「五个角色……`CODEX_CALL=PASS role=<r>`」，但 chat 只走 tui，对应判定行是 `CODEX_TUI`，两者对不上。tui 是「给用户看的运行（默认）」，却没有给它拼 `-s` 与 `-c model_reasoning_effort=` 的规则，R3「强度低于 medium 不启动」在 tui 路径上也没有落点。
- 最小改法：在 1.1 写明 tui 拼接 `-m`、`-c model_reasoning_effort`、`-s`（chat 例外）的规则；chat 的提示词头另给一个精简版；验收表把 chat 单列。

**F6（非 blocking）Luna 的强度允许范围不一致**
- 原文 A（3.1）：explore 强度「high」，Luna 子代理「high」。
- 原文 B（K3 / R3 / 1.1）：「推理强度不低于 medium」，`run` 有可选 `--effort`。
- 理由：第 26 条规定 Luna 固定 high。脚本接受 `explore --effort medium` 时，3.1 与第 26 条都被违反；`verify` 的子代理判据（必须 high）只覆盖子代理，不覆盖 explore 父进程。
- 最小改法：1.1 写明 explore 的 `--effort` 只允许 `high`。

**F7（非 blocking）第 38 条要点与改动范围的小处不一致**
- 原文 A（第七节）：「一个只管 `AGENTS.md` 与 `CLAUDE.global.md`」。
- 原文 B（S2 可写集合、第四节）：S2 还写 `CLAUDE.md`（「操作电脑」一项、第四节明列）。
- 另：第 27 条要求的「交接顺序与状态机登记」五项（交接前清单、长尾、上游依赖、下游、任务 id）第八节只有两句；第 2 条子代理分配表要求的「共享文件归属裁决」列也没有。runbook 里稿件仓库用裸 `python scripts/rules.py fix`，验收表却写 `rules.py check`，runbook 没有 check 一步。
- 最小改法：第七节补上 `CLAUDE.md`；第八节补全五项（可写「无」）；分配表加共享文件归属一行（`AGENTS.md` 仅 S2 写）；runbook 末尾补 `python scripts/rules.py check`。

**F8（非 blocking）第 25 条清单与第 30 条口径需补一句**
- 原文 A（1.5 / 1.6）：「第 25 条全局摘录的条号清单加 38」。
- 实测：清单在 `AGENTS.md`（行 378 附近「第 1、3、……、37 条与」）和 `CLAUDE.global.md` 文首（行 12）两处，计划只提了「两处一致」，没点名第 25 条所在行。第 30 条「用电脑控制发送需用户授权」与 K10 / 3.2「用户点名交给 Codex 时用 Sol」的组合，没有写明「点名操作电脑」不等于「同意发送」（第 30 条逐次确认终稿）。
- 最小改法：第四节明写两处行号锚点（用「第 25 条『全局配置也是回流目标』一项」与 `CLAUDE.global.md` 文首清单做语义锚点，不写行号）；3.2 / 1.5 在「用户点名交给 Codex」处补「对外发送仍按第 30 条逐次确认终稿」。

其余各项（K1–K10 与第一部分口径、3.1 与 1.1 的沙箱对应、第五节判定行字段、runbook 命令能否跑通、`sync_rules.py` 的 `SYNC_SUMMARY` 输出）核对后未发现冲突；稿件仓库 `rules.py` 支持 start / fix / check / apply。

PLAN_CONSISTENCY_REVIEW=FAIL base=27e45ec findings=8 blocking=3