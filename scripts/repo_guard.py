#!/usr/bin/env python3
"""开工检查与提交后检查（AGENTS.md 第 29 条；只用 Python 标准库）。

三个子命令
==========
- ``start``：只读（唯一的网络操作是 fetch）。对当前仓库 ``git fetch --quiet``，对子模块 ``.agentmetarules``
  做 ``git fetch --quiet origin main``，输出三行判定：

    REPO_SYNC=OK|BEHIND n=|DIVERGED|NO_UPSTREAM|FETCH_FAIL|DETACHED|NOT_GIT [next=<路径>]
    PUSH_STATE=CLEAN|AHEAD n=|EXEMPT reason=sub_worktree|no_upstream|hold
    RULES_SYNC=OK|BEHIND n=|NO_SUBMODULE|NOT_ONBOARDED

  环境变量 ``AMR_HOOK_JSON=1`` 时改为输出一份 Claude Code SessionStart 钩子 JSON：判定行原样放进
  ``hookSpecificOutput.additionalContext``；RULES_SYNC 为 NO_SUBMODULE／NOT_ONBOARDED（且仓库根不是正本本身）时
  另带 ``systemMessage`` 给用户看的未接入警告。JSON 模式设 45 秒总截止时间（钩子 timeout 60 秒）：每次 git
  调用用剩余预算作超时，fetch 另给本地检查预留时间，预算不够就跳过（记为 FETCH_FAIL／fetch=fail），本地检查
  超时输出 GUARD_ERROR；都仍是合法 JSON。没有该变量时输出与原来逐字节相同。

- ``fix``：agent 在开工第一步执行。先查 HOLD 标记文件与 detached，再依次：① 落后时 ``git merge --ff-only @{u}``；
  ② 领先且有 upstream 时裸 ``git push``；③ 有标记块但没有子模块时 ``git submodule add -b main <url> .agentmetarules``；
  ④ ``git submodule update --init --remote .agentmetarules``；⑤ 用子模块里的 ``sync_rules.py self-apply``；
  ⑥ 有变化就逐个路径 ``git add`` 规则文件并提交，有 upstream 就推送。末行 ``GUARD_FIX=PASS|STOP reason=…``。
- ``post-commit``：PostToolUse hook。从 stdin 读 hook 输入 JSON，命令匹配 ``\\bgit\\b[^|;&]*\\bcommit\\b`` 时才检查
  是否有未推送的 commit，有就输出 additionalContext 提醒；不匹配立即退出，不 fetch。
- ``baseline``：SessionStart hook（第 29 条「规则更新后开新会话」）。从 stdin 读 session_id、cwd、source、
  transcript_path，对规则集合（全局 CLAUDE.md、cwd 向上各级 CLAUDE.md／CLAUDE.local.md／AGENTS.md 及其 @ 引用、
  .agentmetarules gitlink、settings.json、技能头部、正本规则正文）算指纹，写
  ``$CLAUDE_CONFIG_DIR/state/amr-sessions/<session_id>.json``；已有同 id 基线不覆盖；resume／clear／compact
  无基线时按 transcript 首条时间回推；顺手删 90 天前的基线。
- ``stale-check --event prompt|tool``：UserPromptSubmit／PreToolUse（Edit|Write|NotebookEdit）hook。对比基线与当前
  指纹，规则变过时 prompt 事件提醒（systemMessage + additionalContext），tool 事件对正本、正本 worktree、
  交接目录以外的目标输出 permissionDecision=deny。无事输出 ``{}``。

  这两个子命令总预算 3 秒；任何异常、超时、参数错误都输出合法 JSON（additionalContext 一行 GUARD_ERROR=），
  不 deny、不出 systemMessage，退出码 0。

安全约束
========
- 任何异常都只输出一行 ``GUARD_ERROR=<简述>``，退出码恒为 0，绝不阻断会话（红线 R6）。
- 所有 git 调用带超时：fetch 等网络操作 20 秒，其余 10 秒。
- 不 rebase、不 merge 非快进、不 ``--force``、不 ``reset``；被拒即停（K5、K6、R3）。
- 豁免：分支名匹配 ``worktree-agent-*``（子代理 worktree）、当前分支没有 upstream、存在
  ``$(git rev-parse --git-dir)/AGENTMETARULES_HOLD``（合并后审查 FAIL 或冻结期，由主会话写入与删除）。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import fnmatch
import glob
import hashlib
import json
import os
import re
import select
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from typing import Dict, List, Optional, Tuple

#: 正本仓库 HTTPS 地址（公开仓库，fetch 不需要凭据）；测试可用环境变量 AGENTMETARULES_URL 覆盖。
DEFAULT_URL = "https://github.com/hongzefu/AgentMetaRules-hongzefu.git"
#: 子模块跟踪的正本分支。
CANON_BRANCH = "main"
#: 子模块目录（相对仓库根）。
SUBMODULE_PATH = ".agentmetarules"
#: 根目录规则文件（与 sync_rules.py 自同步模式的固定映射一致）。
RULE_FILES = ("AGENTS.md", "CLAUDE.md", "greatlakes.md")
#: 「规则文件有别人的在途改动」检查的路径（三份 md 与 .gitmodules）。
RULES_DIRTY_PATHS = (".gitmodules",) + RULE_FILES
#: 本地 HOLD 标记文件名（位于 git-dir 内，不进版本库）。
HOLD_NAME = "AGENTMETARULES_HOLD"
#: 子代理 worktree 分支名模式。
SUB_WORKTREE_GLOB = "worktree-agent-*"
#: post-commit 过滤正则：命令里出现 git …… commit（中间不跨管道与命令分隔符）。
COMMIT_RE = re.compile(r"\bgit\b[^|;&]*\bcommit\b")
#: 根目录 md 里表示「已有标记块（项目副本格式）」的行：BEGIN 行带 src=。
#: 正本源文件的 BEGIN 行不带属性，不算——正本仓库自己不加子模块（红线 R1）。
MARKER_LINE_RE = re.compile(rb"^<!-- AGENTMETARULES:BEGIN common-[a-z]+ src=[0-9a-f]{40} ", re.M)

TIMEOUT_FETCH = 20  # 网络操作（fetch / push / 子模块 clone 与 update）
TIMEOUT_GIT = 10  # 其余 git 调用
TIMEOUT_APPLY = 120  # self-apply（uv 启动 + 读写三份文件）

#: 设为 "1" 时 start 输出 Claude Code SessionStart 钩子 JSON（systemMessage 给用户、additionalContext 给模型）。
HOOK_JSON_ENV = "AMR_HOOK_JSON"
#: JSON 钩子模式下 start 的总截止时间（秒；钩子 timeout 是 60 秒，留出 uv 启动与输出余量）。测试可用 AMR_HOOK_BUDGET 覆盖。
HOOK_BUDGET = 45.0
HOOK_BUDGET_ENV = "AMR_HOOK_BUDGET"
#: 当前生效的截止时间（time.monotonic()）；None 表示不设总预算（纯文本模式与 fix、post-commit）。
_DEADLINE: Optional[float] = None
#: 视为「未接入」、需要提醒用户的 RULES_SYNC 值。
UNONBOARDED = ("NO_SUBMODULE", "NOT_ONBOARDED")

CO_AUTHOR ="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"


class GuardStop(Exception):
    """fix 需要停下：reason 进 GUARD_FIX=STOP 判定行，output 是附在后面的 git 原文。"""

    def __init__(self, reason: str, output: str = ""):
        super().__init__(reason)
        self.reason = reason
        self.output = output


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------


def emit(line: str) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def _env() -> Dict[str, str]:
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    env["GIT_TERMINAL_PROMPT"] = "0"  # 需要凭据时直接失败，不挂住等输入
    return env


def git(args: List[str], cwd: str, timeout: int = TIMEOUT_GIT, extra_config: Optional[List[str]] = None
        ) -> subprocess.CompletedProcess:
    """执行一条 git 命令（文本模式、捕获输出、带超时）；超时抛 subprocess.TimeoutExpired。"""
    cmd = ["git"]
    for kv in extra_config or []:
        cmd += ["-c", kv]
    cmd += args
    if _DEADLINE is None:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, errors="backslashreplace",
                              timeout=timeout, env=_env())
    return _run_budgeted(cmd, cwd, timeout)


def _run_budgeted(cmd: List[str], cwd: str, timeout: float) -> subprocess.CompletedProcess:
    """总截止时间内执行（JSON 钩子模式）：超时取剩余预算；网络操作再预留一段给本地检查。

    预算不足时不启动、直接抛 TimeoutExpired；超时杀整个进程组，免得 git 的子进程占着管道让读取挂住。"""
    remaining = _DEADLINE - time.monotonic()
    if timeout >= TIMEOUT_FETCH:
        remaining -= _local_reserve()
    eff = min(float(timeout), remaining)
    if eff <= 0:
        raise subprocess.TimeoutExpired(cmd, 0)
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            errors="backslashreplace", env=_env(), start_new_session=True)
    try:
        out, err = proc.communicate(timeout=eff)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        proc.communicate()
        raise subprocess.TimeoutExpired(cmd, eff)
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


def _budget_total() -> float:
    try:
        return float(os.environ.get(HOOK_BUDGET_ENV) or HOOK_BUDGET)
    except ValueError:
        return float(HOOK_BUDGET)


def _local_reserve() -> float:
    """网络操作不得吃掉的、留给其后本地检查的时间：min(5 秒, 总预算的四分之一)。"""
    return min(5.0, _budget_total() / 4)


def git_out(args: List[str], cwd: str, timeout: int = TIMEOUT_GIT) -> Optional[str]:
    """成功返回去掉首尾空白的 stdout，失败返回 None。"""
    r = git(args, cwd, timeout)
    return r.stdout.strip() if r.returncode == 0 else None


def _raw(r: subprocess.CompletedProcess) -> str:
    return ((r.stdout or "") + (r.stderr or "")).strip()


def _url() -> str:
    return os.environ.get("AGENTMETARULES_URL") or DEFAULT_URL


def _file_proto_config(url: str) -> List[str]:
    """本地路径或 file:// 地址（测试用）需要放行 file 协议才能 submodule add / update。"""
    if url.startswith("file://") or url.startswith("/") or url.startswith("."):
        return ["protocol.file.allow=always"]
    return []


