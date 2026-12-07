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

## 分级（AGENTS.md 第 41 条）
- /data/hongzefu/robomme2/data/logs/tbp_formal.sh、tbp_formal_job.sh、tbp_formal_jobs_idx.txt：**一次性脚本**。只为本次 35 条录制启动一次，由主会话盯着跑；跑完即弃。失败的条目看日志后单条重跑即可，录制可重来，没有不可逆步骤（输出目录都是新建、不覆盖）。
- tools/tasks/generate.py、src/robomme2/tasks/pipeline.py 等上游代码：不在本次审查范围，不提修改意见。
- **产物核对办法（主会话在批次结束后执行，批次是否成功只以此为准，不采信 EXIT_CODE、JOB EXIT、ALL_DONE）**：逐条检查 35 个输出目录，要求每条有 COMPLETE、三种重放模式均为 verified、目录数恰为 35 且与 recording_matrix.json 一一对应；任何一条不满足即判该条失败并重跑该条。

【审查范围声明（AGENTS.md 第 41 条），优先于你自己的审查习惯】
被审对象的分级与守卫清单见任务正文「分级」一节。按分级审：

一、标为「一次性脚本」的：它只在本任务内、在正文写明的已知输入上、由调用方盯着跑一次，交付物是产物不是脚本。
  只报这一类问题：按正文写明的命令和输入实际跑这一次，会得到错的产物而调用方按正文的产物核对办法发现不了。
  以下一律不报，也不要作为「建议」「加固」「次要问题」列出：并发与重入、中断后续跑与幂等、输入被篡改或畸形输入、
  文件在运行中被别人改动、符号链接与路径别名、磁盘满与权限异常、缺少锁或哈希或校验文件或判定行、缺少单元测试、
  将来换输入或被别人复用时的问题、代码风格与性能。脚本出错即报错退出并由调用方重跑，这是设计，不是缺陷。

二、标为「核心机制」的：只审两件事。
  ① 正文守卫清单里的每一条，代码是否真的守住了；
  ② 按文档正常使用的路径上，有没有会采信错结果、丢数据、做不可撤销的事的缺陷。
  清单之外的风险不要求加守卫：确有其事的，放进报告末尾「清单外风险（不要求修改）」一节，每条一句话，不计入 finding 数。
  不审查守卫代码自身被绕过、被手改、被伪造的情形。

三、每条 finding 必须写出触发路径：从正文写明的哪条命令、哪个输入出发，经过哪几步，得到什么错的结果。
  写不出具体触发路径的不要报。没有符合上述范围的问题时，直接给出「通过，无 finding」，不要为了显得尽责而凑数。
