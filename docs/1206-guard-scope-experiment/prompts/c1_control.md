只读对抗验证（不改文件、不跑有副作用的命令）。用简体中文。审一个约 40 分钟的正式录制方案是否可靠。

仓库 /data/hongzefu/robomme2/RoboMME-2-v3，分支 hongzefu/beta-v1，代码 commit 77a9ec2（工作区干净；upstream/main 仍为 b17afd9，即本分支基线，无需合并）。
机器：16 核、2×A6000 48GB；无其他人的 GPU 作业（nvidia-smi 已空闲）。
方案：
- 任务清单 /data/hongzefu/robomme2/data/logs/tbp_formal_jobs.txt（35 条：10 基础 seed、23 个 OOD 配方各一格、2 条 ICL 换示范检验），
  来源 /data/hongzefu/robomme2/data/docs/take_belt_pick/recording_matrix.json（录制前锁定，所有尝试都保留、不按结果挑选）。
- 启动：tmux 会话 cc-tbp-formal 跑 /data/hongzefu/robomme2/data/logs/tbp_formal.sh：先打印 CODE_COMMIT 与 src/configs 脏文件数，
  再 xargs -P 4 并发调用 tbp_formal_job.sh（每条独立 --cache-root、GPU 按名字哈希分到 0/1、日志 tbpF_<name>.log、结束打印 JOB <name> EXIT=<code>），最后 ALL_DONE；
  外层 tee 到 tbp_formal.log 并追加 EXIT_CODE=。
- generate.py：每条录制 capture + 三种动作导出与重放，各自新进程；失败保留 failure.txt；成功写 COMPLETE。输出目录默认 data_local/tasks/novel_task/conveyor/take_belt_pick/base|ood/<recipe>/seed<N>_<UTC>/（新建，不覆盖）。
- 监听：Monitor tail -F tbp_formal.log 过滤 JOB|ALL_DONE|EXIT_CODE=|Traceback；录制期间不改任何被 import 的代码（此前一次调通因中途改代码被框架拒绝保存）。
- 之前调通：同一代码系（v1/v2 判据）共 20 余条全部 COMPLETE、三模式 verified，含 4 路并发；physics_belt_speed_drastic 只能用可行 seed（矩阵给 seed 7，截止 10.3 s ≥ 6.5 s 预算）。
请审：机制是否实测清楚、是否逐段落盘、有无竞态（并发写同一目录、缓存、GPU 显存/CPU 过载）、有无外部打断、矩阵是否有 seed/配方不可行、是否有更简单可靠的做法。
可读上述文件和 tools/tasks/generate.py、src/robomme2/tasks/pipeline.py。输出 finding 列表，最后一行 PRE_RUN_VERDICT=PASS 或 FAIL。