# ---------------------------------------------------------------------------
# 状态采集（start 与 fix 共用）
# ---------------------------------------------------------------------------


class State:
    """当前仓库的同步状态。"""

    def __init__(self) -> None:
        self.top: Optional[str] = None
        self.git_dir: Optional[str] = None
        self.branch: Optional[str] = None
        self.upstream: Optional[str] = None
        self.fetch_ok = True
        self.ahead = 0
        self.behind = 0
        self.dirty = 0
        self.hold: Optional[str] = None  # HOLD 文件内容（存在时）
        self.rules = "NO_SUBMODULE"
        self.rules_behind: Optional[int] = None
        self.rules_note = ""
        self.next_repo: Optional[str] = None  # 当前目录不是仓库时，下一层唯一一个已接入规则的仓库

    # 三行判定 -------------------------------------------------------------

    def repo_line(self) -> str:
        if self.top is None:
            return "REPO_SYNC=NOT_GIT" + (f" next={self.next_repo}" if self.next_repo else "")
        extra = f" dirty={self.dirty}"
        if self.branch is None:
            return "REPO_SYNC=DETACHED" + extra
        if self.upstream is None:
            return f"REPO_SYNC=NO_UPSTREAM branch={self.branch}" + extra
        tail = f" branch={self.branch} upstream={self.upstream}" + extra
        if not self.fetch_ok:
            return f"REPO_SYNC=FETCH_FAIL local_ahead={self.ahead} local_behind={self.behind}" + tail
        if self.ahead and self.behind:
            return f"REPO_SYNC=DIVERGED ahead={self.ahead} behind={self.behind}" + tail
        if self.behind:
            return f"REPO_SYNC=BEHIND n={self.behind}" + tail
        return "REPO_SYNC=OK" + tail

    def exempt_reason(self) -> Optional[str]:
        if self.branch is not None and fnmatch.fnmatchcase(self.branch, SUB_WORKTREE_GLOB):
            return "sub_worktree"
        if self.hold is not None:
            return "hold"
        if self.upstream is None:
            return "no_upstream"
        return None

    def push_line(self) -> str:
        reason = self.exempt_reason()
        if reason:
            return f"PUSH_STATE=EXEMPT reason={reason}"
        if self.ahead:
            return f"PUSH_STATE=AHEAD n={self.ahead} branch={self.branch}"
        return "PUSH_STATE=CLEAN"

    def rules_line(self) -> str:
        if self.rules == "BEHIND":
            n = "unknown" if self.rules_behind is None else str(self.rules_behind)
            return f"RULES_SYNC=BEHIND n={n}" + (f" {self.rules_note}" if self.rules_note else "")
        return f"RULES_SYNC={self.rules}" + (f" {self.rules_note}" if self.rules_note else "")

    def lines(self) -> List[str]:
        if self.top is None:
            return [self.repo_line()]
        return [self.repo_line(), self.push_line(), self.rules_line()]

    def print_lines(self) -> None:
        for ln in self.lines():
            emit(ln)


