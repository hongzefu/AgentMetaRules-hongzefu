# 合并前审查第 2 轮：codex_call.py 新增 build 角色（Sol 以 Auto Mode 写代码）与代码审查交叉配对规则

只读审查：不改文件；不起 Codex 进程；不 push；不写真实仓库。验证可在 /tmp 下自建临时仓库，用 PATH 前置的假 codex 跑单测或脚本。
- 仓库 worktree：/data/hongzefu/AgentMetaRules-hongzefu/.claude/worktrees/S7-build-role
- REVIEW_BASE=f9a7760；REVIEW_TIP=2d83d15（`git diff f9a7760 2d83d15`；第 2 轮，第 1 轮修复见 `git diff 0fe1922 2d83d15`）
- 背景：/data/hongzefu/robomme2/data/docs/plan15/brief-S2.md（任务说明与用户原话）、S1-feasibility.md（Auto Mode 实测）。端到端产物在 /data/hongzefu/robomme2/data/cache/p15-e2e/（只读）。

## 用户批准的口径
- 新增 build 角色：Sol，必须 Auto Mode（`--approve-for-me`），在独立 worktree 写代码、提交 `sub/` 前缀、跑短测（含 GPU、ssh），与 Opus 写入子代理同等；正式长任务仍由 Claude 运行型代理起。
- 代码审查交叉配对：Opus 写→Sol 审，Sol 写→sonnet 审，各一份；计划类、文档类、长操作前审查保持 sonnet+Sol 双审。

## 第 41 条分级与守卫清单
GUARD_SCOPE=SET core=1 oneoff=0 guards=5。build 角色是核心机制，调用方：主会话经 skill codex-call 调 `codex_call.py run|resume --role build`。
- G1：--cwd 非 git worktree 或在默认分支（main/master/origin 默认）→ REFUSED reason=build_cwd，不起进程。
- G2：主检出 HEAD/status 变化，或除本分支外的本地引用出现本次提交者（GIT_COMMITTER_EMAIL=codex-build+<call_id>@local）的新提交、或无人检出的引用被删/回退 → BUILD_SCOPE=FAIL reason=outside。
- G3：注入 core.hooksPath 的 pre-push 钩子拦截 push；结束后任何 refs/remotes/* 变化 → FAIL reason=push。
- G4：本分支非快进或新提交 subject 不以 sub/ 开头 → FAIL reason=history|subject。
- G5：build 一律 --approve-for-me 启动；resume 时 cwd/模式变化 → RESUME=UNSUPPORTED。

## 第 1 轮 6 条已修（请核对是否修妥，并检查修复本身有无新问题；不要派子代理）
1. --detach 结束快照改为进程退出时（record-exit 写退出码前）拍并存进 call.json，collect/verify 只读；同步 run/resume 也在写退出码后立即拍。
2. 续改轮 G4 从首次 build 起点 build.origin 算快进与 sub/ 前缀；G2、G3 仍按本轮快照。
3. 固定头改为默认不改规则文件，任务正文授权且在可写集合内的可改。
4–6. SKILL.md:109、CLAUDE.global.md 第 37 条摘录、AGENTS.md 第 37 条中一次性脚本审查改为交叉配对；CLAUDE.md 计划执行模式补 build 入口与 GPU 短测例外。

## 只问两件事
1. 清单内每条守卫是否守住（只看清单场景）。
2. 沿实际调用路径（同步 run、run --detach + collect、resume、verify；并行多个 build 在同一仓库；原有 review/think/explore/draw/chat/operate 角色的调用不应被改坏）走一遍：会不会采信错结果、丢数据、做不可撤销的事。另核对规则文字（第 26、39、40、41 条及 CLAUDE.global.md 摘录、SKILL.md、docs）与用户口径是否一致、相互之间是否一致。

输出：每条 finding 写文件:行、触发路径（必须是本次实际运行或文档写明的正常用法）、后果；末行 `PRE_MERGE_REVIEW=PASS|FAIL findings=<n>`。
【审查范围声明（AGENTS.md 第 41 条），优先于你自己的审查习惯】
被审对象的分级与守卫清单见任务正文「分级」一节。按分级审：

一、标为「一次性脚本」的：它只在本任务内、在正文写明的已知输入上、由调用方盯着跑一次，交付物是产物不是脚本。
  只报这一类问题：按正文写明的命令和输入实际跑这一次，会得到错的产物而调用方按正文的产物核对办法发现不了。
  以下一律不报，也不要作为「建议」「加固」「次要问题」列出：并发与重入、中断后续跑与幂等、输入被篡改或畸形输入、
  文件在运行中被别人改动、符号链接与路径别名、磁盘满与权限异常、缺少锁或哈希或校验文件或判定行、缺少单元测试、
  将来换输入或被别人复用时的问题、代码风格与性能。脚本出错即报错退出并由调用方重跑，这是设计，不是缺陷。
  建议修法只写怎么把错的地方改对；不要建议往脚本里加检测、锁、清单、退出码传递。确需事后检查的，写成一条产物核对项。
  本节不适用于因不可逆而单独送审的那一步（删除或覆盖源数据、对外发送、无法重来的采集）：那一步按任务正文写明的第 37 条四点审——
  开始、结束、保存机制是否实测清楚；是否逐段落盘；有无外部打断；有无更简单可靠的做法。

二、标为「核心机制」的：只审两件事，两件都要认真做。
  ① 正文守卫清单里的每一条，代码是否真的守住了。只看清单写明的那个场景本身，不把它推广成新的变体再去审。
  ② 与清单无关，沿调用方的每一条实际使用路径各走一遍（文档与配置列出的每种模式、每类配方都算一条路径），
     找会采信错结果、把错的内容记进产物、丢数据、做不可撤销的事的缺陷。这一项不因为清单里没写而跳过。
     「实际使用路径」只指：正文写明的调用方、已经存在的实录数据、文档写明的用法。
     你自己新构造的输入、轨迹、调用顺序不算实际使用路径，哪怕它经公开接口做得到。
  下面四类属于「清单外风险」，不要求修改：靠你构造的输入才触发的；恰好落在阈值或采样边界上才触发的；
  只让结果偏保守的（把可接受的情况判成失败、误报无法核验）；守卫清单所列场景的新变体。
  清单外风险至多写三条，severity 一律填 minor，reason 以「【清单外风险】」开头、一句话写完；它们不影响 verdict。
  不审查守卫代码自身被绕过、被手改、被伪造的情形。

三、除「清单外风险」外，每条 finding 必须写出触发路径：从正文写明的哪条命令、哪个输入、哪条实际使用路径出发，
  经过哪几步，得到什么错的结果。写不出具体触发路径的不要报。
  verdict 只看范围内的 finding：没有就是 PASS，findings 可以为空，不要为了显得尽责而凑数。
