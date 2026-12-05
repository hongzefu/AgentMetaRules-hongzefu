（会话记录核出：gpt-6.2-sol ／ high ／ read-only ／ never）
**合并前审查未通过。共 16 项，5 项阻塞。** 当前包装器可能把另一轮的报告、后代核验尚未结束的报告，或退出码缺失的后台报告判为 `PASS`。已知 AWS 主机的启动拦截也有失效路径。

审查锚定 `125c31de4f18f0712af802f2f8a7ab8e761b5e08` → `e4e08b433932fdf571f78e9a3aca577ac76dea60`，计划锚定 `82cb3a5`。本轮只读比对提交、计划和会话字段，并用三条 CLI 帮助命令核对参数。仓库脚本、单测和真实 Codex 请求均未运行。

## 阻塞

1. **`blocking` · `scripts/codex_call.py::Rollout.turns_with_call_id`、`find_rollout`、`cmd_collect`**  
   摘录：`any(rx.search(x) for x in self.user_texts(t))`、`return hits[0]`。正则能区分 `<编号>` 与 `<编号>.r1`，但会匹配用户消息中间的引用行。另一个顶层会话只要在正文引用原编号，两个会话都已落盘时就会报歧义。原会话记录尚未落盘时，引用会话可能成为唯一命中并通过同角色核验。同一线程有两份日志时，`find_rollout` 也会静默取排序第一份。**建议**：只匹配实际请求文本的首行。`--detach` 先从本次事件流绑定线程，再在该线程内绑定轮次。重复线程记录应返回 `UNVERIFIED`。

2. **`blocking` · `scripts/codex_call.py::_walk_descendants`、`_parse_args`、`verify_turn`**  
   摘录：`spawn = by_name.get(ch.agent_name or "")`、`turn_window[0] - 1 <= st <= turn_window[1] + 1`、`if sa is not None:`。首轮结束后不到一秒，第二轮启动一个子代理，核验首轮时就可能把第二轮的子代理算进来。反过来，派发参数解析失败时，代码可按时间匹配子代理，再完全跳过 `fork_turns` 核验。已用 `jq` 核实，`parent_two_luna.jsonl` 的两个 `spawn_agent.arguments` 都是无效的内层 JSON，`test_sample_two_luna_children` 仍期望 `PASS`。当前真实子会话的 `task_started.turn_attribution` 提供 `parent_turn_id` 和 `root_turn_id`。**建议**：优先用实际父轮次与派发事件关联后代，每一层都核对派发参数。参数缺失、无法解析或关联不唯一时返回 `UNVERIFIED`，并用保留有效内层 JSON 的样本验证。

3. **`blocking` · `scripts/codex_call.py::verify_turn`、`_walk_descendants`**  
   摘录：`if not ch.turn_contexts: sub_unverified = True`。父轮完成时，Luna 子轮只要已写 `turn_context`，便可能被计为合规。此时子轮仍可继续调用工具或派孙代理，脚本却已发布 `PASS`。现有递归测试预先写齐整棵树。**建议**：对归属本轮的后代逐轮核对结束状态。观察到后代仍在执行、日志只写到开头或尚缺预期派发记录时，有限等待后返回 `UNVERIFIED`。补测父轮已完成、子轮尚未结束的时序。

4. **`blocking` · `scripts/codex_call.py::cmd_run`、`cmd_record_exit`、`cmd_collect`、`verify_turn`**  
   摘录：`or not (name and tmux_alive(name))`、`if exit_code not in (None, 0)`。后台任务写了 `task_complete` 后，如果退出码写回失败，或会话在写回前结束，`collect` 会把 `None` 交给核验，并可能给出 `CODEX_CALL=PASS`。生成的 `run.sh` 即使 `record-exit` 失败也会执行 `echo "EXIT_CODE=$rc"`。反过来，计划指定的「不存在的型号」如果已经存下退出码 `1`、但没有 rollout，`collect` 会报 `UNVERIFIED reason=no_match`，漏掉要求的 `FAIL reason=exit`。`test_detach_bad_model_exit` 只查日志和 JSON，未收集这一结果。**建议**：已知非零退出优先报 `FAIL reason=exit`。后台报告通过必须有已持久化的零退出码。写回成功后才追加完成行，并补测上述两条失败路径。