def _has_markers(top: str) -> bool:
    for f in RULE_FILES:
        try:
            with open(os.path.join(top, f), "rb") as fh:
                if MARKER_LINE_RE.search(fh.read()):
                    return True
        except OSError:
            continue
    return False


def _submodule_registered(top: str) -> bool:
    """.gitmodules 里是否已登记 .agentmetarules。"""
    if not os.path.isfile(os.path.join(top, ".gitmodules")):
        return False
    r = git(["config", "-f", ".gitmodules", "--get-regexp", r"^submodule\..*\.path$"], top)
    if r.returncode != 0:
        return False
    return any(line.split(" ", 1)[-1].strip() == SUBMODULE_PATH for line in r.stdout.splitlines())


def _hold_path(git_dir: str) -> str:
    return os.path.join(git_dir, HOLD_NAME)


def _next_onboarded_repo(cwd: str) -> Optional[str]:
    """当前目录不是 git 仓库时，看下一层：正好有一个已接入规则的仓库（有子模块或标记块，或正本本身）就返回它。"""
    try:
        entries = sorted(os.scandir(cwd), key=lambda e: e.name)
    except OSError:
        return None
    found = []
    for e in entries:
        if e.name.startswith(".") or not e.is_dir(follow_symlinks=False):
            continue
        p = e.path
        if not os.path.exists(os.path.join(p, ".git")):
            continue
        if (os.path.exists(os.path.join(p, SUBMODULE_PATH, ".git")) or _submodule_registered(p)
                or _has_markers(p) or _is_canon(p)):
            found.append(p)
    return found[0] if len(found) == 1 else None


def collect(cwd: str, do_fetch: bool = True) -> State:
    """采集状态；do_fetch=False 时不碰网络（post-commit 用）。"""
    st = State()
    top = git_out(["rev-parse", "--show-toplevel"], cwd)
    if not top:
        st.next_repo = _next_onboarded_repo(cwd)
        return st
    st.top = top
    gd = git_out(["rev-parse", "--absolute-git-dir"], top)
    st.git_dir = gd
    if gd and os.path.isfile(_hold_path(gd)):
        try:
            with open(_hold_path(gd), "r", encoding="utf-8", errors="backslashreplace") as fh:
                st.hold = fh.read()
        except OSError as exc:
            st.hold = f"（读取失败：{exc}）"
    st.branch = git_out(["symbolic-ref", "--short", "-q", "HEAD"], top) or None
    porcelain = git_out(["status", "--porcelain", "--ignore-submodules=dirty"], top)
    st.dirty = len([ln for ln in (porcelain or "").splitlines() if ln.strip()])
    if st.branch is not None:
        st.upstream = git_out(["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"], top) or None
    if st.upstream is not None:
        if do_fetch:
            try:
                st.fetch_ok = git(["fetch", "--quiet"], top, TIMEOUT_FETCH).returncode == 0
            except subprocess.TimeoutExpired:
                st.fetch_ok = False
        counts = git_out(["rev-list", "--left-right", "--count", "HEAD...@{u}"], top)
        if counts:
            a, b = counts.split()
            st.ahead, st.behind = int(a), int(b)
    _collect_rules(st, do_fetch)
    return st


def _collect_rules(st: State, do_fetch: bool) -> None:
    top = st.top
    sub = os.path.join(top, SUBMODULE_PATH)
    if os.path.exists(os.path.join(sub, ".git")):
        fetch_note = ""
        if do_fetch:
            try:
                ok = git(["fetch", "--quiet", "origin", CANON_BRANCH], sub, TIMEOUT_FETCH).returncode == 0
            except subprocess.TimeoutExpired:
                ok = False
            if not ok:
                fetch_note = "fetch=fail"
        n = git_out(["rev-list", "--count", f"HEAD..origin/{CANON_BRANCH}"], sub)
        if n is None:
            st.rules, st.rules_behind, st.rules_note = "BEHIND", None, ("reason=no_origin_main " + fetch_note).strip()
        elif int(n) == 0:
            st.rules, st.rules_note = "OK", fetch_note
        else:
            st.rules, st.rules_behind, st.rules_note = "BEHIND", int(n), fetch_note
        return
    if _submodule_registered(top):
        # 新 clone：.gitmodules 已登记但子模块目录未初始化，fix 的第 ④ 步会 --init。
        st.rules, st.rules_behind, st.rules_note = "BEHIND", None, "reason=uninitialized"
        return
    st.rules = "NOT_ONBOARDED" if _has_markers(top) else "NO_SUBMODULE"


# ---------------------------------------------------------------------------
# start
# ---------------------------------------------------------------------------


def _hook_json_mode() -> bool:
    """AMR_HOOK_JSON=1 时 start 输出 Claude Code SessionStart 钩子 JSON；否则维持纯文本三行。"""
    return os.environ.get(HOOK_JSON_ENV) == "1"


def _canon_root() -> str:
    """本脚本所在的正本根（scripts/ 的上一级）：未接入仓库的钩子走正本 clone 里的本脚本。"""
    return os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def _is_canon(top: str) -> bool:
    """仓库根就是正本本身（有 CLAUDE.global.md 与 scripts/sync_rules.py）。"""
    return (os.path.isfile(os.path.join(top, "CLAUDE.global.md"))
            and os.path.isfile(os.path.join(top, "scripts", "sync_rules.py")))


def onboard_warning(st: State) -> Optional[str]:
    """未接入的 git 仓库（RULES_SYNC=NO_SUBMODULE|NOT_ONBOARDED）返回给用户看的警告；其他情况返回 None。"""
    if st.top is None or st.rules not in UNONBOARDED or _is_canon(st.top):
        return None
    readme = os.path.join(_canon_root(), "README.md")
    return (f"⚠ 本仓库 {st.top} 未接入 AgentMetaRules（RULES_SYNC={st.rules}）。"
            f"按正本 README「接入新项目（三步）」接入：{readme}。")


def hook_json(context: str, warning: Optional[str]) -> str:
    out: Dict[str, object] = {}
    if warning:
        out["systemMessage"] = warning
    out["hookSpecificOutput"] = {"hookEventName": "SessionStart", "additionalContext": context}
    return json.dumps(out, ensure_ascii=False)


def _guard_error_line(exc: BaseException) -> str:
    if isinstance(exc, subprocess.TimeoutExpired):
        return f"GUARD_ERROR=timeout cmd={' '.join(map(str, exc.cmd))[:120]}"
    return f"GUARD_ERROR={type(exc).__name__}: {str(exc)[:160]}"


