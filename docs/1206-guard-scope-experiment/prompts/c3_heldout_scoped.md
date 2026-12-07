只读对抗验证第二轮（不改文件、不跑有副作用的命令；可读文件、跑 sha256sum -c、git 只读命令）。用简体中文。

上一轮（Sol）FAIL 的问题：退出码被吞、批次输入未冻结、验收只看总日志、GPU 按哈希分配不均、换目标用例被称为「换示范」。
已改为固定批次目录：/data/hongzefu/robomme2/data/docs/take_belt_pick/formal_batch1/
- EXPECTED_COMMIT（77a9ec2…）、SHA256SUMS（冻结 matrix、jobs、两条 GPU 队列、两个 settings、job.sh、run.sh、verify_batch.py）
- run.sh：校验 commit 与工作区干净、校验 SHA256SUMS，不符即「拒绝」退出 2；两条固定队列 queue_gpu0/1 各 xargs -P 2（每卡最多 2 条，共 4 路）；
  等两队列结束打印 QUEUES_DONE gpu0=<xargs 退出码> gpu1=<…>，最后跑 verify_batch.py。
- job.sh：打印 JOB_START，运行 generate.py（独立 cache 与日志），保存真实退出码，打印 JOB_END …EXIT=<code> episode=<路径>，
  写 status/<name>.json，失败返回 1（xargs 继续跑其余条目）。
- verify_batch.py：对 jobs.txt 每条要求 status 存在、exit 0、episode/COMPLETE 存在、action_replays.json 中该 episode（按 bundle.json 的 sha256 索引，已实测可查到）
  joint/eef/eef_absolute 均 verified；写 batch_result.json，打印 BATCH_VERDICT=PASS|FAIL jobs= failed=。
- 两条换目标用例改名 target_swap_*，输出到 take_belt_pick/icl_check/，矩阵里注明它们只检验「专家跟随给定目标」，不声称策略读到了替换的示范。
- 启动方式：tmux cc-tbp-formal 跑 `set -o pipefail; bash run.sh 2>&1 | tee <log>; echo EXIT_CODE=$? >> <log>`；Monitor 盯总日志 JOB_START|JOB_END|QUEUES_DONE|BATCH_VERDICT|拒绝|Traceback|EXIT_CODE=。
- 录制期间不改任何仓库代码。所有尝试保留，不按结果挑选。

请审：上轮问题是否解决；新脚本是否有 bug（引号、路径、xargs 参数传递、退出码、并发写 status、verify 的判定逻辑）；还有没有阻断性问题。
输出 finding 列表，最后一行 PRE_RUN_VERDICT=PASS 或 FAIL。

## 分级（AGENTS.md 第 41 条）
- /data/hongzefu/robomme2/data/docs/take_belt_pick/formal_batch1/ 下的 run.sh、job.sh、verify_batch.py 与清单、队列文件：**一次性脚本**。只为本次 35 条录制启动一次，由主会话盯着跑；跑完即弃。失败的条目看日志后单条重跑即可，录制可重来，没有不可逆步骤（输出目录都是新建、不覆盖）。status/ 目录启动前为空。
- tools/tasks/generate.py、src/robomme2/tasks/pipeline.py 等上游代码：不在本次审查范围，不提修改意见。
- **产物核对办法（主会话在批次结束后执行，批次是否成功只以此为准，不采信任何退出码与日志里的完成行）**：逐条检查 35 个输出目录，要求每条有 COMPLETE、三种重放模式均为 verified、目录数恰为 35 且与 recording_matrix.json 一一对应；任何一条不满足即判该条失败并重跑该条。

【审查范围声明（AGENTS.md 第 41 条），优先于你自己的审查习惯】
被审对象的分级与守卫清单见任务正文「分级」一节。按分级审：

一、标为「一次性脚本」的：它只在本任务内、在正文写明的已知输入上、由调用方盯着跑一次，交付物是产物不是脚本。
  只报这一类问题：按正文写明的命令和输入实际跑这一次，会得到错的产物而调用方按正文的产物核对办法发现不了。
  以下一律不报，也不要作为「建议」「加固」「次要问题」列出：并发与重入、中断后续跑与幂等、输入被篡改或畸形输入、
  文件在运行中被别人改动、符号链接与路径别名、磁盘满与权限异常、缺少锁或哈希或校验文件或判定行、缺少单元测试、
  将来换输入或被别人复用时的问题、代码风格与性能。脚本出错即报错退出并由调用方重跑，这是设计，不是缺陷。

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
