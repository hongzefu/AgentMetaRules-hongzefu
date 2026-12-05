任务：合并后审查。仓库当前目录；合并前 82cb3a54abd028c523c4c7165b9bc78e8533e5d5，合并后 HEAD=5a00fa1（两个不快进的合并：S1 脚本一支与 S2 规则一支）。只读：`git diff 82cb3a5..5a00fa1`、`git log 82cb3a5..5a00fa1`、`git show 5a00fa1:<路径>`；不运行仓库脚本与测试，不起 codex 进程；可只读查看 ~/.codex/sessions/2026/12/05/ 的真实记录核对字段，可用 codex 的 --help。
两支此前各自审过多轮；此前未送审的只有：S1 最后一轮（取消自动型号回退并给出 next_model、verify --call 不改写 collect 已判的 exit／exited、模板插值里的派发识别），以及 S2 最后四次把规则里的键名、拒绝顺序、判定原因名与脚本对齐的提交。
本轮只查三件事：
(1) 这些未送审的增量是否正确落实，有没有留下「调用方按文档正常使用时输出 CODEX_CALL=PASS 或 CODEX_COLLECT=PASS 而不应采信」的路径。
(2) 两支合在一起后是否一致：AGENTS.md 第 39 条与 CLAUDE.global.md 第 39 条摘录写的子命令、角色矩阵、拒绝原因与顺序、判定行字段与原因名、型号选择（只试一次、不自动回退、next_model）、续审、子代理核验、发送两步，与 scripts/codex_call.py 的实际行为、docs/claude-calls-codex.md 的总表、skills/codex-call/SKILL.md 是否互相矛盾；第 39 条里的链接目标是否都存在。
(3) 合并本身有没有带进计划外的文件或改动（计划见 1205-claude-codex-cli-plan.html 第四节与分配表）。
严重度：只有 (1) 类问题，或规则与脚本的矛盾会让照规则操作的调用方采信不该采信的结果时，才标 blocking；其余标 minor。已写入 docs「已知局限」的事项不要再提。
每条 finding 给出：文件与符号或小节锚点、原文摘录、触发场景、严重度、建议改法。最后一行写：SOL_REVIEW=PASS|FAIL base=82cb3a5 tip=5a00fa1 findings=<n> blocking=<n>（没有 blocking 即写 PASS）