5. **`blocking` · `scripts/codex_call.py::machine_env`、`check_args`、`cmd_models`、`cmd_resume`，`skills/codex-call/SKILL.md`「会话首次调用前」**  
   摘录：`except (OSError, ValueError): return None`、`forced if forced in keys else None`。已登记 AWS 主机若读取不到 `sync-targets.json`，或强制机器键有拼写错误，`run` 和 `tui` 会继续起进程。`cmd_models` 直接调用 `read_catalog()`，没有 AWS 检查。skill 的独立安装流程还先调用 `codex update`，此时包装器尚未判定主机，违反 R8 的顺序。**建议**：在更新和 CLI 调用之前复用一处主机检查。已知 AWS 主机始终拒绝，无法解析机器配置与无效强制键各自返回明确错误。把 `resume` 的主机检查移到读取调用文件之前。

## 其他问题

6. **`major` · `scripts/codex_call.py::cmd_run`、`cmd_tui`**  
   摘录：同步路径使用 `for model in cands`，后台和交互路径却只使用 `cands[0]`。实时目录的最高代型号若不可用，`tui` 和 `--detach` 永远不会尝试下一代。同样的失败若在同步路径先发出了 `thread.started`，也会被 `thread is None` 排除。**建议**：按启动错误识别型号不可用，在任务正文尚未实际执行时才按同族顺序重试。显式 `--model` 保持只尝试一次。覆盖已产生线程但首轮因型号不可用而失败的情况。

7. **`major` · `scripts/codex_call.py::verify_turn`、`finalize_bound`、`cmd_resume`**  
   摘录：`expect_cwd` 只出现在签名中，`cwd` 只写入 `details`。`draw` 即使记录的实际目录在仓库根，模型、强度和沙箱相符仍会通过。`resume` 的目录核验依赖 `if ctx and first_ctx`，首轮证据缺失时直接跳过。**建议**：将实际 `turn_context.cwd` 与请求的工作目录比较。续审还要验证首轮目录证据，证据缺失返回 `UNVERIFIED`，明确不符保留 `RESUME=UNSUPPORTED reason=cwd`。用现成的假 CLI 目录覆盖参数增加反例。

8. **`major` · `scripts/codex_call.py::init_call`、`exec_argv`、`cmd_resume`**  
   摘录：`"schema": schema, "image": getattr(args, "image", None)`，后台脚本另有 `cd {q(str(out))}`。从仓库根给 `--schema "配置目录/审查.json"` 或相对 `--image`，后台进程会从输出目录解析它。续审又从 `call["workdir"]` 解析，调用方换目录运行 `collect` 或 `verify` 也会使相对会话根指向别处。引号保住了空格和中文，问题在路径基准。**建议**：首次接收参数时按调用方目录将 schema、图片及会话根转成绝对路径，再写入 `call.json` 并用于启动和复核。

9. **`major` · `scripts/codex_call.py::main`、`cmd_collect`、`cmd_verify`、`verify_turn`**  
   摘录：`timeout = float(args.timeout)`、`if idx >= len(...)`、`effort_rank(expect_effort)`。`collect --timeout abc` 和读取坏的 `call.json` 会抛异常，缺少具名判定行。`verify --turn -1` 会核最后一轮，更小的负数可能抛 `IndexError`。历史核验中，拼错 `--expect-effort` 会被当成等级 `-1`，使正常实际强度通过错误的期望值。非交互进程已知退出非零、但日志缺少绑定轮时，也有分支先报 `UNVERIFIED`。**建议**：在入口校验参数和调用文件，明确区分输入错误、证据缺失和已知执行失败。对每条拒绝、失败和证据缺失用例同时断言判定行与退出码。

10. **`major` · `scripts/codex_call.py::_tool_names`、`_short`、`verify_turn`**  
    摘录：`JS_TOOL_RE.findall(src)`、`"detail": _short(...)`。可写父进程下，Luna 的长命令或浏览器工具参数只保存前 200 字符。若关键动作出现在后半段，主会话按 skill 查 `call.json` 也看不到完整动作。通过别名调用的改文件工具也可能躲过字面匹配，只留下 `sub_review=needed`。**建议**：后代命令和工具记录给出完整参数或准确的 rollout 记录定位，优先用宿主结构化证据识别实际工具。工具行为仍不明确时保留人工复核。