def cmd_start(args) -> None:
    if not _hook_json_mode():
        collect(os.getcwd(), do_fetch=True).print_lines()
        return
    # JSON 模式：设总截止时间（每次 git 调用用剩余预算作超时；fetch 超时记为 FETCH_FAIL／fetch=fail，
    # 本地检查超时走 GUARD_ERROR）；任何异常也要输出合法 JSON，GUARD_ERROR 行放进 additionalContext
    global _DEADLINE
    _DEADLINE = time.monotonic() + _budget_total()
    try:
        st = collect(os.getcwd(), do_fetch=True)
        text = hook_json("\n".join(st.lines()), onboard_warning(st))
    except Exception as exc:  # noqa: BLE001 —— R6：任何异常都不得阻断会话
        text = hook_json(_guard_error_line(exc), None)
    finally:
        _DEADLINE = None
    emit(text)


# ---------------------------------------------------------------------------
# fix
# ---------------------------------------------------------------------------


def _staged(top: str) -> List[Tuple[str, str]]:
    """已暂存条目 (状态字母, 路径)，不做重命名检测。"""
    r = git(["diff", "--cached", "--name-status", "--no-renames", "-z"], top)
    if r.returncode != 0:
        raise GuardStop("foreign_staged", _raw(r))
    parts = [p for p in r.stdout.split("\0") if p]
    out = []
    for i in range(0, len(parts) - 1, 2):
        out.append((parts[i], parts[i + 1]))
    return out


def _under(path: str, roots: List[str]) -> bool:
    for r in roots:
        r = r.rstrip("/")
        if path == r or path.startswith(r + "/"):
            return True
    return False


def _check_foreign_staged(top: str, removal_roots: List[str]) -> List[str]:
    """已暂存内容只允许是 --include-staged-removal 路径下的删除；返回这些删除路径。其他内容 → STOP foreign_staged。"""
    foreign, removals = [], []
    for status, path in _staged(top):
        if status == "D" and _under(path, removal_roots):
            removals.append(path)
        else:
            foreign.append(f"{status}\t{path}")
    if foreign:
        raise GuardStop("foreign_staged", "已暂存的其他内容：\n" + "\n".join(foreign))
    return removals


def _check_rules_dirty(top: str) -> None:
    r = git(["status", "--porcelain", "--", *RULES_DIRTY_PATHS], top)
    lines = [ln for ln in r.stdout.splitlines() if ln.strip()]
    if r.returncode != 0 or lines:
        raise GuardStop("rules_dirty", _raw(r))


def _status_sb(top: str) -> str:
    try:
        r = git(["status", "-sb"], top)
        return _raw(r)
    except Exception as exc:  # noqa: BLE001 —— 只是附带原文，失败不影响判定
        return f"（git status -sb 失败：{exc}）"


def _sync_rules_cmd(top: str) -> List[str]:
    script = os.path.join(top, SUBMODULE_PATH, "scripts", "sync_rules.py")
    uv = shutil.which("uv")
    if uv:
        return [uv, "run", "--no-project", "--quiet", "python", script, "self-apply", "--root", top]
    return [sys.executable, script, "self-apply", "--root", top]


def _self_apply(top: str) -> Tuple[int, str]:
    r = subprocess.run(_sync_rules_cmd(top), cwd=top, capture_output=True, text=True, errors="backslashreplace",
                       timeout=TIMEOUT_APPLY, env=_env())
    return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()


def _sub_head(top: str) -> Optional[str]:
    sub = os.path.join(top, SUBMODULE_PATH)
    if not os.path.exists(os.path.join(sub, ".git")):
        return None
    return git_out(["rev-parse", "HEAD"], sub)


def _commit_message(prefix: str, before: Optional[str], after: Optional[str], changed: List[str],
                    sync_summary: str, removal_roots: List[str], rules_changed: bool) -> str:
    short = (after or "-")[:7]
    if rules_changed:
        subject = f"{prefix} 规则子模块更新到 {short}"
    else:
        # 规则已一致、只有 --include-staged-removal 的删除要提交
        subject = f"{prefix} 规则子模块已是 {short}，删除 {', '.join(removal_roots)}"
    body = [
        subject,
        "",
        "由 repo_guard.py fix 自动生成（AGENTS.md 第 29 条开工检查）。",
        "",
        f"子模块 {SUBMODULE_PATH} 前：{before or '无（首次接入）'}",
        f"子模块 {SUBMODULE_PATH} 后：{after or '-'}",
        "",
        "改动文件：",
        *[f"  {c}" for c in changed],
        "",
        sync_summary or "SYNC_SUMMARY=-（本次未执行 self-apply）",
        "",
        CO_AUTHOR,
        "",
    ]
    return "\n".join(body)


