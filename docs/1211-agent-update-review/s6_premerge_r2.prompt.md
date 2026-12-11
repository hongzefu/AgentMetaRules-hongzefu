# 合并前审查第 2 轮：AgentMetaRules 第 42 条（每日更新 Claude/Codex CLI）

只读审查，不改文件、不跑有副作用的命令（不要执行 claude update / codex update / crontab 写入）。

- 仓库 worktree：/data/hongzefu/AgentMetaRules-hongzefu/.claude/worktrees/S6-agent-update
- REVIEW_BASE=56abc75aae09e0b9e0e00edb0d550ee27f2ba245
- REVIEW_TIP=2efb81d（`git diff 56abc75 2efb81d`；第 2 轮，第 1 轮修复见 `git diff 5b3bde0 2efb81d`）
- 改动：AGENTS.md 新增第 42 条；CLAUDE.global.md 摘录；CLAUDE.md、README.md 条号；新脚本 scripts/update_agent_clis.sh。

## 用户批准的方案
用户原话「然后更新现在的agentmetatrules 每天定期检查更新 claude和codex app和cli的后端都要更新」，确认「按方案做」。方案：claude update + codex update（Codex CLI 即 Codex app 服务器后端）；Claude 桌面 app 的服务器端后端 ~/.claude/remote/ 由 app 自管不碰；aspen、vail 用户 crontab 每天美东 04:37；Mac app 保持自动更新，Mac CLI 下次 Mac 会话装 launchd；AWS 不做；不杀不重启任何进程；日志 ~/.local/state/agent-update/<日期>.log，末行 AGENT_UPDATE=PASS|FAIL ...；失败只记日志不通知。

## 第 41 条分级与守卫清单
GUARD_SCOPE=SET core=1 oneoff=0 guards=4。update_agent_clis.sh 是核心机制，调用方：aspen、vail 的用户 crontab（`37 4 * * * bash /data/hongzefu/AgentMetaRules-hongzefu/scripts/update_agent_clis.sh >/dev/null 2>&1`），以及手动运行。
- G1：claude update 非 0 时仍跑 codex update，末行 FAIL 且写 claude=fail(<码>)；反之亦然。
- G2：命令不存在记 missing，不算 FAIL。
- G3：不含终止/重启进程的命令。
- G4：不用 set -e，末行总会写出；开头补 $HOME/.local/bin、/usr/local/bin 到 PATH。

## 只问两件事
1. 清单内每条守卫是否守住（只看清单场景）。
2. 沿实际调用路径（cron 在 aspen/vail 上以用户身份、极简环境运行；手动运行）走一遍：会不会采信错结果、丢数据、做不可撤销的事。另核对规则文字与用户方案是否一致、与现有条款（第 11、25、29、35、39 条等）有无冲突，摘录与 AGENTS.md 是否一致。

输出：每条 finding 写文件:行、触发路径（必须是本次实际运行或文档写明的正常用法）、后果；末行 `PRE_MERGE_REVIEW=PASS|FAIL findings=<n>`。
【审查范围声明（AGENTS.md 第 41 条），优先于你自己的审查习惯】
被审对象的分级与守卫清单见任务正文「分级」一节。按分级审：

一、标为「一次性脚本」的：它只在本任务内、在正文写明的已知输入上、由调用方盯着跑一次，交付物是产物不是脚本。
  只报这一类问题：按正文写明的命令和输入实际跑这一次，会得到错的产物而调用方按正文的产物核对办法发现不了。
  以下一律不报，也不要作为「建议」「加固」「次要问题」列出：并发与重入、中断后续跑与幂等、输入被篡改或畸形输入、
  文件在运行中被别人改动、符号链接与路径别名、磁盘满与权限异常、缺少锁或哈希或校验文件或判定行、缺少单元测试、
  将来换输入或被别人复用时的问题、代码风格与性能。脚本出错即报错退出并由调用方重跑，这是设计，不是缺陷。
  建议修法只写怎么把错的地方改对；不要建议往脚本里加检测、锁、清单、退出码传递。确需事后检查的，写成一条产物核对项。
  本节不适用于因不可逆而单独送审的那一步（删除或覆盖源数据、对外发送、无法重来的采集）：那一步按任务正文写明的第 37 条四点审——
  开始、结束、保存机制是否实测清楚；是否逐段落盘；有无外部打断；有无更简单可靠的做法。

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

## 第 1 轮已修的 4 条（请核对是否修妥，并检查修复本身有无新问题）
1. 删去“重连就换版本”的承诺，AGENT_UPDATE 只记 CLI，常驻后端以 appServerVersion 观测为准。
2. crontab 安装改为先确认 `crontab -l` 成功或 stderr 为 no crontab 才追加，其他失败停下保留原表。
3. 第 39 条首次调用前只 `codex update` 的流程列为第 42 条例外；skills/codex-call/SKILL.md 加括注。
4. 第 25 条全局摘录清单补第 42 条。
