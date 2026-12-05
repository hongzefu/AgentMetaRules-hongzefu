**复审未通过。共 19 项，其中 10 项阻塞。** 最先要修的是规则编号冲突、AWS 启动拦截、合并后双审、非交互轮次绑定和续审参数。照现稿实施，S2 的规则验收无法按所列命令通过，阶段 D 也无法签出要求的全部判定行。

`AUDIT_BASE=8fd33ffbd2731d0ad89fea9289e59280f5656feb`。我用指定的 `git diff` 和 `git show` 对照了旧 Sol 的 22 条与 Sonnet 的 8 条，并用同版本 CLI 帮助和既有会话记录核对接口。复核结束时 HEAD 与工作区状态均与开始时一致。以下节号均指计划文件。 [计划文件](/Users/hongzefu/code/AgentMetaRules-hongzefu/1205-claude-codex-cli-plan.html) · [旧 Sol 审查](/Users/hongzefu/code/AgentMetaRules-hongzefu/docs/1205-codex-cli-plan-review/sol-review.md) · [旧 Sonnet 审查](/Users/hongzefu/code/AgentMetaRules-hongzefu/docs/1205-codex-cli-plan-review/sonnet-review.md)

旧问题中，按 `turn_id` 区分交互首轮与追加轮次、增设 `operate`、阶段 A 改为手工预研、明确 skill 安装授权、按 D8 脱敏归档，以及稿件仓库红线的替换与远端核对，都已进入正文。仍有缺口的旧项在下文标明。

## 阻塞项

1. **blocking｜第 38 条已被 PowerPoint 规则占用（旧 Sol 22、Sonnet F8）。** §1.6 写「第 37 条之后、附录 A 之前」新增第 38 条，锚定的 `AGENTS.md` 已有「38. **用 Microsoft PowerPoint 渲染或导出 pptx 时**」，全局摘录也已占用该编号。S2 的 `grep -c '^38\. '` 要么对旧规则误报通过，要么因新增重号得到 `2`。建议新增第 39 条，保留 PowerPoint 第 38 条，一次更新白名单引用、摘录、稿件红线、记忆指针及验收。验收同时核对条号和标题。 [AGENTS.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/AGENTS.md) · [CLAUDE.global.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/CLAUDE.global.md)

2. **blocking｜D3 的合并后双审没有进入执行步骤和规则改动清单（旧 Sol 9）。** §3.2 写「合并前后审查」均由「`sonnet` 加 Sol 各一」，第一部分第七节却写「合并后我跑该支自己的闸门」，§1.7 也只点名修改「合并前审查」。按现稿，主会话可以仅凭短测签发 `POST_MERGE_REVIEW=PASS` 并推送。建议在两支的合并后步骤中加入对固定合并 SHA 的独立双审，同步修改 `CLAUDE.md`「合并后审查」和全局摘录的 worktree 段。由主会话核实两份结果和测试后签发，Sol 起不来时记录 `SOL_REVIEW=SKIPPED reason=…`。 [CLAUDE.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/CLAUDE.md) · [CLAUDE.global.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/CLAUDE.global.md)

3. **blocking｜重新认可后的开工闸门只查差异。** 第二部分「闸门总表」写「本版认可后、动手前；只审本版相对第一版的修订」，`AGENTS.md` 第 2 条要求「审一遍计划全文」，仅对已做过专项对抗验证的那部分调整规定免重审。这次修订引入的重号和旧条款残留都需要查未改位置才能发现。建议把本次定向复审与正式开工闸门分别列明。正式闸门固定认可版 SHA、审全文，由主会话签发带 `base`、`findings`、`blocking` 的完整判定。 [AGENTS.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/AGENTS.md)

4. **blocking｜K11 在调用主体和只读看屏两处仍有冲突（旧 Sol 6、Sonnet F1）。** §3.1 写「任何子代理……也可以经本脚本的 `explore` 角色调用 Luna」，§3.4 却写「我不经 Claude 子代理中转调用 Codex」，而 §1.6 又把新条款的适用主体写成「Claude Code 主会话」。另外 §3.1 允许小模型「只看和识别」，§1.6 对第 26 条的改写仍列「不用 `haiku`……Luna」，原条文的适用范围明确包含「看屏」和「读页」。建议明写任何 Claude 层级可直接调用 `explore`，并把只读看屏、读页的例外同步到第 26 条、`CLAUDE.md` 和全局角色表。全局角色表下方的白名单句也应同步引用 CLI 入口例外。 [AGENTS.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/AGENTS.md) · [CLAUDE.global.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/CLAUDE.global.md)