11. **`major` · `scripts/codex_call.py::cmd_collect`、`finalize_bound`**  
    摘录：`if not detach and last is not None:`、`emit(f"CODEX_COLLECT=PASS ...")`。只有 `task_complete`、没有有效 `last_agent_message` 的交互轮，仍可能同时得到两个 `PASS`，且 `report.md` 缺失。若目录已有旧报告，还可能留下旧内容。**建议**：确认绑定轮自己的报告已成功写出，再输出收集成功。缺正文应给具名非零结果。补测完成事件存在但正文为 `null` 或空串。

12. **`major` · `scripts/codex_call.py::write_json`、`cmd_resume`、`cmd_collect`**  
    摘录：`tmp = path.with_suffix(path.suffix + ".tmp")`、`n = len(call["turns"])`。同一调用并发执行两次 `resume` 时，会共用 `.r1` 编号及提示词、报告文件，并可能互相覆盖 `call.json`。`collect` 和退出码写回也共用固定临时文件名。**建议**：按调用串行化轮次分配和元数据写入，用唯一临时文件做原子替换。补测同一 `call.json` 并发操作时的明确拒绝或顺序执行。

13. **`major` · `scripts/codex_call.py::read_jsonl`、`find_by_call_id`、`children_of`、`thread_from_events`**  
    摘录：`out.append(rec)`、`read_jsonl(path)[:20]`。读取虽按行解析，却将全部记录留在内存。`collect` 每轮会重复解析所有候选文件，递归核验又为每个后代扫描会话目录。长审查与多子代理并发会放大扫描和内存成本。正常 `run` 和 `resume` 对刚写完的 rollout 只尝试一次，末行仍在写时会直接丢掉解析失败的证据。**建议**：事件流取到 `thread.started` 就停止读取，后代关系一次索引，每轮只保留必要字段。区分未写完的末行与损坏记录，对刚结束的调用做有限读回重试。

14. **`major` · `scripts/testdata/codex_rollouts/parent_two_luna.jsonl`、`tui_nonce_review.jsonl`，`docs/claude-calls-codex.md`「单测」**  
    摘录：文档写「删去 `base_instructions`、账号 id 与加密推理内容」，样本仍保留多处 `arguments.message` 的 `gAAAA…` 密文、本机临时会话路径标识，以及截断的 `/Users/hong`。核对六份样本，没有发现明文凭据或 `creator_account_id`／`creator_user_id` 字段。**建议**：重建样本，只保留核验消费的字段，删去密文消息和本机路径标识，内外两层 JSON 都重新序列化并校验。

15. **`major` · `scripts/test_codex_call.py::FAKE_CODEX`、`FAKE_TMUX`、`TestRunEndToEnd`、`TestTui`**  
    摘录：假 CLI 用请求参数合成 `turn_context`，假 tmux 用 `subprocess.run(args[-1], shell=True)` 同步跑完整条命令。49 个用例覆盖了多种解析与拒绝分支，但通过用例主要证明包装器与模拟协议自洽。`test_detach_then_collect` 无法覆盖启动命令已返回、后台仍在运行的状态，数个失败用例也只断言输出文字。**建议**：单测继续使用假进程，用异步时序模拟分开驱动启动、日志追加和退出码写回，并断言退出码、完整判定行和落盘结果。真实 CLI 是否应用续审设置，留给计划中的实跑验收。

16. **`minor` · `e4e08b4` 提交正文「验证命令与判定行」，计划「子代理分配表」S1**  
    摘录：提交正文记录 `codex_call.py models（本机只读）`，S1 分配表写「不起真实 Codex 进程」。`models` 本身会调用本机 `codex debug models` 和 `codex --version`。**建议**：按真实执行者与阶段标注这条验证，归入主会话的选型预研或阶段 D，避免与 S1 的假进程单测混记。

**其余核对。** 14 个变更文件均在 S1 允许范围内。`sync-targets.json` 只新增指定的 `"env": "aws"`。唯一提交使用 `sub/S1: ` 前缀，正文包含目标、改动文件、验证命令及判定行。两份固定头和 schema 与计划 1.2–1.4 一致，skill 包含 1.5 的主要流程。实测文档第二节的数字与计划一致。三条 CLI 帮助命令退出码均为 0，确认 `exec resume` 支持 `-c`、`-m`、`--output-schema` 和 `-` 从标准输入读入，其帮助未列 `-s`、`-C`。静态检查未发现提示词经双引号包裹的命令替换被重新解释为 shell 代码的路径。`git diff --check 125c31d..e4e08b4` 退出码为 0。

SOL_REVIEW=FAIL base=125c31d tip=e4e08b4 findings=16 blocking=5
