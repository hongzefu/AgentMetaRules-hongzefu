# Claude Code · 监听

## Monitor 工具（强制）

本节只补 `AGENTS.md` 第 7 条之外的 Claude 落地。tmux detached 启动、日志三件套、`EXIT_CODE=`、进程存活判断（含 pgrep 括号技巧）、过滤管道与逐级行缓冲、禁忙轮询与每份日志独立监听、tmux 清理红线均以第 7 条为准，此处不重复。

1. **等待任何后台进程必须挂 Monitor 工具**（服务启动、测试运行、评测运行、构建、部署、CI、Slurm 作业、日志变化）。第 7 条「不写睡眠轮询」在 Claude 侧的唯一例外：单次、时长确定且小于 3 秒的固定等待（如等一个文件落盘）。
2. **≤5 分钟的短任务**（第 7 条「直接后台起」的情形）用 `run_in_background` 启动，随后挂 Monitor 监听其输出。
3. **谁必须挂 Monitor**：tmux 里起的任务 harness 感知不到其退出，**Monitor 是唯一完成信号，必须挂**；反之 `run_in_background` 直接起的进程退出时 harness 会自动重新唤醒，**不必再挂轮询去等它**——那是白费的轮询，也正是踩坑的来源。
4. Monitor 的 command 必须「挂在一个流上、有关心的行就发事件」，**禁止塞阻塞式 `while ...; do sleep N; done; echo 完成` 这种最后才输出一次的脚本**——末尾 echo 可能永远不执行，Monitor 就永远不汇报。正确形态就是第 7 条那条 `tail -n +1 -F` + `stdbuf -oL tr` + `grep --line-buffered` 的行缓冲过滤管道（脚本化版本见 [`templates/monitor_filter.sh`](../../templates/monitor_filter.sh)）。
5. **一份日志挂一个 Monitor**；过滤器写法见第 7 条；**禁止一条 `tail -F` 同时挂多个日志文件**——多文件 tail 每次切换都打 `==> 文件 <==` 头部行，实测噪声大到触发 Monitor 限流。按任务分片跑 job array 时，每片一个 Monitor，或统一 tail 一份汇总日志。
6. `AGENTS.md` 第 7 条禁止裸 `pgrep -f` 判断存活，这条禁令**在 Monitor 里尤其致命**：pattern 字符串就写在 Monitor 自己那个 `bash -c` 的 argv 里，pgrep 永远匹配到自己 → 条件恒真 → 永远「看起来还在跑」。替代写法（括号技巧、`tmux has-session -t '=名'`、启动时 `$!` 记下的 PID）见第 7 条。
7. **静默空转作业**（`AGENTS.md` 第 23 条）：进程活着却永不产出、日志里也不会出现任何错误行，Monitor 的过滤器必须同时覆盖项目 `CLAUDE.md` 写明的缺陷特征字符串，不能只盯 `EXIT_CODE=`。
8. Monitor 不可用时使用当前宿主支持的等待或输出通知机制，明确监听能力的限制；不声称不存在的工具已经挂载，也不让工具缺失阻止其他已授权工作。
9. **过滤词覆盖中文报错与项目自己的拒绝语；换日志先停旧监听；截断残片不是退出码（2026-11-12 新增）**：过滤正则除英文关键词外，必须含中文失败词与项目脚本自己的拒绝／判定语——至少 `拒绝|失败|FAIL|错误|找不到|EXIT_CODE=`，再加入口脚本实际会打印的拒绝句；写 Monitor 前先 grep 一遍入口与 runner 的 `echo`／`print`／`raise` 文案补全。同一路径的日志要改名、清理或重跑前，先 `TaskStop` 挂在该路径上的旧 Monitor（`tail -F` 按文件名跟随，会把新旧两次运行的事件混报），再为新运行挂新 Monitor。Monitor 到期或被截断时可能吐出不完整的 `EXIT_CODE=` 残片（等号后为空），退出码只认日志里完整的 `EXIT_CODE=<数字>` 行，见到残片回日志 `tail` 核对。挂监听时写下预期首个事件时间，超过一半仍无事件就主动查日志尾与进程（`AGENTS.md` 第 33 条 H）。
10. **长任务（尤其训练）必须挂每小时兜底巡检，不只靠 Monitor 或单次等待（2026-11-22 新增）**：预计超过 1 小时的训练、评估、建库、触发链等长任务，起跑的同时除第 1–9 条的日志 Monitor 外，再用 `CronCreate` 挂一个**每小时一次**的兜底巡检（分钟避开 :00／:30，如 `17 * * * *`），每次跑一个只读健康脚本，输出具名判定行 `HEALTH=OK|ALERT reasons=…`，至少核对：① 各 tmux 会话是否存活（`tmux has-session -t '=名'`），会话没了而日志无完成行即异常；② 各日志是否出现 `FAIL`／`拒绝`／`失败`／`错误`／`Traceback`／`out of memory`／`Killed` 或非 0 的完整 `EXIT_CODE=`；③ 训练日志超过阈值（如 20 分钟）没有新输出即疑似静默卡死；④ 训练阶段 GPU 是否全空转。`ALERT` 时立即查日志与进程，工程故障按 `AGENTS.md` 第 2 条「工程性故障自行解决」修复续跑，并用 `PushNotification` 发一句中文告警；`OK` 时只确认日志 Monitor 仍在（到期就重挂）、一句话报阶段。巡检提示词与健康脚本路径写进 `launch.md` 盯盘项，任务 `done` 后 `CronDelete`。`CronCreate` 只在本会话存活期间有效、最长 30 天，会话结束需由接手会话重挂。**禁止**把「匹配到第一个事件就退出」的单次等待（`grep -m1`、`until … do sleep`）当作唯一完成或失败信号——它只能作补充。
11. **日志归纳可外包，持续监听仍归主会话（2026-12-11 新增）**：读长日志、归纳报错与进度可派只读探索代理（`haiku`）读日志文件；挂 Monitor、持续监听、巡检与完成判定仍由主会话负责。

[迁移依据与历史记录](../../docs/decisions/legacy.md#claude-宿主专节)。