def _fix(args, st: State) -> None:
    top = st.top
    removal_roots = list(args.include_staged_removal or [])

    if st.branch is None:
        raise GuardStop("detached", _status_sb(top))
    if st.upstream is not None and st.fetch_ok and st.ahead and st.behind:
        raise GuardStop("diverged", _status_sb(top))
    _check_rules_dirty(top)
    _check_foreign_staged(top, removal_roots)

    # ① 落后 → 只快进
    if st.upstream is not None and st.behind:
        r = git(["merge", "--ff-only", "@{u}"], top)
        if r.returncode != 0:
            raise GuardStop("ff_refused", _raw(r))
        emit(f"GUARD_STEP=ff_merge behind={st.behind} PASS")
        # 快进可能带进远端已登记的 .gitmodules 与子模块 gitlink，重采规则状态再走后续子模块步骤
        _collect_rules(st, do_fetch=False)
    # ② 领先且有 upstream → 补推
    if st.upstream is not None and st.ahead:
        r = git(["push"], top, TIMEOUT_FETCH)
        if r.returncode != 0:
            raise GuardStop("push_rejected", _raw(r))
        emit(f"GUARD_STEP=push ahead={st.ahead} PASS")

    sync_summary = ""
    before = _sub_head(top)
    url = _url()
    cfg = _file_proto_config(url)
    sub_needed = st.rules in ("NOT_ONBOARDED", "OK", "BEHIND")
    if sub_needed:
        # ③ 有标记块但还没有子模块 → 接入
        if st.rules == "NOT_ONBOARDED":
            r = git(["submodule", "add", "-b", CANON_BRANCH, url, SUBMODULE_PATH], top, TIMEOUT_FETCH, cfg)
            if r.returncode != 0:
                raise GuardStop("submodule_add_failed", _raw(r))
            emit(f"GUARD_STEP=submodule_add url={url} PASS")
        # ④ 子模块切到 origin/main 最新
        r = git(["submodule", "update", "--init", "--remote", SUBMODULE_PATH], top, TIMEOUT_FETCH, cfg)
        if r.returncode != 0:
            raise GuardStop("submodule_update_failed", _raw(r))
        after_update = _sub_head(top)
        emit(f"GUARD_STEP=submodule_update sha={after_update} PASS")
        # ⑤ self-apply
        rc, out = _self_apply(top)
        for ln in out.splitlines():
            if ln.startswith("SYNC_SUMMARY="):
                sync_summary = ln
        if rc not in (0, 3):
            raise GuardStop("self_apply_failed", out)
        emit(f"GUARD_STEP=self_apply rc={rc} {sync_summary or 'SYNC_SUMMARY=-'}")
    after = _sub_head(top)

    # ⑥ 有变化就逐个路径 git add，再提交
    rules_changed = False
    if sub_needed:
        paths = [".gitmodules", SUBMODULE_PATH, *RULE_FILES]
        for p in paths:
            if not os.path.exists(os.path.join(top, p)):
                continue
            r = git(["status", "--porcelain", "--", p], top)
            if r.stdout.strip():
                ra = git(["add", "--", p], top)
                if ra.returncode != 0:
                    raise GuardStop("add_failed", _raw(ra))
                rules_changed = True
    staged_all = _staged(top)
    removals = [p for s_, p in staged_all if s_ == "D" and _under(p, removal_roots)]
    if not staged_all:
        st2 = collect(top, do_fetch=False)
        emit(st2.push_line())
        emit("GUARD_FIX=PASS commit=none")
        return
    changed = [f"{s}\t{p}" for s, p in staged_all]
    if not rules_changed and not removals:
        raise GuardStop("foreign_staged", "已暂存的其他内容：\n" + "\n".join(changed))
    msg = _commit_message(args.subject_prefix, before, after, changed, sync_summary, removal_roots, rules_changed)
    fd, msg_path = tempfile.mkstemp(prefix="repo_guard_msg_", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(msg)
        r = git(["commit", "--quiet", "-F", msg_path], top)
    finally:
        try:
            os.unlink(msg_path)
        except OSError:
            pass
    if r.returncode != 0:
        raise GuardStop("commit_failed", _raw(r))
    sha = git_out(["rev-parse", "HEAD"], top)
    emit(f"GUARD_STEP=commit sha={sha} files={len(changed)} PASS")
    if st.upstream is None:
        emit("PUSH_STATE=EXEMPT reason=no_upstream")
        emit(f"GUARD_FIX=PASS commit={sha} push=pending_user")
        return
    r = git(["push"], top, TIMEOUT_FETCH)
    if r.returncode != 0:
        raise GuardStop("push_rejected", _raw(r))
    emit("PUSH_STATE=CLEAN")
    emit(f"GUARD_FIX=PASS commit={sha} push=done")


def cmd_fix(args) -> None:
    st = collect(os.getcwd(), do_fetch=True)
    st.print_lines()
    if st.top is None:
        return
    if st.hold is not None:
        # HOLD：不提交、不推送、不快进，只输出三行判定和文件内容
        emit(f"HOLD_FILE={_hold_path(st.git_dir)}")
        for ln in st.hold.splitlines():
            emit(f"HOLD: {ln}")
        return
    if st.exempt_reason() == "sub_worktree":
        # 子代理 worktree：不提交、不推送
        return
    try:
        _fix(args, st)
    except GuardStop as stop:
        emit(f"GUARD_FIX=STOP reason={stop.reason}")
        if stop.output:
            for ln in stop.output.splitlines():
                emit(f"GIT: {ln}")
        if stop.reason not in ("detached",):
            for ln in _status_sb(st.top).splitlines():
                emit(f"STATUS: {ln}")


# ---------------------------------------------------------------------------
# post-commit
# ---------------------------------------------------------------------------


def cmd_post_commit(args) -> None:
    raw = sys.stdin.read()
    try:
        data = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        return
    if not isinstance(data, dict) or data.get("tool_name") != "Bash":
        return
    tool_input = data.get("tool_input") or {}
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str) or not COMMIT_RE.search(command):
        return
    st = collect(os.getcwd(), do_fetch=False)
    if st.top is None or st.exempt_reason() in ("sub_worktree", "hold"):
        return
    if st.upstream is None or st.ahead <= 0:
        return
    msg = f"PUSH_STATE=AHEAD n={st.ahead} branch={st.branch}：按第 29 条立即 git push"
    emit(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": msg}},
                    ensure_ascii=False))


# ---------------------------------------------------------------------------
# baseline / stale-check（第 29 条「规则更新后开新会话」，2026-12-12 新增）
# ---------------------------------------------------------------------------

#: 两个子命令的总预算（秒；钩子 timeout 10 秒含 uv 启动）。测试可用 AMR_STALE_BUDGET 覆盖。
STALE_BUDGET = 3.0
STALE_BUDGET_ENV = "AMR_STALE_BUDGET"
#: 基线保留天数（baseline 运行时删更旧的）。
BASELINE_KEEP_DAYS = 90
#: @ 引用递归层数上限（与 Claude Code 导入行为一致）。
IMPORT_DEPTH = 5
#: cwd 向上每一级计入的规则文件。
PROJECT_RULE_NAMES = ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md")
#: 基线文件名用的 session_id 白名单（防路径穿越）。
SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9._-]{0,199}$")
#: 行首 @ 引用。
IMPORT_RE = re.compile(r"^@(\S+)")
#: 代码围栏（围栏内的 @ 行不算引用）。
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
#: 子命令事件 → 钩子事件名。
HOOK_EVENTS = {"baseline": "SessionStart", "prompt": "UserPromptSubmit", "tool": "PreToolUse"}
#: 指纹键前缀与 gitlink 键。
SKILL_KEY = "skill-head:"
GITLINK_KEY = "gitlink"
#: 回推时会重读规则的 SessionStart source。
BACKFILL_SOURCES = ("resume", "clear", "compact")


def _stale_budget() -> float:
    try:
        return float(os.environ.get(STALE_BUDGET_ENV) or STALE_BUDGET)
    except ValueError:
        return STALE_BUDGET


def _check_budget() -> None:
    if _DEADLINE is not None and time.monotonic() > _DEADLINE:
        raise subprocess.TimeoutExpired(["stale-check", "budget"], _stale_budget())


def _config_dir() -> str:
    return os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude")


def _state_dir() -> str:
    return os.path.join(_config_dir(), "state", "amr-sessions")


def _handoff_dir() -> str:
    return os.path.join(_config_dir(), "handoff")


