复审对象：1205-claude-codex-cli-plan.html @ 8fd33ff，对照第一版 27e45ec 与两份审查。两份审查合计 30 条，基本都已进正文：Sol 1–22 和 sonnet F1–F8 在 3.3、1.1、1.2、R1–R8、闸门表里都有对应改写。以下是修订后仍留的矛盾和漏改，共 10 条，3 条 blocking。

**F1（blocking）draw 的写入目录与 1.1 命令对不上**
- 原文 A（3.1 角色表 draw 行与 3.2）：「workspace-write，工作目录为本次输出目录」；「Codex 不直接改仓库文件」。
- 原文 B（1.1 run）：`codex exec ... -C D ...`，其中 D 是 `--cwd D`，由调用方给；`tui` 同样 `-C D`。没有任何一处写 draw 的 `-C` 改用 `<out>/<编号>/`。
- 理由：照 1.1 实施，draw 的可写根是调用方的 cwd（通常是仓库），与 3.2 和风险登记「输出目录由脚本新建」冲突。这是第 35 条边界，也是 Sol 15 要求落实的点。
- 最小改法：1.1 写明 draw 的 `-C` 固定为 `<out>/<编号>/`，`--cwd` 仅对其他角色生效；review、think、explore 的只读沙箱继续用 `--cwd`。

**F2（blocking）Luna「看屏」与第 26 条「操作电脑」句互斥**
- 原文 A（D4、K11 落地、1.2 SUBAGENT_LINE）：Luna、haiku「用电脑或浏览器时只看和识别」。
- 原文 B（1.6 对第 26 条的改写）：操作电脑一项「不用 haiku、sonnet、Fable、Astra、Luna」。现行第 26 条（2026-11-28 子项）把「看屏、点击、输入」都算操作电脑。
- 理由：S2 要把两句同时写进 AGENTS.md，两句不能同时成立：一句允许 Luna 和 haiku 看屏，一句禁止 Luna 和 haiku 参与操作电脑，包括看屏。
- 最小改法：1.6 的第 26 条改写里，操作电脑一项加例外「第 26 条探索项的 haiku／Luna 只看和识别、不点不输入，不属操作电脑代理」。同时把这句列进第四节。

**F3（blocking）验收行的覆盖范围前后不一，且规则同步行的时点倒置**
- 原文 A（闸门总表）：上线验收「第五节第2–10行」；步骤 D：「第五节第2–8行的实跑……第五节后两行」。
- 原文 B（第五节第 11 行）：规则同步写「稿件仓库 `python scripts/rules.py check`……两处标记块输出里都有『38.』」；步骤 E 才执行稿件仓库的 `rules.py fix`。
- 理由：
  - D 写的「2–8 行加后两行」会漏掉第 9 行（Luna 不写、可递归）和第 10 行（TUI_ATTACHED），与闸门表的「2–10」不一致。
  - 第 11 行的稿件仓库部分要在 E 的 fix 之后才能出判定，D 阶段出不来，所以也不能放进闸门表的「2–10」之外的 D 里。
- 最小改法：D 改为「第 2–10 行；apply；安装 skill；第 11 行的 `sync_rules.py check --repo global-claude` 部分和第 12 行」。第 11 行稿件仓库部分挪到 E，闸门表同步改。

**F4（非 blocking）D3「每次审查都加 Sol」在闸门和判定行里没有落点**
- 原文 A（D3、3.2）：「每一次审查都是 sonnet 加 Sol」；「`SOL_REVIEW=SKIPPED reason=<原因>`」。
- 原文 B（闸门总表）：「开工前计划审查｜PLAN_CONSISTENCY_REVIEW=PASS」，没有 Sol，也没有任何 SOL_REVIEW 行；七里只写了合并前审查是 sonnet 加 Sol。
- 理由：
  - SOL_REVIEW 只出现一次，只定义了 SKIPPED 形态，PASS 形态和字段没定义；产生者也没写（应为主会话手写，因为审查结论由主会话核实后签发）。
  - 开工前审查按 D3 也需要 Sol，闸门和步骤都没排。
  - 本次开工前复审按 D3 也应有 Sol，调用方需另行安排。
- 最小改法：3.2 补 `SOL_REVIEW=PASS|FAIL|SKIPPED reason= findings=`，注明由主会话手写；闸门表的开工前审查和 S1／S2 合并前审查各写明「sonnet 加 Sol」。

