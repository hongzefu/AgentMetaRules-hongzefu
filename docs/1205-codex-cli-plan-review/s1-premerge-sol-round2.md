（会话记录核出：gpt-6.2-sol ／ high ／ read-only ／ never）
**S1 第二轮合并前审查未通过。共 15 项，7 项阻塞。** 当前版本仍可能采信错误轮次、漏掉本轮后代、把已知非零退出的交互调用判为通过，也存在已登记 AWS 主机绕过检查和收集报告时写出调用目录的路径。

审查锚定 `125c31de4f18f0712af802f2f8a7ab8e761b5e08` → `1ea7b339f791ef135b12ae8b3b11244dbf68de57`，增量起点为 `e4e08b4`。两个范围的 `git diff --check` 均退出 0。只读核对了两个差异范围、真实会话字段、8 份重建样本和 84 个测试方法。测试与 Codex 调用均未执行。

## 阻塞

1. **首行绑定仍可能认错用户消息。** `scripts/codex_call.py::Rollout._parse`、`Rollout.first_real_user_text` 只保存文本，再用 `t.lstrip().startswith(INJECTED_PREFIXES)` 跳过消息。第一条真实用户消息如果以 `# AGENTS.md instructions` 开头，第二条真实消息首行的调用编号就会被采信。对应真实 TUI 记录已经提供 `content_item_metadata[].provenance.type`，可区分 `user`、`agents_md` 和 `harness`。建议按来源识别第一条真实用户消息，保留样本中的来源字段，并补这个反例。

2. **AWS 主机检查仍会放行已登记主机。** `scripts/codex_call.py::host_check` 在设置强制键时执行 `key = forced`，跳过实际主机名。已登记 AWS 主机若继承一个有效的非 AWS 强制键，`models` 和启动命令都会继续。另一个入口是 `if machines is None: machines = {}`，合法 JSON 如 `[]` 或缺少 `machines` 的对象也能通过。建议先按实际主机名否决已登记 AWS，再处理强制键，并把配置结构错误统一报为 `machine_config`。

3. **已知非零退出仍可能得到 `PASS`，后台型号失败的原因名也与裁定冲突。** `scripts/codex_call.py::cmd_collect` 在 TUI 分支先查匹配，遇到已完成轮次就 `break`，随后把 `None` 传给 `finalize_bound`。若 TUI 已写出 `task_complete` 和退出码 `4`，仍能返回 `CODEX_CALL=PASS`。歧义分支也早于退出检查。后台分支的 `_exit_failure` 则把不存在的型号改报 `model_unavailable`，`TestDetach.test_detach_bad_model` 固化了这个结果。建议在两种模式中先处理已持久化的非零退出码，统一报 `FAIL reason=exit`，把型号诊断放进附加字段，并补测「已有完成事件且退出非零」。

4. **后代派发证据不完整时仍可能通过。** `scripts/codex_call.py::_verify_once` 仅在 `sa.get("model") is not None` 和 `sa.get("reasoning_effort") is not None` 时检查这两个参数。派发省略它们，运行时恰好采用 Luna／high，就会通过显式派发要求。`_walk` 又仅用 `JS_SPAWN_RE` 检查点号形式的调用。若宿主允许嵌套派发，方括号访问且子日志尚未出现时，仍可得到 `subagents=0` 的 `PASS`。现有单测只覆盖 `tools.spawn_agent(...)`。建议要求三项显式派发参数齐全，嵌套派发无法核实时返回 `subagent_unparsed`。

5. **后代归属只看首轮，跨轮续派会漏验。** `scripts/codex_call.py::_walk` 在根层只取 `k.turn_order[0]` 的 `parent_turn_id`，递归时又调用 `_walk(idx, k, None, ...)`。父轮 B 若续派父轮 A 创建的子代理，子会话后续轮即使明确归属 B，核验 B 时整个子会话仍会被跳过，未完成的子轮也可能漏掉。真实记录已出现同一子会话各轮的 `parent_turn_id` 不同。另有一个原因名错误，已索引但只有首行的子记录同时产生 `subagent_running` 和 `subagent_missing`，最后优先报 `missing`。建议按每一轮的归属递归，并给续派、只写首行和多轮后代各加用例。