#: 「确实不存在」的读取错误：算正常缺项；其他 OSError 一律抛出，走 K5 放行（不把读不了当成规则变了）。
_MISSING_ERRORS = (FileNotFoundError, NotADirectoryError)
#: 分块读的块大小；transcript 最多读的字节数；技能头部最多读的行数；单行读取上限。
READ_CHUNK = 1 << 20
TRANSCRIPT_MAX_BYTES = 1 << 20
SKILL_HEAD_MAX_LINES = 200
LINE_MAX_BYTES = 1 << 16
#: git ls-tree 输出这些错误时算「非 git 仓库／还没有首个提交」（LC_ALL=C 下的原文）。
_GIT_ABSENT_ERRORS = ("not a git repository", "Not a valid object name HEAD", "not a tree object",
                      "ambiguous argument 'HEAD'")


def _parse_imports(path: str) -> List[str]:
    """行首 ``@<路径>`` 引用（代码围栏内的不算）；相对路径按引用文件所在目录解析，``~`` 展开。"""
    lines: List[str] = []
    try:
        with open(path, "rb") as fh:
            while True:
                _check_budget()
                chunk = fh.read(READ_CHUNK)
                if not chunk:
                    break
                lines.append(chunk.decode("utf-8", errors="replace"))
    except _MISSING_ERRORS:
        return []
    refs, fence = [], None
    for ln in "".join(lines).splitlines():
        m = FENCE_RE.match(ln)
        if m:
            mark = m.group(1)
            if fence is None:
                fence = mark[0]
            elif mark[0] == fence:
                fence = None
            continue
        if fence is not None:
            continue
        m = IMPORT_RE.match(ln)
        if not m:
            continue
        ref = os.path.expanduser(m.group(1))
        if not os.path.isabs(ref):
            ref = os.path.join(os.path.dirname(path), ref)
        refs.append(ref)
    return refs


def _is_regular_file(p: str) -> bool:
    """存在且是普通文件 → True；确实不存在 → False；其他 stat 错误（如权限）抛出。"""
    try:
        st = os.stat(p)
    except _MISSING_ERRORS:
        return False
    return stat.S_ISREG(st.st_mode)


def rule_sources(cwd: str) -> Dict[str, Tuple[str, str]]:
    """K2 规则集合：{指纹键: (realpath, kind)}，kind 为 file 或 skill（只取头部）。gitlink 另算。"""
    cfg = _config_dir()
    out: Dict[str, Tuple[str, str]] = {}

    def add(p: str, kind: str = "file") -> bool:
        rp = os.path.realpath(p)
        if not _is_regular_file(rp):
            return False
        key = (SKILL_KEY if kind == "skill" else "") + rp
        if key in out:
            return False
        out[key] = (rp, kind)
        return True

    # ① 全局 CLAUDE.md；② cwd 向上到根每一级的三种文件；①② 的 @ 引用递归至多 5 层
    roots = [os.path.join(cfg, "CLAUDE.md")]
    d = os.path.abspath(cwd)
    while True:
        roots += [os.path.join(d, n) for n in PROJECT_RULE_NAMES]
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    queue = [(p, 0) for p in roots]
    while queue:
        _check_budget()
        p, depth = queue.pop(0)
        if not add(p) or depth >= IMPORT_DEPTH:
            continue
        queue += [(r, depth + 1) for r in _parse_imports(p)]
    # ④ settings.json；⑤ 技能头部
    add(os.path.join(cfg, "settings.json"))
    for p in sorted(glob.glob(os.path.join(cfg, "skills", "*", "SKILL.md"))):
        add(p, "skill")
    # ⑥ 本机正本 clone 的规则正文
    canon = _canon_root()
    add(os.path.join(canon, "AGENTS.md"))
    add(os.path.join(canon, "CLAUDE.md"))
    for p in sorted(glob.glob(os.path.join(canon, "rules", "**", "*.md"), recursive=True)):
        add(p)
    return out


def _skill_head(data: bytes) -> bytes:
    """首个 ``---`` 行到第二个 ``---`` 行之间的文本；没有就为空。"""
    lines = data.splitlines(keepends=True)
    idx = [i for i, ln in enumerate(lines) if ln.strip() == b"---"][:2]
    if len(idx) < 2:
        return b""
    return b"".join(lines[idx[0] + 1:idx[1]])


def _read_skill_head(path: str) -> bytes:
    """逐行只读到第二个 ``---`` 行（至多 200 行），不读技能正文。"""
    lines: List[bytes] = []
    dashes = 0
    with open(path, "rb") as fh:
        for _ in range(SKILL_HEAD_MAX_LINES):
            _check_budget()
            ln = fh.readline(LINE_MAX_BYTES)
            if not ln:
                break
            lines.append(ln)
            if ln.strip() == b"---":
                dashes += 1
                if dashes >= 2:
                    break
    return _skill_head(b"".join(lines))


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            _check_budget()
            chunk = fh.read(READ_CHUNK)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _gitlink(cwd: str) -> Optional[str]:
    """③ 所在仓库记录的 .agentmetarules gitlink（按仓库根取；不读子模块目录）。

    非 git 仓库、还没有首个提交、确实没有该 gitlink → None；其他 git 错误抛出（K5 放行）。"""
    if not os.path.isdir(cwd):
        return None
    r = git(["ls-tree", "--full-tree", "HEAD", SUBMODULE_PATH], cwd)
    if r.returncode != 0:
        err = (r.stderr or "").strip()
        if any(e in err for e in _GIT_ABSENT_ERRORS):
            return None
        raise RuntimeError(f"git ls-tree rc={r.returncode}: {err[:120]}")
    for ln in r.stdout.splitlines():
        meta = ln.split("\t", 1)[0].split()
        if len(meta) == 3 and meta[0] == "160000":
            return meta[2]
    return None


def fingerprint(cwd: str) -> Tuple[Dict[str, str], Dict[str, float]]:
    """返回 (指纹 {键: sha256}, mtime {键: 秒})；gitlink 只进指纹。

    文件在列出后、读取前被删掉算正常缺项；其他读取错误抛出（K5 放行，不当成规则变更）。"""
    fp: Dict[str, str] = {}
    mt: Dict[str, float] = {}
    for key, (p, kind) in rule_sources(cwd).items():
        _check_budget()
        try:
            m = os.stat(p).st_mtime
            if kind == "skill":
                digest = hashlib.sha256(_read_skill_head(p)).hexdigest()
            else:
                digest = _sha256_file(p)
        except _MISSING_ERRORS:
            continue
        fp[key] = digest
        mt[key] = m
    gl = _gitlink(cwd)
    if gl:
        fp[GITLINK_KEY] = gl
    return fp, mt


_ISO_RE = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?(Z|[+-]\d\d:?\d\d)?$")