**F5（非 blocking）3.4 的旧写法与 K11、验收第 8 行冲突**
- 原文 A（3.4）：「我不经 Claude 子代理中转调用 Codex」。
- 原文 B（K11 落地与第五节第 8 行）：Claude 子代理可经脚本的 explore 角色调用 Luna；第 8 行「派一个 Claude sonnet 子代理，让它自己用脚本起一次 explore」。
- 理由：同一份计划里，一处说不经子代理调用，另一处要求子代理调用并以此验收。
- 最小改法：3.4 改为「Sol／Astra 的并行由我起；子代理只可经脚本调用 explore（K11）」。

**F6（非 blocking）第四节改动表与 1.6／1.7 的改动范围不一致（S2 写集合内容）**
- 原文 A（第四节）：AGENTS.md「第 26 条三处」；CLAUDE.md「导言……；Agent 节『操作电脑』一句同步」；CLAUDE.global.md「角色表『操作电脑』一行、第 37 条摘录同步」。
- 原文 B（1.6、1.7）：第 26 条另有 K11 探索项、审查项、递归派发句、白名单句；CLAUDE.md 另有 K11 递归派发句、「同一 finding 不重复并发反驳」、合并前审查加 Sol；CLAUDE.global.md 另有探索一行放开说明与审查一行改写。
- 理由：表和 1.6／1.7 的条目数对不上。S2 的合并前审查按哪一份核对不明确，容易漏改或误判越界。
- 最小改法：以 1.6／1.7 为准重写第四节三行，保持逐项一致。

**F7（非 blocking）续审验收的参数与 3.3、1.1 矛盾**
- 原文 A（第五节第 7 行）：「首轮 medium，续接显式传 high 与只读……两轮分别 effort=medium、effort=high」。
- 原文 B（3.3 续审、1.1 resume）：续接时重新传模型、强度、审批和只读，「任一项与首轮不符就不用续接」；`resume` 的命令行没有 `--effort`，用的是 call.json 里的 E。
- 理由：第 7 行的验收预期两轮强度不同，而 3.3 规定不符就不用续接；`resume` 也没有传入不同强度的入口，验收做不出来。
- 最小改法：给 `resume` 加仅供验收的 `--effort`，或把第 7 行改为两轮同为 `high`，另用 scratchpad 的原生命令单独实测「续接不继承」。

**F8（非 blocking）--detach 与归档脱敏没有验收和实现者**
- 原文 A（1.1 run --detach；D8 与 3.3 归档）：「`--detach` 时……末行 EXIT_CODE=」；「敏感信息删去并注明『已略』」。
- 原文 B（第五节与 1.1）：没有任何一行验收 `--detach` 的自然完成和异常退出；脱敏由谁、如何执行没有写，1.1 和 1.5 都没有对应步骤，验收也无。
- 理由：这是 Sol 19、Sol 20 要求的落实点，现在只在处置表里写了成立，没有实现和验证。
- 最小改法：第五节加一行 `run --detach` 的自然完成与提前退出各一次，判定 `EXIT_CODE=` 与 collect。1.5 skill 写脱敏由主会话归档前手动执行，并在 D8 注明无脚本。

**F9（非 blocking）判定行字段不一致**
- 原文 A（第五节第 6 行、第 3 行）：`CODEX_COLLECT=PASS call= turn= extra_turns=`；`...external_tools=<…>`。
- 原文 B（1.1 collect、verify）：collect 只写了 `CODEX_COLLECT=FAIL reason=exited`，没有 PASS 形态；verify 的字段名写作 `sub_external_tools=`，也没提 subagents、depth、sub_bad 字段。
- 理由：S1 的单测和 S2 的规则摘录没有统一字段清单可依。
- 最小改法：1.1 补一行字段总表，写明 CODEX_COLLECT PASS 的字段，并把 `sub_external_tools` 与 `external_tools` 统一。

**F10（非 blocking）发送任务没有可执行的角色路径**
- 原文 A（R7）：「用户确认过那一版终稿之后才作为发送任务下达」。
- 原文 B（1.2 固定头第 4 条）：review、think、explore、draw 的固定头写「对外发送只起草……不执行发送」；chat、operate 的精简头只写「用户在本会话里明确说『发』才发」。
- 理由：R7 假设有一个角色可以接发送任务，但四个角色的固定头禁止发送，只有 chat、operate 可能执行，且需要用户在 Codex 会话里再说一次「发」。路径没写清，容易被理解为第 30 条的确认可以在 Claude 一侧完成后转交。
- 最小改法：R7 加一句「Codex 一侧发送只经 operate 或 chat，由用户在该会话里确认」，或明确写「本轮发送一律走 Claude 连接器，不经 Codex」。

D4、K11 的主体、D3 的 3.2 和 1.6 表述、S1／S2 写集合与 1.1–1.8 的文件清单本身没有发现矛盾。步骤先后只有 F3 的倒置。

PLAN_CONSISTENCY_REVIEW=FAIL base=8fd33ff findings=10 blocking=3