6. **重新核验可以输出与落盘证据脱节的 `PASS`。** `scripts/codex_call.py::cmd_verify` 仅在 `if schema:` 时读报告，`_verify_once` 也没有检查父记录的 `ro.partial`。无 schema 的调用即使报告已被删掉，也能再次通过。文档建议后代结束后重跑 `verify`，但该命令只 `emit(...)`，刚发现的后代命令和 `sub_review=needed` 对应的完整参数仍未写回 `call.json`。建议让 `verify --call` 重新核对绑定轮与报告，并在发出判定前保存本次核验证据。

7. **新加入的报告路径可越界，调用文件别名也会绕过同一把锁。** `scripts/codex_call.py::finalize_bound` 使用 `report_path = out / rec.get("report", "report.md")`，而 `load_call` 只检有无 `call_id`。被修改或损坏的 `call.json` 可让收集对绝对路径或 `../` 路径执行 `write_text` 或 `unlink`。此外，`load_call` 不再解析调用文件本身的符号链接，别名能得到另一把锁，`os.replace` 还可能替换别名本身。建议从轮次推导固定报告名，拒绝越界及指向目录外的报告链接，并让锁和原子替换使用同一个规范化调用路径。

## 其余未落实项和增量问题

8. **主要 · 等待上限可被绕过。** `scripts/codex_call.py::nonneg_float` 的 `if v < 0 or v != v` 接受 `inf`，`verify_turn` 因而可以永久等后代。`call_lock` 的 `LOCK_EX` 和 `run_tmux` 的 `subprocess.run` 也没有超时，`collect` 会在检查截止时间前卡住。`check_inputs` 还允许 FIFO 作为提示词，`read_text` 可阻塞。建议拒绝非有限超时，用单调时钟约束轮询及依赖调用，对提示词只接受普通文件和明确支持的设备。可捕获的中断也应输出具名非零判定，当前 `main` 的 `except Exception` 不覆盖 `KeyboardInterrupt`。

9. **主要 · `run.sh` 与 `tui.sh` 丢失进程退出状态。** `scripts/codex_call.py::cmd_run` 生成的后台脚本最后执行 `echo`，Codex 非零退出或写回失败时，脚本本身都可能返回 0。`cmd_tui` 去掉 `exec` 后，脚本最后执行 `record-exit`，写回成功同样会把原进程的非零退出变成 0。TUI 写回失败也没有后台脚本那样的持久化失败行。建议成功写回后显式退出原状态，写回失败时落具名失败行并返回非零。现有假 `tmux` 手工执行脚本，且 `test_record_exit_failure_no_exit_code_line` 未断言脚本退出码。

10. **主要 · 同族回退可能重复执行正文并复用前一次报告。** `scripts/codex_call.py::cmd_run` 用 `looks_model_unavailable(text) and not done` 判定重试，`turn_done_now` 只查 `task_complete`。首个型号已经执行工具、写出报告，随后异常且错误文本匹配时，仍可能重跑正文。候选又共用 `report.md`，下一次没有写报告时，`finalize_bound` 会优先读旧文件。建议只依据结构化启动错误回退，并确认正文尚未执行。每次尝试使用独立报告文件，只发布最终绑定轮的报告。

11. **主要 · 并发续审只锁了编号，两个进程仍会同时续接同一个线程。** `scripts/codex_call.py::cmd_resume` 在 `update_call(cpath, alloc)` 后解锁，再执行 `exec resume <thread>`。两个进程拿到不同的编号，却可以同时从同一份历史启动并写同一个会话记录。`TestRunEndToEnd.test_concurrent_resume_gets_distinct_rounds` 的假 CLI 只追加合成记录，未检验真实续接的历史顺序。建议串行化同一线程的续接，或给第二个调用具名的忙碌判定。相应地，`cmd_collect` 的报告发布也应使用原子替换，避免并发收集时短暂删掉或截断已发布报告。