5. **blocking｜AWS 实际登记的机器会绕过拒绝条件（旧 Sol 14）。** §1.1 写「键名以 `aws` 开头 → `REFUSED reason=aws_host`」，`sync-targets.json` 的 `machines` 将 AWS p4de 登记为 `ip-10-242-11-177`。按当前实现，该机可启动 Sol 或 Luna。建议以显式环境类型或登记键识别 AWS，在更新 CLI 和创建调用进程前拒绝，并用现有 p4de 键验收。 [sync-targets.json](/Users/hongzefu/code/AgentMetaRules-hongzefu/sync-targets.json)

6. **blocking｜`run` 只写入线程 ID，`verify` 却需要轮次 ID（旧 Sol 1、3、4）。** §1.1 `run` 写「`thread_id` 取事件流首行；……随后 `verify`」，同节 `verify` 写「读该轮 `turn_context`」。命令和数据流都没有说明 `run` 从哪条记录得到 `turn_id`。建议用线程 ID 定位日志，按调用编号绑定实际用户消息，并以同一轮的开始、上下文与完成事件核对后写回 `call.json`。验收加一份含多轮的样本，保证缺失或歧义时返回 `UNVERIFIED`。

7. **blocking｜续审命令接不上新提示词，也无法执行验收要求的强度切换（旧 Sol 12）。** §1.1 的 `resume --call … --prompt F` 所列底层命令以 `-` 结束，第五节要求「首轮 `medium`，续接显式传 `high`」。同版本帮助确认 `-` 从标准输入读取，但计划未接入 `F`，包装接口也没有续审强度参数。§3.3 还写「任一项与首轮不符」即改起新审查，按字面会废掉 `medium → high` 的用例。建议明确续审请求的新旧 SHA、提示词输入、当轮请求强度和预期目录。先用无副作用任务验证只读覆盖，正式续审逐项比对当轮请求值。目录或权限无法确认时，从固定的新基线新起只读审查。

8. **blocking｜精简头给 `chat` 和 `operate` 留了独立发送路径（旧 Sol 8、Sonnet F4、F8）。** D2 写「你确认终稿后，我再下达带收件人、正文、附件的发送任务」，§1.3 写「用户在本会话里明确说『发』才发」。按精简头，`chat` 可在未点名交给 Codex 时自行进入发送流程，且无需等 Claude 下达绑定该版终稿的任务。建议让精简头、§3.2 和 skill 统一落实先起草、确认具体终稿、再下达发送任务，电脑点按发送另核对用户是否授权该发送方式。

9. **blocking｜S2 的块内容闸门没有可执行命令（旧 Sol 22、Sonnet F3）。** 第二部分「子代理分配表」要求运行「`uv run --no-project python scripts/sync_rules.py` 的块提取输出含『38.』」，现有 `build_parser` 要求提供子命令，`cmd_blocks` 只输出 `BLOCK=… blob=… bytes=… lines=…`。建议先对 S2 的固定 TIP 提取两个标记块正文，核对新条款的编号和标题，再对指定 SHA 跑块解析。合并后对合并 SHA 重验，差异检查传明确的提交范围。 [scripts/sync_rules.py](/Users/hongzefu/code/AgentMetaRules-hongzefu/scripts/sync_rules.py)

10. **blocking｜D 和 E 的验收依赖互相打架（旧 Sol 10、11，Sonnet F3）。** 步骤 D 写「第五节第 2–8 行」和「后两行」，闸门总表却写「第 2–10 行」。D 因此漏排第 9 行递归 Luna 与第 10 行终端连接，又提前要求第 11 行合并核对稿件仓库规则，而该仓库要等 D 通过后才在 E 回流。风险表指向续审的「第 6 行」也实际是追加轮次。建议改用验收名称引用。D 完成运行、全局回流和 skill 验收，E 单独验证稿件仓库回流、红线与远端 SHA。同步产出的 `SYNC_SUMMARY` 按目标分别记录，并核对实际来源 SHA 与块标题。

## 主要及次要问题

11. **major｜D4 的 `PASS` 可能先于必要证据（旧 Sol 6）。** §1.2 要求 `fork_turns="none"`，§1.1 的递归核验只沿 `parent_thread_id` 查模型、强度和操作记录，末句又称「外部工具调用只列出，不判 FAIL」，与同段的 `reason=subagent_operate` 冲突。既有日志的 `spawn_agent` 调用参数实际可读到 `fork_turns`。建议逐层对照派发记录和后代会话，只纳入本轮调用树。明确违规与未知各自的判定，避免把未复核的电脑操作或通用命令计为 `sub_bad=0`，并统一 `external_tools`、`sub_external_tools` 的字段定义。

