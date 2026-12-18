# Claude Code · 技能和工具

## Skill 调用

- **有集群访问的环境**：查集群账户占用（GPU / 内存 / CPU 配额余量、谁在用、我的 job、PENDING、分区全局 GPU 占用）**一律先调全局 skill `greatlakes-usage`**（本仓库 [`skills/greatlakes-usage/`](../../skills/greatlakes-usage/) 为其正本，安装到 `~/.claude/skills/`），不要手搓 `ssh` + `squeue` / `sacctmgr` 拼答案。
- **无集群访问的环境**：没有集群账户可查，**禁止调用 `greatlakes-usage`**，也不得手搓 `ssh` + `squeue` / `sacctmgr` 去试探连接（`~/.ssh/config` 不存在，只会挂住或超时）；其余禁令见 `AGENTS.md` 第 8 条。用户问到集群时先说明当前环境无集群访问。工具不可用时如实说明，后续操作仍须在该任务授权与宿主权限内。
- 提交作业、占位 job、建 ControlMaster、Okta 验证方式等一切集群操作细节，按 `AGENTS.md` 第 8 条以 [`greatlakes.md`](../../greatlakes.md) 为权威源，本文件不复述。
- **发起 ssh 登录前必须先问用户用哪种验证方式**（6 位 TOTP 码填 `Okta passcode` prompt，或留空触发 push + 数字匹配），不要默认或复用上次选择。但先跑 `ssh -O check <SSH_HOST>`：ControlMaster 存活时直接复用、零认证，不必问。

## 浏览器与跨工具

- [第 26 条](../26.md)的电脑操作规则适用。先用已有连接器。需浏览时默认 Claude in Chrome，导航、开标签、点击及输入统一交独立 Opus。主会话可只读当前页。内置浏览器限用户点名、本项目 localhost 或检索 web agent（只读，可派 Haiku，见[第 26 条](../26.md)，2026-12-18）；需 Chrome 而 Chrome 不可用则报告并询问。电脑操作模型、权限及外发硬限制见[第 26 条](../26.md)及[第 30 条](../30.md)。
- 经 Claude 调用 Codex 先读[第 39 条](../39.md)，AWS 上拒绝调用。使用已安装技能前按[第 29 条](../29.md)核同版源，禁止据旧技能触发旧流程。需要使用集群时，`greatlakes.md` 指适用项目根的对应文件，项目明确禁集群的环境不开探测。
- **联网取证（2026-12-11 新增，[第 34 条](../34.md)的 Claude 落地）**：主代理不直接以 WebSearch／WebFetch 的返回作结论。联网取证派只读探索代理：已知来源直接读官方 API 或原文，不知来源时才用 WebSearch 找候选链接再读原文；交回原始字段或逐字短摘与出处。原文取不到即明示缺证据。Claude 的只读探索代理为 `haiku`，公开原文可用 `curl` 取逐字内容。只写成规则，不在配置里禁用这两个工具。检索默认代码路与 web agent 路双路，逐项交叉复核，按[第 26 条](../26.md)合并去重、标注来源（2026-12-18）。

[迁移依据与历史记录](../../docs/decisions/legacy.md#claude-宿主专节)。
