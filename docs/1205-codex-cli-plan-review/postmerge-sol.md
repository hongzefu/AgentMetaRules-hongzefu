合并后审查发现 **1 项 blocking、6 项 minor**。模板插值中的直接子代理派发可以漏过核验，使调用方同时收到 `CODEX_COLLECT=PASS` 和 `CODEX_CALL=PASS`。建议修复后重审。

1. **blocking｜模板插值会吞掉实际执行的派发。** `scripts/codex_call.py` 的 `_strip_js` 用 `elif src[k] == "}": depth -= 1` 查找插值结尾。对 `` `${("}", await tools.spawn_agent(args))}` ``，扫描在引号内的 `}` 提前结束，随后把 `tools.spawn_agent` 当成模板文本。若核验时子会话记录尚未落盘，`_walk` 看不到结构化派发，也不会设置等待或 `subagent_unparsed`，其余条件满足即可输出 `CODEX_CALL=PASS subagents=0`。这与 `AGENTS.md` 第 39 条的「含模板插值里的派发访问」冲突。建议让插值边界识别跳过字符串和注释，并补一条后代记录尚未落盘时的回归用例。

2. **minor｜交互调用丢失型号失败诊断。** `AGENTS.md` 第 39 条「型号与强度」把 `tui` 纳入「stderr 显示型号不可用时附 `detail=model_unavailable`」的约定，有更低一代时还应给 `next_model`。`scripts/codex_call.py` 的 `cmd_tui` 未保存 stderr，`cmd_collect.fail_exit` 则用 `det = _exit_detail(cpath) if detach else ""`。交互调用因型号不可用退出时只报 `exit`。`scripts/test_codex_call.py` 的 `test_collect_tui_nonzero_exit_without_match` 已把这个输出写进断言。建议统一规则、总表和 skill，明确哪些模式提供这两个诊断字段。

3. **minor｜未绑定时重核会丢失已保存的 `exited` 判定。** `docs/claude-calls-codex.md`「脚本接口」承诺「已保存的 `exit`／`exited` 判定在退出码为 0 之前保持 FAIL」。若交互会话留下了调用记录却在 `task_complete` 前消失，`cmd_collect` 会保存 `exited`，此时尚无已绑定轮次。`cmd_verify` 先因缺 `thread_id` 或 `turn_id` 输出 `UNVERIFIED reason=unbound`，没有走到 `apply_exit_override`。建议在检查绑定之前处理持久化的退出失败，并覆盖无绑定的回归用例。

4. **minor｜启动拒绝的顺序和字段仍有出入。** `AGENTS.md` 第 39 条「启动前拒绝」把 `--send-task` 的角色检查排在强度和输入检查之前，并称拒绝行「格式只有 `CODEX_CALL=REFUSED reason=<原因>`」。`scripts/codex_call.py` 的 `prepare` 先跑 `check_args` 和 `check_inputs`，再检查 `--send-task`。因此 `tui --role review --send-task --effort low` 会先报 `effort_below_medium`，提示词缺失时则可能先报 `FAIL reason=input_missing`。`main` 也会附加 `detail=`，语法错误可在主机检查前由解析器返回。建议按入口明确实际优先级，并把 `detail=` 写成可选字段。

5. **minor｜全局摘录把同步报告的发布条件套到了交互模式。** `CLAUDE.global.md` 第 39 条摘录的「型号与强度」写「`report.md` 只在退出码 0 且唯一绑定后发布」。但 `scripts/codex_call.py` 的 `cmd_collect` 和 `apply_exit_override` 允许仍存活的交互会话在首轮完成后取报告，此时退出码可以为空。计划「五、验收」的「追加一轮」也依赖这一行为。建议沿用 `AGENTS.md` 的限定语「同步运行」，并明确交互判定核验的是已完成的轮次。

6. **minor｜计划里的 AWS 配置键落后于实现。** `1205-claude-codex-cli-plan.html`「四、要改什么」、R8 和「第二部分 1.1」写的是 `"env": "aws"`。实际 `sync-targets.json` 和 `scripts/codex_call.py` 的 `host_check` 使用 `"_env": "aws"`，`scripts/sync_rules.py` 会拒绝裸 `env` 键。建议在计划的实施记录里注明实际键名及原因。

7. **minor｜README 有两处超出计划点名的小节。** 计划「四、要改什么」和「第二部分 1.7」把 `README.md` 的改动落点定为「接入新机器」。合并还更新了文首的 `第 0–29 条` 和文件索引中的 `第 0–30 条`，两处都改成 `第 0–39 条`。建议在实施记录中补记这两处索引同步。

两次合并共改动 20 个路径，S1 的 16 个与 S2 的 4 个均在各自分配表内。第 39 条的 6 个直接链接目标均可用 `git show 5a00fa1:<路径>` 读取。`git diff --check 82cb3a5..5a00fa1` 退出码为 0。本轮为静态审查，未运行脚本、测试或 Codex CLI。

SOL_REVIEW=FAIL base=82cb3a5 tip=5a00fa1 findings=7 blocking=1