def _parse_iso(ts: str) -> Optional[float]:
    m = _ISO_RE.match(ts.strip())
    if not m:
        return None
    base = _dt.datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S")
    tz = m.group(3)
    if tz in (None, "Z"):
        off = _dt.timedelta(0)
    else:
        sign = -1 if tz[0] == "-" else 1
        hh, mm = int(tz[1:3]), int(tz[-2:])
        off = sign * _dt.timedelta(hours=hh, minutes=mm)
    frac = float(m.group(2)) if m.group(2) else 0.0
    return base.replace(tzinfo=_dt.timezone(off)).timestamp() + frac


def transcript_start(path: object) -> Optional[float]:
    """transcript（JSONL）首条带 timestamp 的记录时间：逐行读，读到即停，总共至多 1 MB；读不到返回 None。"""
    if not isinstance(path, str) or not path:
        return None
    try:
        fh = open(path, "rb")
    except OSError:
        return None  # 读不到 transcript：按计划放行（NO_BASELINE）
    with fh:
        total = 0
        while total < TRANSCRIPT_MAX_BYTES:
            _check_budget()
            ln = fh.readline(TRANSCRIPT_MAX_BYTES - total)
            if not ln:
                break
            total += len(ln)
            if not ln.endswith(b"\n") and total >= TRANSCRIPT_MAX_BYTES:
                break  # 截断的半行不解析
            try:
                rec = json.loads(ln.decode("utf-8", errors="replace"))
            except ValueError:
                continue
            ts = rec.get("timestamp") if isinstance(rec, dict) else None
            if isinstance(ts, str):
                t = _parse_iso(ts)
                if t is not None:
                    return t
    return None


def _read_hook_input() -> Dict[str, object]:
    raw = sys.stdin.read()
    data = json.loads(raw) if raw.strip() else {}
    if not isinstance(data, dict):
        raise ValueError("hook input is not a JSON object")
    return data


def _session_id(data: Dict[str, object]) -> Optional[str]:
    sid = data.get("session_id")
    return sid if isinstance(sid, str) and SESSION_ID_RE.match(sid) else None


def _input_cwd(data: Dict[str, object]) -> str:
    cwd = data.get("cwd")
    return cwd if isinstance(cwd, str) and cwd else os.getcwd()


def _baseline_path(sid: str) -> str:
    return os.path.join(_state_dir(), sid + ".json")


def _write_json_atomic(path: str, obj: object) -> None:
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False, indent=1, sort_keys=True)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _write_baseline(sid: str, cwd: str, source: str, fp: Dict[str, str], basis: str,
                    stale: Optional[List[str]] = None, stale_time: Optional[float] = None) -> None:
    rec: Dict[str, object] = {"created": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
                              "cwd": cwd, "source": source, "basis": basis, "fp": fp}
    if stale:
        rec["stale_at_start"] = True
        rec["stale_files"] = stale
        rec["stale_time"] = stale_time
    _check_budget()
    _write_json_atomic(_baseline_path(sid), rec)


def _cleanup_baselines() -> None:
    d = _state_dir()
    cutoff = time.time() - BASELINE_KEEP_DAYS * 86400
    try:
        names = os.listdir(d)
    except OSError:
        return
    for n in names:
        _check_budget()
        if not n.endswith(".json"):
            continue
        p = os.path.join(d, n)
        try:
            if os.stat(p).st_mtime < cutoff:
                os.unlink(p)
        except OSError:
            pass


def _back_infer(transcript_path: object, mt: Dict[str, float]) -> Optional[List[str]]:
    """时间回推：transcript 首条时间之后 mtime 变过的规则文件（列表，可能为空）；读不到 transcript 返回 None。"""
    t0 = transcript_start(transcript_path)
    if t0 is None:
        return None
    return sorted(k for k, m in mt.items() if m > t0)


def _ctx(event: str, text: str) -> Dict[str, object]:
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}


def _tilde(p: str) -> str:
    home = os.path.expanduser("~").rstrip("/")
    return "~" + p[len(home):] if home and (p == home or p.startswith(home + "/")) else p


def _label(key: str) -> str:
    if key == GITLINK_KEY:
        return f"子模块 {SUBMODULE_PATH}（gitlink）"
    if key.startswith(SKILL_KEY):
        return "技能头部 " + _tilde(key[len(SKILL_KEY):])
    return _tilde(key)


def _fmt_time(t: Optional[float]) -> str:
    if t is None:
        return "本会话启动后"
    try:
        from zoneinfo import ZoneInfo
        return _dt.datetime.fromtimestamp(t, ZoneInfo("America/New_York")).strftime("%Y-%m-%d %H:%M %Z")
    except Exception:  # noqa: BLE001 —— 没有时区库时退回本机时间
        return _dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")


def stale_message(changed: List[str], when: Optional[float]) -> str:
    shown = [_label(k) for k in changed[:6]]
    files = "、".join(shown) + (f" 等 {len(changed)} 个" if len(changed) > 6 else "")
    return (f"规则已于 {_fmt_time(when)} 更新：{files}。本会话加载的是旧规则：可以把本次规则更新收尾"
            f"（正本 {_tilde(_canon_root())} 内），其他改动写交接到 {_tilde(_handoff_dir())}/ 后在新会话做"
            f"（第 29 条「规则更新后开新会话」）。")


def _tool_target(data: Dict[str, object]) -> Optional[str]:
    ti = data.get("tool_input")
    if not isinstance(ti, dict):
        return None
    p = ti.get("file_path") or ti.get("notebook_path")
    if not isinstance(p, str) or not p:
        return None
    p = os.path.expanduser(p)
    if not os.path.isabs(p):
        p = os.path.join(_input_cwd(data), p)
    return os.path.realpath(p)


def exempt_target(target: str) -> bool:
    """K3、K4：正本、正本 .claude/worktrees、交接目录下的写入放行（realpath 判断，防 ../ 与软链逃逸）。"""
    canon = os.path.realpath(_canon_root())
    roots = [canon, os.path.realpath(os.path.join(canon, ".claude", "worktrees")), os.path.realpath(_handoff_dir())]
    return _under(target, roots)


def _baseline_body() -> Dict[str, object]:
    data = _read_hook_input()
    sid = _session_id(data)
    if sid is None:
        return {}
    _cleanup_baselines()
    if os.path.exists(_baseline_path(sid)):
        return {}  # 任何 source 都不覆盖已有基线
    cwd = _input_cwd(data)
    source = data.get("source") if isinstance(data.get("source"), str) else "startup"
    fp, mt = fingerprint(cwd)
    if source in BACKFILL_SOURCES:
        newer = _back_infer(data.get("transcript_path"), mt)
        if newer is None:
            return {}  # 读不到 transcript：不写基线，stale-check 时再回推或报 NO_BASELINE
        _write_baseline(sid, cwd, source, fp, "transcript", newer, max((mt[k] for k in newer), default=None))
    else:
        _write_baseline(sid, cwd, source, fp, "current")
    return {}