12. **主要 · 重复会话检查仍有空档。** `scripts/codex_call.py::find_rollout` 在文件名只有一个命中时直接 `return hits[0]`，只有零命中才按 `session_meta.id` 建索引。一个标准文件名加一个不同文件名、同 `session_meta.id` 的副本，会被视为唯一。TUI 收集还丢弃了 `find_by_call_id` 已匹配的文件路径，再按线程查一遍。建议统一按会话身份查重，传递已匹配的记录路径，核对文件名与元数据身份冲突。现有测试只覆盖两个文件名都以同一线程 ID 结尾的情况。

13. **主要 · 默认输入和续审目录的校验仍不完整。** `scripts/codex_call.py::init_call` 在 `check_inputs` 后才补 `templates_dir() / "codex_review_schema.json"`。默认 schema 缺失会拖到启动阶段才失败，使用相对 `CODEX_CALL_TEMPLATES` 时，后台脚本 `cd` 后还会按另一个目录解析 schema。`cmd_resume` 则把日志里的 `first_cwd` 直接当续审期望值，未先核对它与原请求目录一致。建议在准备阶段解析并校验最终输入路径，续审前把首轮实际目录与原请求目录对齐核实。现有测试覆盖显式 schema 和续审轮目录不符，缺这两个反例。

14. **主要 · 会话读取仍是整文件载入，结束后的重试也还有空档。** `scripts/codex_call.py::Rollout._parse` 用 `read_bytes()` 再 `split(b"\n")`，同时保留整份字节和拆开的行。`find_by_call_id` 在每次轮询重读候选文件。`bind_in_thread` 遇到已有 `task_complete` 却暂缺 `turn_context` 时先绑定，`verify_turn` 又只重试 `WAITABLE` 里的两个后代原因，直接返回 `no_turn_context`。建议流式保留必要字段，并在同一个有限读回预算内等待绑定轮所需证据齐备。

15. **轻微 · 上轮真实 CLI 调用的执行归属仍未纠正。** `1205-claude-codex-cli-plan.html`「子代理分配表」S1 写明「不起真实 Codex 进程」。`scripts/codex_call.py::cmd_models` 会运行 `codex debug models` 和 `codex --version`，新提交的验证段仍记载由 S1 在 worktree 里执行过一次。建议保留这条历史记录，将其标为超出 S1 验证范围，并由主会话的实跑阶段承担后续验证。本轮只核对了调用链和提交自述。

## 上轮 25 项复核索引

| 来源 | 已落实 | 未落实或部分落实 |
|---|---|---|
| 上轮 Sol 16 项 | 14 样本重建。8 份样本的外层 JSONL 和派发参数内层 JSON 均能解析，前轮点名的密文、用户名残片和临时会话编号未再命中。 | 1→本轮 1、12；2→4、5；3→5、8；4→3、6、9；5→2；6→10；7、8→13；9→3、8、13；10→4、6；11→6、11；12→7、11；13→14；15→1、3、4、5、9、11；16→15。 |
| 另一审查 9 项，按任务中列出的顺序 | 1 `_env` 与 `sync_rules.py::_apply_machine_overrides` 兼容；5 样本重建；9 TUI 提示词字节上限。 | 2、3→本轮 3；4→4；6→2；7→8、13；8→1、3、4、5、9、11。 |

`_env` 兼容、`models` 先检查主机、后台和 TUI 禁止型号回退、后台 `collect` 要求持久化零退出码、普通运行比较 `cwd`、显式 `--schema`／`--image`／`--sessions-root` 绝对化，以及首次 TUI 收集拒绝空报告，这些路径在代码中已落地。

SOL_REVIEW=FAIL base=125c31d tip=1ea7b33 findings=15 blocking=7