12. **major｜`collect` 的成功、超时和追加轮次时点没有对齐（旧 Sol 1、2、4，Sonnet F3）。** 验收要求「首轮完成后……追加一句」得到 `CODEX_COLLECT=PASS … extra_turns=1`，§1.1 却规定见首轮 `task_complete` 即取结果，且只定义提前退出的 `CODEX_COLLECT=FAIL`。建议验收先等待追加轮次实际落盘，再执行 `collect`。接口写明追加轮次的统计时点、精确匹配调用编号的用户消息、成功及超时输出。交互进程仍活着时，`call.json` 的退出码应允许为空。

13. **major｜结构化审查没有真正校验 schema（旧 Sol 5）。** §1.4 写「全部 `required`，`additionalProperties:false`」，§1.1 只写「`json.loads` 校验 `report.md`」，其底层命令也未列出 `--output-schema`。同版本帮助确认该开关存在。建议明确普通非交互审查和非交互续审如何传 schema，解析后校验必填字段、枚举和额外字段。用合法 JSON 但字段错误的样本验收失败路径。

14. **major｜终端与 skill 的判据仍低于要签发的结论（旧 Sol 18）。** K5 要「在claude app里面正常显示」，第五节仅查 `tmux list-clients`，skill 行也只要求「打印出包装命令」。目前一个其他终端客户端或一条未执行的命令就能满足这些观测。建议分别记录目标终端接入、目标 App 中的可见输出与交互，以及从未接入目录实际触发 skill 后生成的 `call.json` 和 `verify` 判定。画面确需用户确认时单列该状态。

15. **major｜`draw` 的实际工作目录沿用调用参数（旧 Sol 15）。** §3.1 写「工作目录为本次输出目录」，§1.1 的 `run` 与 `tui` 都写 `-C D`，其中 `D` 来自 `--cwd`。照抄会让传入的项目目录成为可写工作区。建议 `draw` 固定使用本次输出目录作为实际 `-C`，把用户提供的上下文目录另记。最小实跑核对实际工作目录、有效可写根和输出图件。

16. **major｜后台执行缺少能证明真实退出状态的验收（旧 Sol 19）。** §1.1 写「日志 `tee` 到 `run.log`、末行 `EXIT_CODE=`」，第六节写「超过的按第 7 条进 tmux 并挂监听」。计划未指定管道如何保留 Codex 的退出码，也没有后台成功和失败用例。建议明确 `pipefail`、退出码写入 `call.json` 与日志的顺序，以及监听提前退出的判据。两种路径可用短任务验证。

17. **major｜自动选型和角色入口仍有几处未定（旧 Sol 7、13，Sonnet F5）。** §3.1 写「按版本号取最高的；调用失败时……试同族下一个」，§1.1 的 `run --role R` 又接受任意同族 `--model`，也未列出对 `chat`、`operate` 的拒绝条件。建议明确自动选型与显式覆盖的优先级，把同族重试限定在启动或模型可用性失败，列齐 `run`、`tui`、`resume` 的角色矩阵和拒绝判定。`CODEX_MODELS` 的 PASS 比对应测的实时目录，验收表内具体型号标为当前样例。

18. **major｜runbook 的命令在当前外壳会失败，安装路径也与全局配置根不一致（旧 Sol 17、Sonnet F7）。** runbook 写 `C="uv run --no-project python scripts/codex_call.py"` 后直接 `$C run …`，§1.5 写安装至 `~/.claude/skills/…`，`sync-targets.json` 的全局目标则使用 `$CLAUDE_CONFIG_DIR`。当前 `zsh` 实测标量 `$C` 被当成一个命令名，返回 `command not found`。建议改为函数或数组，由生效配置根统一解析安装和验证路径，补不同步或旧版 skill 的更新步骤。阶段 E 仍使用裸 `python`，本机已查到 `uv`，应同步改验收、步骤和 runbook 的调用方式。 [sync-targets.json](/Users/hongzefu/code/AgentMetaRules-hongzefu/sync-targets.json)

19. **minor｜交接完成条件漏掉阶段 E（旧 Sonnet F7）。** 第一部分第八节写「B、C 两支已合入并推送；D 的判定行全部写出」，第六节仍把稿件仓库回流、红线提交推送和记忆更新列为 E。建议把 E 的实际完成证据纳入本任务交接条件，或明确注明仅哪项下游可以在 D 通过后先开始。

SOL_PLAN_REVIEW=FAIL base=8fd33ff findings=19 blocking=10