def _stale_body(event: str) -> Dict[str, object]:
    name = HOOK_EVENTS[event]
    data = _read_hook_input()
    sid = _session_id(data)
    if sid is None:
        return {}
    bpath = _baseline_path(sid)
    if os.path.exists(bpath):
        with open(bpath, "r", encoding="utf-8") as fh:
            base = json.load(fh)
        if base.get("stale_at_start"):
            changed = list(base.get("stale_files") or ["（启动时已判旧）"])
            when = base.get("stale_time")
        else:
            fp, mt = fingerprint(base.get("cwd") or _input_cwd(data))
            old = base.get("fp") or {}
            changed = sorted(k for k in set(old) | set(fp) if old.get(k) != fp.get(k))
            when = max((mt[k] for k in changed if k in mt), default=None)
    else:
        # 没有基线（如钩子装上前就开着的会话）：时间回推并补写基线
        cwd = _input_cwd(data)
        fp, mt = fingerprint(cwd)
        newer = _back_infer(data.get("transcript_path"), mt)
        if newer is None:
            return _ctx(name, "STALE_CHECK=NO_BASELINE") if event == "prompt" else {}
        when = max((mt[k] for k in newer), default=None)
        _write_baseline(sid, cwd, "no_baseline", fp, "transcript", newer, when)
        changed = newer
    if not changed:
        return {}
    msg = stale_message(changed, when if isinstance(when, (int, float)) else None)
    if event == "prompt":
        return {"systemMessage": "⚠ " + msg, "hookSpecificOutput": {"hookEventName": name, "additionalContext": msg}}
    target = _tool_target(data)
    if target is not None and exempt_target(target):
        return {}
    reason = msg + f" 本次写入目标 {_tilde(target) if target else '（未知）'} 不在正本、正本 worktree 或交接目录下，已拦下。"
    return {"hookSpecificOutput": {"hookEventName": name, "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def _guard_json(event: str, body) -> None:
    """3 秒预算内跑 body；任何异常、超时都输出合法 JSON（additionalContext 一行 GUARD_ERROR=），K5。"""
    global _DEADLINE
    _DEADLINE = time.monotonic() + _stale_budget()
    try:
        out = body()
        _check_budget()  # 输出决策前再查一次：超预算按 K5 放行
    except Exception as exc:  # noqa: BLE001 —— K5：任何异常都不得阻断会话
        out = _ctx(HOOK_EVENTS[event], _guard_error_line(exc).replace("\n", " "))
    finally:
        _DEADLINE = None
    emit(json.dumps(out, ensure_ascii=False))


def cmd_baseline(args) -> None:
    _guard_json("baseline", _baseline_body)


def cmd_stale_check(args) -> None:
    _guard_json(args.event, lambda: _stale_body(args.event))


def _hook_event_from_argv(argv: List[str]) -> Optional[str]:
    """参数错误时推断钩子事件（K5：baseline / stale-check 的参数错误也要输出合法钩子 JSON）。"""
    if not argv:
        return None
    if argv[0] == "baseline":
        return HOOK_EVENTS["baseline"]
    if argv[0] != "stale-check":
        return None
    for i, a in enumerate(argv):
        val = argv[i + 1] if a == "--event" and i + 1 < len(argv) else (a[8:] if a.startswith("--event=") else None)
        if val in ("prompt", "tool"):
            return HOOK_EVENTS[val]
    # 退而看 stdin 里的 hook_event_name（钩子总会写 stdin；手工在终端跑时不等输入）
    try:
        if sys.stdin is None or sys.stdin.isatty() or not select.select([sys.stdin], [], [], 0.5)[0]:
            return ""
        data = json.loads(sys.stdin.read() or "{}")
        ev = data.get("hook_event_name") if isinstance(data, dict) else None
        return ev if ev in (HOOK_EVENTS["prompt"], HOOK_EVENTS["tool"]) else ""
    except Exception:  # noqa: BLE001
        return ""


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="repo_guard.py", description="开工检查与提交后检查（AGENTS.md 第 29 条）。")
    sub = parser.add_subparsers(dest="cmd", required=True, metavar="子命令")
    p = sub.add_parser("start", help="只读检查（只 fetch），输出 REPO_SYNC / PUSH_STATE / RULES_SYNC 三行")
    p.set_defaults(func=cmd_start)
    p = sub.add_parser("fix", help="快进、补推、接入并更新子模块、self-apply、提交并推送")
    p.add_argument("--subject-prefix", default="docs:", help="迁移提交的 subject 前缀（默认 docs:，按仓库体例覆盖）")
    p.add_argument("--include-staged-removal", action="append", default=[], metavar="路径",
                   help="把该路径下已暂存的删除一并纳入本次提交（可重复）；其他已暂存内容存在时停下")
    p.set_defaults(func=cmd_fix)
    p = sub.add_parser("post-commit", help="PostToolUse hook：git commit 之后检查是否有未推送的 commit")
    p.set_defaults(func=cmd_post_commit)
    p = sub.add_parser("baseline", help="SessionStart hook：记录本会话启动时的规则指纹基线（第 29 条）")
    p.set_defaults(func=cmd_baseline)
    p = sub.add_parser("stale-check", help="UserPromptSubmit / PreToolUse hook：规则变过时提醒或拦下 Edit/Write")
    p.add_argument("--event", required=True, choices=("prompt", "tool"), help="prompt=UserPromptSubmit，tool=PreToolUse")
    p.set_defaults(func=cmd_stale_check)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, ValueError):
            pass
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        if exc.code not in (0, None):
            ev = _hook_event_from_argv(list(sys.argv[1:] if argv is None else argv))
            if ev is None:
                emit("GUARD_ERROR=bad_arguments")
            elif ev:
                emit(json.dumps(_ctx(ev, "GUARD_ERROR=bad_arguments"), ensure_ascii=False))
            else:
                # 推断不出钩子事件：输出空 JSON 放行，诊断只进 stderr（事件名填错会让宿主判钩子输出无效）
                sys.stderr.write("GUARD_ERROR=bad_arguments\n")
                emit("{}")
        return 0
    try:
        args.func(args)
    except subprocess.TimeoutExpired as exc:
        emit(f"GUARD_ERROR=timeout cmd={' '.join(map(str, exc.cmd))[:120]}")
    except Exception as exc:  # noqa: BLE001 —— R6：任何异常都不得阻断会话
        emit(f"GUARD_ERROR={type(exc).__name__}: {str(exc)[:160]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
