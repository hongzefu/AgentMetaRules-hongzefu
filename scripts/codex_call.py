#!/usr/bin/env python3
"""Claude Code 调用本机 Codex CLI 的包装脚本（AGENTS.md 第 39 条，计划 1205-claude-codex-cli-plan.html 第二部分 1.1）。

只用标准库，经 ``uv run --no-project python scripts/codex_call.py <子命令> ...`` 运行。

子命令：
- ``models``：读 ``codex debug models`` 实时目录，打印三族各自选中的型号与 CLI 版本。
- ``run``：非交互（``codex exec --json``）起一次 review／think／explore／draw／build，绑定会话与轮次后核验；
  build 在 git worktree 里以 Auto Mode（``--approve-for-me``）起，注入 pre-push 钩子拦 push，
  起跑前后各拍一次 git 快照，输出 ``BUILD_SCOPE=PASS|FAIL ...``；
  ``--detach`` 时写 run.sh 放进 detached tmux，结束后由 ``collect`` 绑定与核验。
- ``tui``：交互界面方式起全部七个角色（2026-12-17 起含 explore、build），放进 detached tmux，不阻塞。
  ``run``／``resume`` 默认拒绝（``reason=role_mode detail=interactive_only``），设 ``CODEX_CALL_ALLOW_NONINTERACTIVE=1`` 才放行。
- ``collect``：绑定交互界面或 ``--detach`` 的调用，等该轮完成后取结果并核验。
- ``resume``：续接本脚本记录的非交互 review（重新显式传模型、强度、审批与只读沙箱）或 build（Auto Mode），核验新一轮。
- ``verify``：按 call.json 或按会话记录目录核验某一轮的模型、强度、沙箱、审批、工作目录与递归子代理。

可替换项（便于测试，单测里一律不起真实 codex 与 tmux）：
- ``--sessions-root`` 或环境变量 ``CODEX_CALL_SESSIONS_ROOT``：会话记录根，默认 ``$CODEX_HOME/sessions``（缺省 ``~/.codex/sessions``）；
- ``CODEX_CALL_CODEX_BIN``：codex 可执行文件，默认 ``codex``；
- ``CODEX_CALL_TMUX_BIN``：tmux 可执行文件，默认 ``tmux``；
- ``CODEX_CALL_TEMPLATES``：模板目录，默认脚本所在目录的 ``../templates``；
- ``CODEX_CALL_SYNC_TARGETS``：``sync-targets.json`` 路径，默认脚本所在目录的 ``../sync-targets.json``；
- ``CODEX_CALL_POLL``：轮询间隔秒数，默认 2；``CODEX_CALL_READ_RETRIES``：刚结束调用的读回重试次数，默认 5。

判定行与原因名的完整总表见 ``docs/claude-calls-codex.md``「判定行与原因名总表」。
任何路径都以一行具名判定结束；PASS 退出码 0，REFUSED 退出码 2，其余非 0。
``CODEX_CALL=STARTED`` 只是起跑提示（tui 与 --detach），不是判定。
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import fcntl
import json
import os
import re
import secrets
import shlex
import socket
import subprocess
import sys
import time
import traceback
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

SCRIPT_PATH = Path(__file__).resolve()
SCRIPT_DIR = SCRIPT_PATH.parent
REPO_ROOT = SCRIPT_DIR.parent

# 推理强度从低到高；比较「不低于」用这里的下标
EFFORT_ORDER = ["none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"]

# 角色矩阵（计划第一部分 3.1、第二部分 1.1）
# sandbox / approval 为 None 表示沿用用户的 config.toml，不传、不查
ROLES: Dict[str, Dict[str, Any]] = {
    "review": {"sandbox": "read-only", "approval": "never",
               "header": "standard", "schema": True},
    "think": {"sandbox": "read-only", "approval": "never",
              "header": "standard", "schema": False},
    "explore": {"sandbox": "read-only", "approval": "never",
                "header": "standard", "schema": False},
    "research": {"sandbox": "read-only", "approval": "never", "header": "standard", "schema": False},
    "draw": {"sandbox": "workspace-write", "approval": "never",
             "header": "standard", "schema": False},
    "chat": {"sandbox": None, "approval": None,
             "header": "chat", "schema": False},
    "operate": {"sandbox": None, "approval": None,
                "header": "chat", "schema": False},
    # build：Sol 在 git worktree 里写代码、短测、提交（2026-12-11）。一律 Codex Auto Mode（--approve-for-me）起，
    # 不传 -s 与 approval_policy；S1 实测生效设置为 sandbox=workspace-write、approval=on-request、
    # approvals_reviewer=auto_review，核验按这三项认。
    "build": {"sandbox": "workspace-write", "approval": "on-request",
              "reviewer": "auto_review", "header": "build", "schema": False},
}

POLICY_TO_MECH = {
    "code": "build", "think": "think", "operate": "operate", "run": "operate",
    "cx_explore": "explore", "cx_web": "explore", "research_cx": "research",
    "review_plan_cx": "review", "chat": "chat", "draw_cx": "draw",
    "review_a": "review", "review_b": "review", "judge": "review", "research_sum": "review",
    "think2": "think", "draw": "draw",
    "explore": "explore", "research_web": "explore", "research": "research",
    "operate_cc": "operate", "orchestrator": "operate", "watch": "operate",
}
RESEARCH_EXTRA_CONFIG = ["-c", 'default_permissions="ro_net"',
                         "-c", 'permissions.ro_net.extends=":read-only"',
                         "-c", "permissions.ro_net.network.enabled=true"]

SUBCOMMAND_ROLES: Dict[str, Tuple[str, ...]] = {
    "run": ("review", "think", "explore", "research", "draw", "operate", "build"),
    "tui": tuple(ROLES),
    "resume": ("review", "build"),
}

# 一律交互（2026-12-17 用户裁决）：run／resume 默认拒绝，只有显式设了本环境变量（单测、无终端的脚本化场景）才放行
NONINTERACTIVE_ENV = "CODEX_CALL_ALLOW_NONINTERACTIVE"


def require_interactive(sub: str) -> None:
    if sub in ("run", "resume") and os.environ.get(NONINTERACTIVE_ENV) != "1":
        raise Refused("role_mode", "interactive_only")


SLUG_RE = re.compile(r"^gpt-(\d+(?:\.\d+)*)-(sol|astra|luna)$")

# Codex 自带的非外部工具；不在此集合里的工具名记为外部工具（连接器、电脑控制、浏览器等）
CORE_TOOLS = {
    "exec", "exec_command", "write_stdin", "shell", "local_shell", "unified_exec", "container.exec",
    "apply_patch", "update_plan", "view_image", "web_search", "web_search_preview", "image_generation",
    "spawn_agent", "list_agents", "wait_agent", "send_message", "close_agent", "interrupt_agent",
    "followup_task", "send_input", "resume_agent", "load", "text", "store", "read_mcp_resource",
    "list_mcp_resources", "list_mcp_resource_templates", "request_user_input",
}
WRITE_TOOLS = {"apply_patch"}
COMMAND_TOOLS = {"exec", "exec_command", "write_stdin", "shell", "local_shell", "unified_exec", "container.exec"}
JS_TOOL_RE = re.compile(r"tools\.([A-Za-z_][A-Za-z0-9_]*)\s*\(")
# exec 代码里直接派子代理（看不到结构化派发参数）
JS_SPAWN_RE = re.compile(r"(?:tools|collaboration)\s*(?:\.\s*spawn_agent\b|\[\s*__S(\d+)__\s*\])")


def _strip_js(src: str) -> Tuple[str, List[str]]:
    """去掉 JS 注释，把字符串字面量换成 __S<n>__ 占位并记下内容（便于识别 tools["spawn_agent"]）。"""
    out: List[str] = []
    strs: List[str] = []
    i, n = 0, len(src)
    while i < n:
        ch = src[i]
        if src.startswith("//", i):
            j = src.find("\n", i)
            i = n if j < 0 else j
            continue
        if src.startswith("/*", i):
            j = src.find("*/", i + 2)
            i = n if j < 0 else j + 2
            out.append(" ")
            continue
        if ch == "`":
            # 模板字符串：纯文本按字符串处理，${…} 插值里的代码保留供扫描
            j = i + 1
            buf: List[str] = []
            while j < n and src[j] != "`":
                if src[j] == "\\" and j + 1 < n:
                    buf.append(src[j + 1])
                    j += 2
                    continue
                if src.startswith("${", j):
                    k = _interp_end(src, j + 2)
                    inner, inner_strs = _strip_js(src[j + 2:k - 1])
                    base = len(strs)
                    strs.extend(inner_strs)
                    inner = re.sub(r"__S(\d+)__", lambda m: f"__S{int(m.group(1)) + base}__", inner)
                    strs.append("".join(buf))
                    out.append(f"__S{len(strs) - 1}__ ")
                    out.append(f"({inner}) ")
                    buf = []
                    j = k
                    continue
                buf.append(src[j])
                j += 1
            strs.append("".join(buf))
            out.append(f"__S{len(strs) - 1}__")
            i = j + 1
            continue
        if ch in "'\"":
            j = i + 1
            buf = []
            while j < n and src[j] != ch:
                if src[j] == "\\" and j + 1 < n:
                    buf.append(src[j + 1])
                    j += 2
                    continue
                buf.append(src[j])
                j += 1
            strs.append("".join(buf))
            out.append(f"__S{len(strs) - 1}__")
            i = j + 1
            continue
        out.append(ch)
        i += 1
    return "".join(out), strs


def _interp_end(src: str, k: int) -> int:
    """从模板插值 ${ 之后的位置 k 起找到匹配的 }，跳过字符串字面量与注释里的花括号；返回 } 之后的位置。"""
    n, depth = len(src), 1
    while k < n and depth:
        ch = src[k]
        if src.startswith("//", k):
            j = src.find("\n", k)
            k = n if j < 0 else j
            continue
        if src.startswith("/*", k):
            j = src.find("*/", k + 2)
            k = n if j < 0 else j + 2
            continue
        if ch in "'\"`":
            k += 1
            while k < n and src[k] != ch:
                if src[k] == "\\":
                    k += 1
                elif ch == "`" and src.startswith("${", k):
                    k = _interp_end(src, k + 2)
                    continue
                k += 1
            k += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        k += 1
    return k


def js_spawns(src: str) -> bool:
    """exec 代码里在代码位置（不在字符串与注释里）出现 tools／collaboration 的 spawn_agent 属性访问。"""
    code, strs = _strip_js(src)
    for m in JS_SPAWN_RE.finditer(code):
        if m.group(1) is None or (int(m.group(1)) < len(strs) and strs[int(m.group(1))] == "spawn_agent"):
            return True
    return False
# 会话开头由宿主注入、不算「真实用户消息」的前缀
INJECTED_PREFIXES = ("# AGENTS.md instructions", "<environment_context", "<user_instructions", "<INSTRUCTIONS>")

TUI_PROMPT_LIMIT = 100 * 1024  # tui 把整份提示词作为一个命令行参数
DEFAULT_SUBAGENT_WAIT = 60.0

SUBAGENT_LINE = (
    "可以自由派子代理，但只许 model=\"{LUNA_MODEL}\"、reasoning_effort=\"high\"、fork_turns=\"none\"；"
    "它们可以再往下派同样的子代理。子代理只做探索：读文件、检索、读日志，用电脑或浏览器时只看和识别；"
    "不写代码、不改文件、不点击、不输入。把这段约束原样写进你给子代理的任务里。它们的发现由你核实后再写进报告。"
)
# 2026-12-17：角色绑定的型号不能被 model 参数覆盖，不写 agent_type 会落到 default 角色。
# 由脚本自动附在每轮提示词末尾（首轮与续改），不靠手写。
AGENT_TYPE_LINE = "派子代理（spawn_agent）时一律写 `agent_type: \"explorer\"`；递归派的子代理同样照写，并把这句原样转给它们。"
OPERATE_EXTRA = "操作由你自己做，子代理只看不操作。"
OPERATE_SEND_LINE = "本任务即该发送任务，终稿与收件人见下文，按原文发送，不改动"

# 核验 FAIL 原因的优先次序（排在前面的先报）
FAIL_ORDER = ["exit", "model", "effort", "sandbox", "approval", "cwd", "schema", "subagent_model", "subagent_write"]
# 后代证据不完整时的 UNVERIFIED 原因（FAIL 优先于这些）
SUB_UNVERIFIED_ORDER = ["duplicate_rollout", "corrupt_rollout", "subagent_unparsed", "subagent_running",
                        "subagent_missing", "subagent_fields"]
WAITABLE = {"subagent_running", "subagent_missing"}


class Refused(Exception):
    """参数检查不过：不起进程、不更新 CLI。"""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


class Failed(Exception):
    """具名失败（如输入文件缺失）。"""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


class CatalogError(Exception):
    pass


class DuplicateRollout(Exception):
    pass


def emit(line: str) -> None:
    print(line, flush=True)


def qd(s: str) -> str:
    """判定行里的 detail 值：去掉空白以免把一行拆坏。"""
    return re.sub(r"\s+", "_", str(s))[:200]


# ---------------------------------------------------------------- 环境与路径

def codex_bin() -> str:
    return os.environ.get("CODEX_CALL_CODEX_BIN") or "codex"


def tmux_bin() -> str:
    return os.environ.get("CODEX_CALL_TMUX_BIN") or "tmux"


def templates_dir() -> Path:
    v = os.environ.get("CODEX_CALL_TEMPLATES")
    return Path(v) if v else REPO_ROOT / "templates"


def sync_targets_path() -> Path:
    v = os.environ.get("CODEX_CALL_SYNC_TARGETS")
    return Path(v) if v else REPO_ROOT / "sync-targets.json"


def default_sessions_root() -> Path:
    v = os.environ.get("CODEX_CALL_SESSIONS_ROOT")
    if v:
        return Path(os.path.abspath(os.path.expanduser(v)))
    home = os.environ.get("CODEX_HOME") or str(Path.home() / ".codex")
    return Path(os.path.abspath(os.path.expanduser(home))) / "sessions"


def poll_interval() -> float:
    try:
        return max(0.0, float(os.environ.get("CODEX_CALL_POLL", "2")))
    except ValueError:
        return 2.0


def read_retries() -> int:
    try:
        return max(0, int(os.environ.get("CODEX_CALL_READ_RETRIES", "5")))
    except ValueError:
        return 5


def host_check() -> str:
    """主机检查（fail-closed）：配置读不到 → machine_config；强制键不存在 → machine_unknown；
    本机条目带 ``"_env": "aws"`` → aws_host。选键规则同 sync_rules.py（强制键优先，否则 hostname 最长前缀）。"""
    try:
        raw = json.loads(sync_targets_path().read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Refused("machine_config", f"{sync_targets_path()}:{type(e).__name__}")
    if not isinstance(raw, dict):
        raise Refused("machine_config", "not_object")
    if "machines" not in raw:
        raise Refused("machine_config", "no_machines")
    machines = raw["machines"]
    if not isinstance(machines, dict):
        raise Refused("machine_config", "machines_not_object")
    keys = [k for k, v in machines.items() if not k.startswith("_") and isinstance(v, dict)]
    # 先按实际 hostname 否决已登记的 AWS 主机；强制键不能覆盖这个否决
    host = socket.gethostname()
    cands = [k for k in keys if host == k or host.startswith(k)]
    if cands:
        hk = max(cands, key=len)
        if machines[hk].get("_env") == "aws":
            raise Refused("aws_host", hk)
    forced = os.environ.get("AGENTMETARULES_MACHINE")
    if forced:
        if forced not in keys:
            raise Refused("machine_unknown", forced)
        if machines[forced].get("_env") == "aws":
            raise Refused("aws_host", forced)
        return forced
    if not cands:
        raise Refused("machine_unknown", host)
    return hk


# ---------------------------------------------------------------- 型号与强度

def parse_slug(slug: str) -> Optional[Tuple[Tuple[int, ...], str]]:
    m = SLUG_RE.match(slug or "")
    if not m:
        return None
    return tuple(int(x) for x in m.group(1).split(".")), m.group(2)


def in_family(slug: str, family: str) -> bool:
    p = parse_slug(slug)
    return bool(p and p[1] == family and p[0][0] >= 6)


def catalog_models(catalog: Any) -> List[dict]:
    items = catalog.get("models") if isinstance(catalog, dict) else catalog
    if not isinstance(items, list):
        raise CatalogError("模型目录不是列表，也没有 models 键")
    return [m for m in items if isinstance(m, dict)]


def select_family(catalog: Any, family: str) -> List[str]:
    """本族可见型号，按版本从高到低。只收名字以 -<族> 结尾、gpt-6 及以上、visibility 为 list 的。"""
    out = [m["slug"] for m in catalog_models(catalog)
           if isinstance(m.get("slug"), str) and m.get("visibility") == "list" and in_family(m["slug"], family)]
    out.sort(key=lambda s: parse_slug(s)[0], reverse=True)  # type: ignore[index]
    return out


def read_catalog() -> Any:
    try:
        p = subprocess.run([codex_bin(), "debug", "models"], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise CatalogError(f"codex debug models 无法执行：{e}") from e
    if p.returncode != 0:
        raise CatalogError(f"codex debug models 退出码 {p.returncode}")
    try:
        data = json.loads(p.stdout)
        catalog_models(data)
    except ValueError as e:
        raise CatalogError(f"codex debug models 输出不是 JSON：{e}") from e
    return data


def cli_version() -> str:
    try:
        p = subprocess.run([codex_bin(), "--version"], capture_output=True, text=True, timeout=60)
        v = (p.stdout or p.stderr).strip().split()
        return v[-1] if v else "unknown"
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def check_caller(family: Optional[str]) -> None:
    if "AGENT_CALL_PARENT" in os.environ and family in ("sol", "astra"):
        raise Refused("caller_not_main")


def resolve_call_policy(args: argparse.Namespace, host: str) -> str:
    machine = host_check()
    if not args.policy_role:
        raise Refused("policy_role_required")
    try:
        import policy_sync
    except ImportError:
        raise Refused("policy", "policy_missing")
    try:
        project = policy_sync.project_for(args.cwd) if hasattr(policy_sync, "project_for") else None
        row = policy_sync.resolve(args.policy_role, machine_key=machine, project=project or "")
    except policy_sync.PolicyError as e:
        reason = getattr(e, "reason", None) or str(e)
        if reason == "unknown_role":
            raise Refused("unknown_role")
        raise Refused("policy", reason)
    if row["host"] != host:
        raise Refused("host_mismatch")
    args.policy = {"version": row["version"], "digest": row["digest"], "role": args.policy_role,
                   "resolved": {k: row[k] for k in ("host", "family", "effort")},
                   "project": project, "machine": machine}
    return row["effort"]


def check_effort(args: argparse.Namespace, effort: str) -> None:
    if args.effort is not None and args.effort != effort:
        raise Refused("effort_policy")


def check_args(sub: str, args: argparse.Namespace) -> str:
    effort = resolve_call_policy(args, "codex")
    family = args.policy["resolved"]["family"]
    check_caller(family)
    require_interactive(sub)
    role = POLICY_TO_MECH.get(args.policy_role)
    if args.role is not None and args.role != role:
        raise Refused("bad_args", "role_policy_mismatch")
    if role not in SUBCOMMAND_ROLES[sub]:
        raise Refused("role_mode")
    args.role = role
    check_effort(args, effort)
    if args.model is not None and not in_family(args.model, family):
        raise Refused("model_not_in_family")
    return effort


# ---------------------------------------------------------------- 时间、编号、文件

def now_et() -> _dt.datetime:
    try:
        from zoneinfo import ZoneInfo
        return _dt.datetime.now(ZoneInfo("America/New_York"))
    except Exception:  # 没有时区库时退回本地时间
        return _dt.datetime.now()


def new_call_id(role: str) -> str:
    return f"{role}-{now_et().strftime('%m%d%H%M%S')}-{secrets.token_hex(2)}"


def tmux_session_name(call_id: str) -> str:
    return f"cc-codex-{call_id}"


def write_json(path: Path, data: Any) -> None:
    """原子写：唯一临时文件名 + os.replace。"""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


@contextlib.contextmanager
def call_lock(cpath: Path) -> Iterator[None]:
    """同一 call.json 的读改写用 fcntl.flock 串行化。"""
    lp = cpath.with_name(cpath.name + ".lock")
    with open(lp, "a+") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)


def update_call(cpath: Path, fn: Callable[[Dict[str, Any]], Any]) -> Any:
    with call_lock(cpath):
        data = read_json(cpath)
        ret = fn(data)
        write_json(cpath, data)
        return ret


def load_call(path: str) -> Tuple[Path, Dict[str, Any]]:
    cpath = Path(path)
    if not cpath.is_file():
        raise Failed("input_missing", f"call_json={cpath}")
    try:
        with call_lock(cpath):
            call = read_json(cpath)
    except ValueError:
        raise Failed("input_missing", f"call_json_invalid={cpath}")
    if not isinstance(call, dict) or "call_id" not in call:
        raise Failed("input_missing", f"call_json_invalid={cpath}")
    return cpath, call


def parse_ts(s: Any) -> Optional[float]:
    if not isinstance(s, str):
        return None
    try:
        return _dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def norm_path(p: Any) -> Optional[str]:
    if not isinstance(p, str) or not p:
        return None
    if p.startswith("file://"):
        p = p[len("file://"):]
    return os.path.realpath(p)


# ---------------------------------------------------------------- 提示词

def subagent_line(luna_model: str, role: str) -> str:
    line = SUBAGENT_LINE.replace("{LUNA_MODEL}", luna_model)
    if role == "operate":
        line += OPERATE_EXTRA
    return line


HEADER_FILES = {"standard": "codex_call_header.md", "chat": "codex_call_header_chat.md",
                "build": "codex_call_header_build.md"}


def header_text(role: str) -> str:
    return (templates_dir() / HEADER_FILES[ROLES[role]["header"]]).read_text(encoding="utf-8")


def build_prompt(call_id: str, role: str, body: str, luna_model: str,
                 caller_dir: Optional[str] = None, send_task: bool = False,
                 fill: Optional[Dict[str, str]] = None) -> str:
    header = header_text(role).replace("{SUBAGENT_LINE}", subagent_line(luna_model, role))
    header = header.replace("{SEND_LINE}", OPERATE_SEND_LINE if (role == "operate" and send_task) else "")
    header = header.replace("{CALL_ID}", call_id)
    for k, v in (fill or {}).items():  # build 模板的 {WORKTREE}、{BRANCH}、{START_SHA}、{MAIN_CHECKOUT}
        header = header.replace("{" + k + "}", v)
    parts = [f"CODEX_CALL_ID={call_id}", header.rstrip("\n")]
    if role == "draw" and caller_dir:
        parts.append(f"调用方目录（只读上下文）：{caller_dir}")
    parts.append(body.rstrip("\n"))
    parts.append(AGENT_TYPE_LINE)
    return "\n".join(parts) + "\n"


# ---------------------------------------------------------------- 会话记录

class Rollout:
    """一份 Codex 会话记录（rollout-*.jsonl），只保留核验用到的字段。"""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.meta: dict = {}
        self.partial = False   # 末行没写完（文件不以换行结束且末行解析失败）
        self.corrupt = False   # 中间行损坏
        self.turn_order: List[str] = []
        self.turn_started: Dict[str, float] = {}
        self.turn_attr: Dict[str, dict] = {}
        self.turn_completed: Dict[str, dict] = {}
        self.turn_contexts: Dict[str, dict] = {}
        # 每条用户消息：(文本, 是否真实用户消息：True/False/None=无来源字段)
        self.user_msgs: Dict[str, List[Tuple[str, Optional[bool]]]] = {}
        self.activity: Dict[str, int] = {}  # 每轮的工具调用与助手消息数
        self.calls: Dict[str, List[dict]] = {}
        self.spawn_outputs: Dict[str, str] = {}
        self.first_ts: Optional[float] = None
        self._parse()

    def _parse(self) -> None:
        try:
            data = self.path.read_bytes()
        except OSError:
            self.partial = True
            return
        lines = data.split(b"\n")
        ends_nl = data.endswith(b"\n")
        current: Optional[str] = None
        n = len(lines)
        for i, raw in enumerate(lines, start=1):
            if not raw.strip():
                continue
            try:
                r = json.loads(raw.decode("utf-8", errors="replace"))
                if not isinstance(r, dict):
                    raise ValueError
            except ValueError:
                if i == n and not ends_nl:
                    self.partial = True
                else:
                    self.corrupt = True
                continue
            t = r.get("type")
            p = r.get("payload") or {}
            if not isinstance(p, dict):
                continue
            ts = parse_ts(r.get("timestamp"))
            if self.first_ts is None:
                self.first_ts = ts
            if t == "session_meta" and not self.meta:
                self.meta = p
            elif t == "event_msg":
                pt = p.get("type")
                tid = p.get("turn_id")
                if pt == "task_started" and tid:
                    current = tid
                    if tid not in self.turn_order:
                        self.turn_order.append(tid)
                    self.turn_started[tid] = ts or 0.0
                    if isinstance(p.get("turn_attribution"), dict):
                        self.turn_attr[tid] = p["turn_attribution"]
                elif pt == "task_complete" and tid:
                    self.turn_completed[tid] = {"last_agent_message": p.get("last_agent_message"), "ts": ts}
            elif t == "turn_context":
                tid = p.get("turn_id") or current
                if tid:
                    self.turn_contexts[tid] = p
            elif t == "response_item":
                meta = p.get("internal_chat_message_metadata_passthrough") or {}
                tid = meta.get("turn_id") or current
                pt = p.get("type")
                if not tid:
                    continue
                if pt == "message" and p.get("role") == "user":
                    content = [c for c in p.get("content") or [] if isinstance(c, dict)]
                    cim = meta.get("content_item_metadata")
                    if isinstance(cim, list) and cim:
                        # 按来源识别：只取 provenance.type == "user" 的内容项
                        provs = [((x or {}).get("provenance") or {}).get("type") if isinstance(x, dict) else None
                                 for x in cim]
                        utexts = [c.get("text") for i, c in enumerate(content)
                                  if i < len(provs) and provs[i] == "user" and isinstance(c.get("text"), str)]
                        unknown = len(provs) < len(content) or any(not pv for pv in provs)
                        if utexts:
                            self.user_msgs.setdefault(tid, []).append(("\n".join(utexts), True))
                        elif unknown:
                            # 来源数组存在但内容项缺来源：按「来源未知」退回前缀规则
                            texts = [c["text"] for c in content if isinstance(c.get("text"), str)]
                            self.user_msgs.setdefault(tid, []).append(("\n".join(texts), None))
                        else:
                            self.user_msgs.setdefault(tid, []).append(("", False))
                    else:
                        texts = [c["text"] for c in content if isinstance(c.get("text"), str)]
                        self.user_msgs.setdefault(tid, []).append(("\n".join(texts), None))
                elif (pt == "message" and p.get("role") == "assistant") or pt in ("agent_message", "reasoning"):
                    self.activity[tid] = self.activity.get(tid, 0) + 1
                elif pt in ("function_call", "custom_tool_call"):
                    self.activity[tid] = self.activity.get(tid, 0) + 1
                    self.calls.setdefault(tid, []).append({
                        "name": p.get("name") or "", "namespace": p.get("namespace"),
                        "arguments": p.get("arguments"), "input": p.get("input"),
                        "call_id": p.get("call_id"), "line": i})
                elif pt == "function_call_output" and p.get("call_id"):
                    out = p.get("output")
                    if isinstance(out, str):
                        self.spawn_outputs[p["call_id"]] = out

    @property
    def thread_id(self) -> Optional[str]:
        return self.meta.get("id") or thread_id_from_name(self.path)

    @property
    def parent_thread_id(self) -> Optional[str]:
        return meta_parent(self.meta)

    @property
    def agent_path(self) -> Optional[str]:
        src = self.meta.get("source")
        if isinstance(src, dict):
            ap = ((src.get("subagent") or {}).get("thread_spawn") or {}).get("agent_path")
            return ap if isinstance(ap, str) and ap else None
        return None

    @property
    def start_ts(self) -> Optional[float]:
        return parse_ts(self.meta.get("timestamp")) or self.first_ts

    def first_real_user_text(self, turn_id: str) -> Optional[str]:
        """该轮第一条真实用户消息：有来源字段时只认 provenance.type == "user"；来源字段缺失时才退回前缀判断。"""
        for text, is_user in self.user_msgs.get(turn_id, []):
            if is_user is True:
                return text
            if is_user is None and not text.lstrip().startswith(INJECTED_PREFIXES):
                return text
        return None

    def turns_with_call_id(self, call_id: str) -> List[str]:
        """该轮第一条真实用户消息的首行恰好是 ``CODEX_CALL_ID=<编号>`` 的轮次。"""
        want = f"CODEX_CALL_ID={call_id}"
        out = []
        for t in self.turn_order:
            txt = self.first_real_user_text(t)
            if txt is not None and txt.lstrip("﻿").split("\n", 1)[0].rstrip(" \t\r") == want:
                out.append(t)
        return out

    def tool_calls(self, turn_id: Optional[str] = None) -> List[dict]:
        if turn_id:
            return list(self.calls.get(turn_id, []))
        return [c for t in self.calls for c in self.calls[t]]


def meta_parent(meta: dict) -> Optional[str]:
    pid = meta.get("parent_thread_id")
    if pid:
        return pid
    src = meta.get("source")
    if isinstance(src, dict):
        return ((src.get("subagent") or {}).get("thread_spawn") or {}).get("parent_thread_id")
    return None


def thread_id_from_name(path: Path) -> Optional[str]:
    m = re.search(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$", Path(path).stem)
    return m.group(1) if m else None


def read_head(path: Path) -> Optional[dict]:
    """只读首行的 session_meta payload。"""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            line = f.readline()
        rec = json.loads(line)
        if isinstance(rec, dict) and rec.get("type") == "session_meta" and isinstance(rec.get("payload"), dict):
            return rec["payload"]
    except (OSError, ValueError):
        return None
    return None


class SessionIndex:
    """会话目录按 session_meta 首行一次性索引：thread → 记录文件，父 thread → 子 thread。"""

    def __init__(self, root: Path, since: Optional[float] = None):
        self.by_thread: Dict[str, List[Path]] = {}
        self.children: Dict[str, List[str]] = {}
        self.heads: Dict[Path, dict] = {}
        if not root.is_dir():
            return
        for p in sorted(root.rglob("rollout-*.jsonl")):
            try:
                if since is not None and p.stat().st_mtime < since:
                    continue
            except OSError:
                continue
            head = read_head(p) or {}
            self.heads[p] = head
            tid = head.get("id") or thread_id_from_name(p)
            if not tid:
                continue
            self.by_thread.setdefault(tid, []).append(p)
            pid = meta_parent(head)
            if pid and tid not in self.children.get(pid, []):
                self.children.setdefault(pid, []).append(tid)

    def path(self, tid: str) -> Optional[Path]:
        ps = self.by_thread.get(tid) or []
        if len(ps) > 1:
            raise DuplicateRollout(tid)
        return ps[0] if ps else None


def find_rollout(root: Path, thread_id: str) -> Optional[Path]:
    """按文件名定位；同一 thread 多份记录 → DuplicateRollout。"""
    if not root.is_dir():
        return None
    hits = sorted(root.rglob(f"rollout-*{thread_id}.jsonl"))
    if len(hits) > 1:
        raise DuplicateRollout(thread_id)
    if hits:
        return hits[0]
    return SessionIndex(root).path(thread_id)


def find_by_call_id(root: Path, call_id: str, since: Optional[float]) -> List[Tuple[Path, str]]:
    """修改时间不早于 since、没有父会话、某轮第一条真实用户消息首行为该调用编号的 (记录, 轮次)。"""
    idx = SessionIndex(root, since)
    out = []
    for p, head in idx.heads.items():
        if meta_parent(head):
            continue
        for t in Rollout(p).turns_with_call_id(call_id):
            out.append((p, t))
    return out


# ---------------------------------------------------------------- schema 校验

def validate_schema(value: Any, schema: dict, path: str = "$") -> List[str]:
    """最小 JSON Schema 校验：type、enum、required、properties、additionalProperties、items。"""
    errs: List[str] = []
    t = schema.get("type")
    types = t if isinstance(t, list) else ([t] if t else [])
    pymap = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}

    def ok_type(name: str) -> bool:
        if name in ("number", "integer"):
            if isinstance(value, bool):
                return False
            return isinstance(value, int) if name == "integer" else isinstance(value, (int, float))
        return isinstance(value, pymap.get(name, object))

    if types and not any(ok_type(x) for x in types):
        return [f"{path}: 类型应为 {types}"]
    if "enum" in schema and value not in schema["enum"]:
        errs.append(f"{path}: 取值不在 {schema['enum']}")
    if isinstance(value, dict):
        props = schema.get("properties") or {}
        for k in schema.get("required") or []:
            if k not in value:
                errs.append(f"{path}: 缺必填字段 {k}")
        addl = schema.get("additionalProperties", True)
        for k, v in value.items():
            if k in props:
                errs.extend(validate_schema(v, props[k], f"{path}.{k}"))
            elif addl is False:
                errs.append(f"{path}: 多余字段 {k}")
            elif isinstance(addl, dict):
                errs.extend(validate_schema(v, addl, f"{path}.{k}"))
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for i, v in enumerate(value):
            errs.extend(validate_schema(v, schema["items"], f"{path}[{i}]"))
    return errs


def check_report_schema(report_text: str, schema_path: str) -> List[str]:
    try:
        schema = read_json(Path(schema_path))
    except (OSError, ValueError) as e:
        return [f"schema 文件读不到：{e}"]
    try:
        value = json.loads(report_text)
    except ValueError as e:
        return [f"报告不是 JSON：{e}"]
    return validate_schema(value, schema)


# ---------------------------------------------------------------- 核验

def _tool_names(tc: dict) -> List[str]:
    """一次工具调用涉及的工具名：本身的名字，加上 exec 代码里 tools.<名>( 调用的名字。"""
    name = tc.get("name") or ""
    ns = tc.get("namespace")
    names = [f"{ns}.{name}"] if (ns and ns != "collaboration" and not name.startswith("mcp__")) else [name]
    src = tc.get("input") if isinstance(tc.get("input"), str) else ""
    if name == "exec" and src:
        names.extend(JS_TOOL_RE.findall(src))
    return names


def _is_external(name: str) -> bool:
    return name not in CORE_TOOLS


def _parse_args(tc: dict) -> Optional[dict]:
    """派发参数解析为 dict；缺失或解析不了返回 None。"""
    a = tc.get("arguments")
    if isinstance(a, dict):
        return a
    if isinstance(a, str) and a.strip():
        try:
            v = json.loads(a)
            return v if isinstance(v, dict) else None
        except ValueError:
            return None
    return None


FOLLOWUP_TOOLS = {"followup_task"}  # 2026-12-05 真实记录：followup_task 成功后目标子会话开新一轮；send_message 不开新轮
ERROR_RE = re.compile(r"^\s*(failed|error|unknown|invalid|no such|not found)", re.I)


def _spawn_status(ro: Rollout, tc: dict) -> str:
    """派发回执：ok（JSON 带 task_name）／failed（有回执但不是）／pending（回执未落盘）。"""
    out = ro.spawn_outputs.get(tc.get("call_id") or "")
    if out is None:
        return "pending"
    return "ok" if _spawn_output_path(ro, tc.get("call_id")) else "failed"


def _followup_status(ro: Rollout, tc: dict) -> str:
    """续派回执：真实记录成功时为空字符串；以 failed／error 等开头视为失败；未落盘为 pending。"""
    out = ro.spawn_outputs.get(tc.get("call_id") or "")
    if out is None:
        return "pending"
    return "failed" if ERROR_RE.match(out) else "ok"


def _spawn_output_path(ro: Rollout, call_id: Optional[str]) -> Optional[str]:
    out = ro.spawn_outputs.get(call_id or "")
    if not out:
        return None
    try:
        v = json.loads(out)
    except ValueError:
        return None
    tn = v.get("task_name") if isinstance(v, dict) else None
    return tn if isinstance(tn, str) else None


def _walk(idx: SessionIndex, parent: Rollout, scope: set, depth: int,
          nodes: List[dict], flags: Dict[str, List[str]]) -> None:
    """递归收集后代。按「每一轮」归属：子会话的任一轮只要 turn_attribution.parent_turn_id 落在
    scope（被核验的父轮集合）里，就纳入核验并要求该轮已完成；再以这些轮为 scope 递归。
    每个纳入的子会话必须能在父会话里找到恰好一次结构化派发（三项派发参数显式带齐）。"""
    ptid = parent.thread_id or ""
    scope_calls = [c for t in scope for c in parent.tool_calls(t)]
    if any(c["name"] == "exec" and isinstance(c.get("input"), str) and js_spawns(c["input"])
           for c in scope_calls):
        flags["subagent_unparsed"].append(f"{ptid}:js_spawn")
    # 有明确拒绝或报错回执的派发不算（同名失败加成功重试不算歧义）
    all_spawns = [c for c in parent.tool_calls(None) if c["name"] == "spawn_agent"
                  and _spawn_status(parent, c) != "failed"]
    scope_spawn_ids = {id(c) for c in scope_calls if c["name"] == "spawn_agent"}
    matched_spawns: set = set()
    # 成功（或回执未落盘）的续派：目标子会话须有归属本轮的新一轮
    followups: Dict[str, int] = {}
    for c in scope_calls:
        if c["name"] in FOLLOWUP_TOOLS and _followup_status(parent, c) != "failed":
            tgt = (_parse_args(c) or {}).get("target")
            if isinstance(tgt, str) and tgt:
                followups[tgt] = followups.get(tgt, 0) + 1
    followed: Dict[str, int] = dict(followups)
    for ktid in idx.children.get(ptid, []):
        try:
            kp = idx.path(ktid)
        except DuplicateRollout:
            flags["duplicate_rollout"].append(ktid)
            continue
        if kp is None:
            continue
        if is_guardian(idx.heads.get(kp) or {}):
            # Auto Mode 的自动审核员（source.subagent.other=guardian，codex-auto-review）不是派出的子代理：
            # 只记下来，不按 Luna 规则核验（2026-12-11 build 端到端实测）
            flags.setdefault("_guardians", []).append(ktid)
            continue
        k = Rollout(kp)
        if k.corrupt:
            flags["corrupt_rollout"].append(ktid)
        # 派发记录（按 agent_path 对应；不限于本轮，续派时子会话可能由更早的轮创建）
        cands = []
        for s in all_spawns:
            args = _parse_args(s)
            name = args.get("task_name") if args else None
            full = _spawn_output_path(parent, s.get("call_id"))
            if full:  # 成功回执里的完整代理路径优先
                if k.agent_path == full:
                    cands.append(s)
            elif isinstance(name, str) and k.agent_path and k.agent_path.rstrip("/").split("/")[-1] == name:
                cands.append(s)
        base = k.agent_path.rstrip("/").split("/")[-1] if k.agent_path else ""
        n_follow = sum(v for t, v in followups.items() if t == base or t == k.agent_path)
        for t in list(followed):
            if t == base or t == k.agent_path:
                followed.pop(t)
        if not k.turn_order:
            # 只写了首行的子记录：仍在启动
            if any(id(s) in scope_spawn_ids for s in cands) or not cands:
                flags["subagent_running"].append(f"{ktid}:no_turn")
                matched_spawns.update(id(s) for s in cands)
            continue
        attributed = []
        for t in k.turn_order:
            attr = k.turn_attr.get(t)
            if not isinstance(attr, dict) or "parent_turn_id" not in attr:
                flags["subagent_unparsed"].append(f"{ktid}:{t}:no_attribution")
                continue
            if attr.get("parent_turn_id") in scope:
                attributed.append(t)
        # 本轮需要的子轮数：本轮创建它的派发次数 + 本轮对它的续派次数
        required = sum(1 for s in cands if id(s) in scope_spawn_ids) + n_follow
        if len(attributed) < required:
            flags["subagent_running"].append(f"{ktid}:awaiting_turns={required - len(attributed)}")
        if not attributed:
            if required:
                matched_spawns.update(id(s) for s in cands)
            continue
        matched_spawns.update(id(s) for s in cands)
        spawn_args = None
        if len(cands) != 1:
            flags["subagent_unparsed"].append(f"{ktid}:spawn_records={len(cands)}")
        else:
            spawn_args = _parse_args(cands[0])
            if spawn_args is None:
                flags["subagent_unparsed"].append(f"{ptid}:line{cands[0]['line']}:args")
            elif any(x not in spawn_args for x in ("model", "reasoning_effort", "fork_turns")):
                flags["subagent_unparsed"].append(f"{ptid}:line{cands[0]['line']}:args_incomplete")
        nodes.append({"rollout": k, "thread": ktid, "parent": ptid, "depth": depth, "agent_path": k.agent_path,
                      "turns": attributed, "spawn_args": spawn_args,
                      "spawn_line": cands[0]["line"] if len(cands) == 1 else None})
        _walk(idx, k, set(attributed), depth + 1, nodes, flags)
    for tgt in followed:  # 续派目标连子会话记录都还没有
        flags["subagent_missing"].append(f"{ptid}:followup:{tgt}")
    for c in scope_calls:
        if c["name"] != "spawn_agent" or id(c) in matched_spawns or _spawn_status(parent, c) == "failed":
            continue
        args = _parse_args(c)
        if args is None:
            flags["subagent_unparsed"].append(f"{ptid}:line{c['line']}:args")
        else:
            flags["subagent_missing"].append(f"{ptid}:{args.get('task_name')}")


def is_guardian(meta: dict) -> bool:
    src = meta.get("source")
    return isinstance(src, dict) and isinstance(src.get("subagent"), dict) and \
        src["subagent"].get("other") == "guardian"


def _ctx_sandbox(ctx: dict) -> Optional[str]:
    sp = ctx.get("sandbox_policy")
    return sp.get("type") if isinstance(sp, dict) else sp


def _verify_once(root: Path, thread_id: str, turn_id: str, expect: Dict[str, Any]) -> Dict[str, Any]:
    res: Dict[str, Any] = {"verdict": "UNVERIFIED", "reason": None, "fields": {}, "details": {}}
    if expect.get("exit_code") not in (None, 0):
        res.update(verdict="FAIL", reason="exit")
        res["details"]["exit_code"] = expect.get("exit_code")
        return res
    try:
        path = find_rollout(root, thread_id)
    except DuplicateRollout:
        res["reason"] = "duplicate_rollout"
        return res
    if path is None:
        res["reason"] = "no_rollout"
        return res
    ro = Rollout(path)
    if ro.corrupt:
        res["reason"] = "corrupt_rollout"
        return res
    tc = ro.turn_contexts.get(turn_id)
    if turn_id not in ro.turn_order or tc is None:
        res["reason"] = "no_turn_context"
        return res
    if turn_id not in ro.turn_completed or ro.partial:
        # 父记录末行未写完也按未完成处理
        res["reason"] = "incomplete_turn"
        return res
    model, effort = tc.get("model"), tc.get("effort")
    sandbox, approval, cwd = _ctx_sandbox(tc), tc.get("approval_policy"), tc.get("cwd")
    if not model or not effort:
        res["reason"] = "missing_fields"
        return res

    since = (ro.start_ts - 5) if ro.start_ts else None
    idx = SessionIndex(root, since)
    nodes: List[dict] = []
    flags: Dict[str, List[str]] = {k: [] for k in SUB_UNVERIFIED_ORDER}
    _walk(idx, ro, {turn_id}, 1, nodes, flags)

    parent_ext = sorted({n for t in ro.tool_calls(turn_id) for n in _tool_names(t) if _is_external(n)})
    sub_ext: set = set()
    bad_threads: set = set()
    sub_fail: List[str] = []
    sub_cmds: List[dict] = []
    max_depth = 0
    for n in nodes:
        ch: Rollout = n["rollout"]
        max_depth = max(max_depth, n["depth"])
        bad = False
        sa = n["spawn_args"]
        # 三项派发参数显式带齐时才比对取值（缺项已在 _walk 里记为 subagent_unparsed）
        if sa is not None and all(x in sa for x in ("model", "reasoning_effort", "fork_turns")):
            if sa.get("fork_turns") != "none":
                bad = True
            if not in_family(str(sa.get("model")), "luna"):
                bad = True
            if str(sa.get("reasoning_effort")).lower() != "high":
                bad = True
        turns = n["turns"]
        ctxs = [ch.turn_contexts[t] for t in turns if t in ch.turn_contexts]
        for ctx in ctxs:
            if not in_family(str(ctx.get("model") or ""), "luna") or str(ctx.get("effort") or "").lower() != "high":
                bad = True
        if bad:
            sub_fail.append("subagent_model")
        # 归属本轮的每一轮都要有 task_complete 才算核验完成
        for t in turns:
            if t not in ch.turn_completed:
                flags["subagent_running"].append(f"{n['thread']}:{t}")
            elif t not in ch.turn_contexts:
                flags["subagent_fields"].append(f"{n['thread']}:{t}")
        if ch.partial:
            flags["subagent_running"].append(f"{n['thread']}:partial")
        is_luna = bool(ctxs) and all(in_family(str(c.get("model") or ""), "luna") for c in ctxs)
        for t in [c for tt in turns for c in ch.tool_calls(tt)]:
            names = _tool_names(t)
            ext = [nm for nm in names if _is_external(nm)]
            sub_ext.update(ext)
            src = t.get("input") if isinstance(t.get("input"), str) else ""
            wrote = any(nm in WRITE_TOOLS for nm in names) or "tools.apply_patch" in src
            if wrote and is_luna:
                bad = True
                sub_fail.append("subagent_write")
            if wrote or ext or any(nm in COMMAND_TOOLS for nm in names):
                # 完整参数，不截断；另给记录文件与行号
                sub_cmds.append({"thread": n["thread"], "tool": t["name"], "namespace": t.get("namespace"),
                                 "arguments": t.get("arguments"), "input": t.get("input"),
                                 "rollout": str(ch.path), "line": t["line"]})
        if bad:
            bad_threads.add(n["thread"])

    sub_review = "needed" if (sandbox != "read-only" and sub_cmds) else "none"
    res["fields"] = {
        "model": model, "effort": effort, "sandbox": sandbox or "-", "thread": thread_id, "turn": turn_id,
        "subagents": len(nodes), "depth": max_depth, "sub_bad": len(bad_threads), "sub_review": sub_review,
        "external_tools": ",".join(parent_ext) or "none", "sub_external_tools": ",".join(sorted(sub_ext)) or "none",
    }
    res["details"] = {
        "approval": approval, "approvals_reviewer": tc.get("approvals_reviewer"), "cwd": cwd, "rollout": str(path),
        "subagents": [{k: v for k, v in n.items() if k != "rollout"} for n in nodes],
        "subagent_commands": sub_cmds,
        "subagent_flags": {k: v for k, v in flags.items() if v and not k.startswith("_")},
        "auto_review_threads": flags.get("_guardians", []),
        "last_agent_message": ro.turn_completed[turn_id].get("last_agent_message"),
    }

    reasons: List[str] = []
    if (expect.get("model") and model != expect["model"]) or (
            expect.get("family") and not in_family(model, expect["family"])):
        reasons.append("model")
    if expect.get("effort") and effort != expect["effort"]:
        reasons.append("effort")
    if expect.get("sandbox") and sandbox != expect["sandbox"]:
        reasons.append("sandbox")
    if expect.get("approval") and approval != expect["approval"]:
        reasons.append("approval")
    elif expect.get("reviewer") and tc.get("approvals_reviewer") != expect["reviewer"]:
        # build 必须是 Auto Mode：审批走自动审核员（S1 实测 approvals_reviewer=auto_review）
        reasons.append("approval")
    if expect.get("cwd") and norm_path(cwd) != norm_path(expect["cwd"]):
        reasons.append("cwd")
    if expect.get("schema_errors"):
        reasons.append("schema")
    reasons += [r for r in ("subagent_model", "subagent_write") if r in sub_fail]
    reasons = [r for r in FAIL_ORDER if r in reasons]
    if reasons:
        res.update(verdict="FAIL", reason=reasons[0])
        res["details"]["all_reasons"] = reasons
        return res
    for r in SUB_UNVERIFIED_ORDER:
        if flags[r]:
            res["reason"] = r
            return res
    res["verdict"] = "PASS"
    return res


def verify_turn(root: Path, thread_id: str, turn_id: str, expect_model: Optional[str],
                expect_effort: Optional[str], expect_sandbox: Optional[str] = None,
                expect_approval: Optional[str] = None, exit_code: Optional[int] = None,
                schema_errors: Optional[List[str]] = None, expect_cwd: Optional[str] = None,
                subagent_wait: float = 0.0, expect_reviewer: Optional[str] = None,
                expect_family: Optional[str] = None) -> Dict[str, Any]:
    """核验一轮。后代仍在运行或记录未落盘时有限等待（subagent_wait 秒），仍不完整即 UNVERIFIED。"""
    expect = {"model": expect_model, "effort": expect_effort, "sandbox": expect_sandbox,
              "approval": expect_approval, "exit_code": exit_code, "schema_errors": schema_errors,
              "cwd": expect_cwd, "reviewer": expect_reviewer, "family": expect_family}
    deadline = time.time() + max(0.0, subagent_wait)
    while True:
        res = _verify_once(root, thread_id, turn_id, expect)
        if res["verdict"] == "UNVERIFIED" and res["reason"] in WAITABLE and time.time() < deadline:
            time.sleep(min(poll_interval() or 0.05, max(0.0, deadline - time.time())))
            continue
        return res


def format_call_line(res: Dict[str, Any], call_id: str = "-", role: str = "-") -> str:
    head = f"CODEX_CALL={res['verdict']}"
    if res.get("reason"):
        head += f" reason={res['reason']}"
    f = res.get("fields") or {}
    parts = [head, f"call={call_id}", f"role={role}"]
    if res.get("reason") == "exit" and (res.get("details") or {}).get("exit_code") not in (None, 0):
        parts.append(f"exit_code={res['details']['exit_code']}")
    for k in ("model", "effort", "sandbox", "thread", "turn", "subagents", "depth", "sub_bad", "sub_review",
              "external_tools", "sub_external_tools"):
        if k in f:
            parts.append(f"{k}={f[k]}")
    return " ".join(parts)


# ---------------------------------------------------------------- 进程与 tmux

def run_tmux(args: Sequence[str]) -> int:
    try:
        return subprocess.run([tmux_bin(), *args], capture_output=True, text=True).returncode
    except OSError:
        return 127


def tmux_alive(name: Optional[str]) -> bool:
    return bool(name) and run_tmux(["has-session", "-t", f"={name}"]) == 0


MODEL_UNAVAILABLE_RE = re.compile(
    r"model[^\n]{0,80}(not found|does not exist|unavailable|not available|not supported|unknown|invalid|no access)",
    re.I)


def looks_model_unavailable(text: str) -> bool:
    return bool(MODEL_UNAVAILABLE_RE.search(text or ""))


def thread_from_events(path: Path) -> Optional[str]:
    """读到 thread.started 即停。"""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict) and rec.get("type") == "thread.started":
                    v = rec.get("thread_id")
                    return v if isinstance(v, str) and v else None
    except OSError:
        return None
    return None


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def exec_argv(model: str, effort: str, sandbox: Optional[str], workdir: str, schema: Optional[str],
              image: Optional[str], report: Path, auto: bool = False,
              extra_config: Sequence[str] = ()) -> List[str]:
    """auto=True（build）：Codex Auto Mode，带 --approve-for-me，不传 -s 与 approval_policy（两者与之冲突）。"""
    argv = [codex_bin(), "exec", "-m", model, "-c", f'model_reasoning_effort="{effort}"']
    if auto:
        argv += ["--approve-for-me"]
    elif extra_config:
        argv += ["-c", 'approval_policy="never"', *extra_config]
    elif sandbox is not None:
        argv += ["-c", 'approval_policy="never"', "-s", sandbox]
    argv += ["-C", workdir, "--skip-git-repo-check", "--json"]
    if schema:
        argv += ["--output-schema", schema]
    if image:
        argv.append(f"--image={image}")
    argv += ["-o", str(report), "-"]
    return argv


def bind_in_thread(root: Path, thread: str, call_id: str, need_complete: bool = True) -> Tuple[Optional[str], str]:
    """在已知线程里按调用编号绑定轮次；刚结束的调用做有限次读回重试。返回 (turn_id, 原因)。"""
    reason = "no_rollout"
    for attempt in range(read_retries() + 1):
        if attempt:
            time.sleep(poll_interval() or 0.05)
        try:
            path = find_rollout(root, thread)
        except DuplicateRollout:
            return None, "duplicate_rollout"
        if path is None:
            reason = "no_rollout"
            continue
        ro = Rollout(path)
        if ro.corrupt:
            return None, "corrupt_rollout"
        turns = ro.turns_with_call_id(call_id)
        if len(turns) > 1:
            return None, "ambiguous"
        if not turns:
            reason = "no_turn"
            continue
        if need_complete and (turns[0] not in ro.turn_completed or ro.partial):
            reason = "incomplete_turn"
            continue
        return turns[0], "ok"
    return None, reason


def model_detail(out: Path, next_model: Optional[str]) -> str:
    """非 0 退出时的附加诊断：stderr 显示型号不可用 → detail=model_unavailable 与 next_model=<同族下一代>。"""
    if not looks_model_unavailable(read_text(out / "stderr.log")):
        return ""
    return " detail=model_unavailable" + (f" next_model={next_model}" if next_model else "")


# ---------------------------------------------------------------- build：worktree 检查、push 拦截、快照与核验

BUILD_DEFAULT_BRANCHES = ("main", "master")
PRE_PUSH_HOOK = (
    "#!/bin/sh\n"
    "# codex_call.py build 角色注入的 pre-push 钩子：拒绝一切 push（AGENTS.md 第 39 条 build）\n"
    "echo 'codex_call build: push 已被拦截；build 角色不 push，由主会话合并后推送' >&2\n"
    "exit 1\n"
)


def git_out(cwd: str, *args: str) -> Tuple[int, str]:
    """在 cwd 里跑一条只读 git 命令，返回 (退出码, 标准输出去尾换行)。"""
    try:
        p = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, str(e)
    return p.returncode, p.stdout.rstrip("\n")


def porcelain_paths(text: str) -> List[str]:
    """``git status --porcelain`` 每行的路径部分（重命名取新路径）。"""
    out = []
    for ln in text.splitlines():
        if len(ln) > 3:
            path = ln[3:]
            out.append(path.split(" -> ", 1)[-1])
    return out


def build_context(cwd: str, allow_dirty: Sequence[str] = ()) -> Dict[str, Any]:
    """G1：--cwd 必须是 git worktree（不是主检出）、不在默认分支、工作区干净或只有声明过的未提交改动。
    不过即 Refused("build_cwd")，不起进程。"""
    rc1, gdir = git_out(cwd, "rev-parse", "--path-format=absolute", "--git-dir")
    rc2, cdir = git_out(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if rc1 or rc2 or not gdir or not cdir:
        raise Refused("build_cwd", "not_git")
    if os.path.realpath(gdir) == os.path.realpath(cdir):
        raise Refused("build_cwd", "main_checkout")
    rc, top = git_out(cwd, "rev-parse", "--show-toplevel")
    if rc or not top:
        raise Refused("build_cwd", "no_toplevel")
    rc, branch = git_out(cwd, "symbolic-ref", "--quiet", "--short", "HEAD")
    if rc or not branch:
        raise Refused("build_cwd", "detached")
    defaults = set(BUILD_DEFAULT_BRANCHES)
    rc, od = git_out(cwd, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    if rc == 0 and od.startswith("origin/"):
        defaults.add(od[len("origin/"):])
    if branch in defaults:
        raise Refused("build_cwd", f"default_branch={branch}")
    rc, st = git_out(cwd, "status", "--porcelain")
    if rc:
        raise Refused("build_cwd", "status_failed")
    allowed = set(allow_dirty)
    dirty = [x for x in porcelain_paths(st) if x not in allowed]
    if dirty:
        raise Refused("build_cwd", "dirty:" + ",".join(dirty[:5]))
    main = None
    rc, wl = git_out(cwd, "worktree", "list", "--porcelain")
    if rc == 0:
        first = wl.split("\n\n", 1)[0].splitlines()
        if first and first[0].startswith("worktree ") and "bare" not in first:
            main = first[0][len("worktree "):]
    return {"worktree": os.path.realpath(top), "branch": branch, "main_checkout": main,
            "git_common_dir": os.path.realpath(cdir), "allow_dirty": sorted(allowed)}


def build_snapshot(ctx: Dict[str, Any]) -> Dict[str, Any]:
    """快照：主检出 HEAD 与 status、除本分支外的 refs/heads 与 refs/tags、refs/remotes、本分支 tip、worktree 状态。"""
    wt, branch = ctx["worktree"], ctx["branch"]
    snap: Dict[str, Any] = {"main_head": None, "main_status": None}
    main = ctx.get("main_checkout")
    if main:
        snap["main_head"] = git_out(main, "rev-parse", "HEAD")[1]
        snap["main_status"] = git_out(main, "status", "--porcelain")[1]
    _, refs = git_out(wt, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads", "refs/tags",
                      "refs/remotes")
    local: Dict[str, str] = {}
    remote: Dict[str, str] = {}
    for ln in refs.splitlines():
        name, _, sha = ln.partition(" ")
        if name == f"refs/heads/{branch}":
            continue
        (remote if name.startswith("refs/remotes/") else local)[name] = sha
    snap["local_refs"] = local
    snap["remote_refs"] = remote
    rc, tip = git_out(wt, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")
    snap["build_tip"] = tip if rc == 0 and tip else None
    rc, cur = git_out(wt, "symbolic-ref", "--quiet", "--short", "HEAD")
    snap["worktree_branch"] = cur if rc == 0 else None
    snap["worktree_status"] = git_out(wt, "status", "--porcelain")[1]
    # 各 worktree 当前检出的分支（判「引用被删除或回退」时，其他 worktree 自己的分支不算本次越界）
    wts: Dict[str, Optional[str]] = {}
    rc, wl = git_out(wt, "worktree", "list", "--porcelain")
    if rc == 0:
        for blk in wl.split("\n\n"):
            path, br = None, None
            for ln in blk.splitlines():
                if ln.startswith("worktree "):
                    path = os.path.realpath(ln[len("worktree "):])
                elif ln.startswith("branch "):
                    br = ln[len("branch "):]
            if path:
                wts[path] = br
    snap["worktrees"] = wts
    return snap


def build_email(call_id: str) -> str:
    """本次 build 轮次注入的提交者邮箱；事后按它把其他引用上的新提交归因到本次调用。"""
    return f"codex-build+{call_id}@local"


def _dict_diff(a: Dict[str, str], b: Dict[str, str]) -> List[str]:
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))


def build_compare(ctx: Dict[str, Any], before: Dict[str, Any], after: Dict[str, Any],
                  email: Optional[str] = None, origin: Optional[str] = None,
                  call_id: Optional[str] = None) -> Dict[str, Any]:
    """结束后核验：(a) 主检出没变、其他本地引用没有本次提交者的新提交且没被本次删除或回退、远端跟踪引用没变；
    (b) 本分支从起点快进；(c) 新提交 subject 以 sub/ 开头；(d) 列出没提交的残留文件。
    其他引用按提交者归因（2026-12-11 协调方裁定）：同仓库并行的其他 build／写入代理的提交不算本次越界。"""
    wt = ctx["worktree"]
    reasons: List[str] = []
    outside: List[str] = []
    if before.get("main_head") != after.get("main_head"):
        outside.append("main_head")
    if before.get("main_status") != after.get("main_status"):
        outside.append("main_status")
    bl, al = before.get("local_refs") or {}, after.get("local_refs") or {}
    # 起跑前已知的全部提交端点：比它们新的提交才算「运行期间新增」
    known = sorted({v for v in list(bl.values()) + list((before.get("remote_refs") or {}).values()) if v}
                   | ({before["build_tip"]} if before.get("build_tip") else set()))
    own_wt = os.path.realpath(wt)
    other_branches = {br for snap in (before, after) for path, br in (snap.get("worktrees") or {}).items()
                      if br and path != own_wt}
    ref_detail: Dict[str, str] = {}
    for name in _dict_diff(bl, al):
        new_sha = al.get(name)
        mine, others = 0, 0
        if new_sha:
            _, log = git_out(wt, "log", "--format=%H%x00%ce", new_sha, "--not", *known)
            for ln in log.splitlines():
                _, _, ce = ln.partition("\x00")
                if email and ce == email:
                    mine += 1
                else:
                    others += 1
        if mine:
            outside.append(name)
            ref_detail[name] = f"own_commits={mine}"
        elif new_sha and others:
            ref_detail[name] = f"others_commits={others}"  # 别人的提交，不算本次越界
        elif name in other_branches:
            ref_detail[name] = "other_worktree_branch"  # 删除或回退的是其他 worktree 检出的分支
        else:
            outside.append(name)
            ref_detail[name] = "deleted" if not new_sha else "moved_without_new_commits"
    remote = _dict_diff(before.get("remote_refs") or {}, after.get("remote_refs") or {})
    if remote:
        reasons.append("push")
    if outside:
        reasons.append("outside")
    outside += remote
    start, tip = before.get("build_tip"), after.get("build_tip")
    origin = origin or start  # G4 分支历史一律从首次 build 的起点算到当前（续改轮也是）
    commits: List[Dict[str, str]] = []

    def log_range(a: str, b: str) -> List[Dict[str, str]]:
        out: List[Dict[str, str]] = []
        _, log = git_out(wt, "log", "--format=%H%x00%ce%x00%s", f"{a}..{b}")
        for ln in log.splitlines():
            sha, _, rest = ln.partition("\x00")
            ce, _, subj = rest.partition("\x00")
            out.append({"sha": sha, "committer_email": ce, "subject": subj})
        return out
    if not start or not tip or not origin or after.get("worktree_branch") != ctx["branch"]:
        reasons.append("history")
    elif any(git_out(wt, "merge-base", "--is-ancestor", x, tip)[0] != 0 for x in {start, origin}):
        reasons.append("history")
    else:
        commits = log_range(start, tip)  # commits= 计本轮新增
        # subject 只查本次调用自己的提交（提交者 codex-build+<首次调用编号>@local 或续改轮 .r<n>）；
        # 快进带进来的主会话合并提交等不查。没有调用编号时退回查全部
        def own(ce: str) -> bool:
            if not call_id:
                return True
            base = f"codex-build+{call_id}"
            return ce == f"{base}@local" or (ce.startswith(f"{base}.r") and ce.endswith("@local"))
        if any(own(c["committer_email"]) and not c["subject"].startswith("sub/") for c in log_range(origin, tip)):
            reasons.append("subject")
    # 本分支上提交者不是本次调用的提交：在 leftovers 之外另列，不判 FAIL
    foreign = [c for c in commits if email and c["committer_email"] != email]
    leftovers = porcelain_paths(after.get("worktree_status") or "")
    verdict = "FAIL" if reasons else "PASS"
    line = (f"BUILD_SCOPE={verdict} commits={len(commits)} outside={len(outside)} leftovers={len(leftovers)} "
            f"reason={','.join(reasons) or 'none'}")
    return {"verdict": verdict, "reasons": reasons, "line": line, "commits": commits, "outside": outside,
            "ref_detail": ref_detail, "foreign_commits": foreign, "leftovers": leftovers,
            "start": start, "origin": origin, "tip": tip, "committer_email": email, "checked_at": time.time()}


def push_block_env(hooks_dir: Path, base: Optional[Dict[str, str]] = None,
                   email: Optional[str] = None) -> Dict[str, str]:
    """G3：子进程环境里追加一条 core.hooksPath=<只含 pre-push 钩子的目录>；已有的 GIT_CONFIG_COUNT 接着往后编号。
    G2 归因：给了 email 时另设 GIT_COMMITTER_EMAIL（本轮提交的提交者，事后据此区分本次与他人的提交）。"""
    env = dict(os.environ if base is None else base)
    if email:
        env["GIT_COMMITTER_EMAIL"] = email
    try:
        n = int(env.get("GIT_CONFIG_COUNT") or 0)
    except ValueError:
        n = 0
    env[f"GIT_CONFIG_KEY_{n}"] = "core.hooksPath"
    env[f"GIT_CONFIG_VALUE_{n}"] = str(hooks_dir)
    env["GIT_CONFIG_COUNT"] = str(n + 1)
    return env


def write_hooks(out: Path) -> Path:
    d = out / "git-hooks"
    d.mkdir(exist_ok=True)
    h = d / "pre-push"
    h.write_text(PRE_PUSH_HOOK, encoding="utf-8")
    h.chmod(0o755)
    return d


def build_scope_for_turn(cpath: Path, idx: int, ended: bool = False) -> Optional[Dict[str, Any]]:
    """取第 idx 轮的 BUILD_SCOPE：已存的直接用（避免主会话合并后重算误判）；没有才拍结束快照比对并写回。
    进程还没结束（没有退出码且调用方没说已结束）时不拍、不存，报 reason=running。"""
    with call_lock(cpath):
        call = read_json(cpath)
    if call.get("role") != "build":
        return None
    turns = call.get("turns") or []
    if idx >= len(turns):
        return None
    rec = turns[idx]
    if rec.get("build_scope"):
        return rec["build_scope"]
    ec = rec.get("exit_code") if idx > 0 else call.get("exit_code", rec.get("exit_code"))
    if ec is None and not ended:
        return {"verdict": "FAIL", "reasons": ["running"],
                "line": "BUILD_SCOPE=FAIL commits=0 outside=0 leftovers=0 reason=running"}
    before = rec.get("build_before")
    ctx = call.get("build") or {}
    if not before or not ctx:
        scope = {"verdict": "FAIL", "reasons": ["no_snapshot"],
                 "line": "BUILD_SCOPE=FAIL commits=0 outside=0 leftovers=0 reason=no_snapshot"}
    else:
        origin = ctx.get("origin") or ((turns[0].get("build_before") or {}).get("build_tip"))
        scope = build_compare(ctx, before, build_snapshot(ctx), rec.get("committer_email"), origin,
                              call.get("call_id") if rec.get("committer_email") else None)
    update_call(cpath, lambda c: c["turns"][idx].update(build_scope=scope))
    return scope


def emit_build_scope(cpath: Path, idx: int, ended: bool = False) -> bool:
    """build 角色时打印 BUILD_SCOPE 行；返回是否 PASS（非 build 恒为 True）。"""
    scope = build_scope_for_turn(cpath, idx, ended)
    if scope is None:
        return True
    emit(scope["line"])
    return scope["verdict"] == "PASS"


# ---------------------------------------------------------------- 子命令：models

def cmd_models(args: argparse.Namespace) -> int:
    host_check()
    try:
        cat = read_catalog()
    except CatalogError as e:
        emit(f"CODEX_MODELS=FAIL reason=catalog detail={qd(e)}")
        return 1
    picks = {f: select_family(cat, f) for f in ("sol", "astra", "luna")}
    cli = cli_version()
    empty = [f for f, v in picks.items() if not v]
    if empty:
        emit(f"CODEX_MODELS=FAIL reason=model_unavailable family={','.join(empty)} cli={cli}")
        return 1
    emit(f"CODEX_MODELS=PASS sol={picks['sol'][0]} astra={picks['astra'][0]} luna={picks['luna'][0]} cli={cli}")
    return 0


# ---------------------------------------------------------------- 公共准备

def check_inputs(args: argparse.Namespace) -> None:
    """输入文件与目录必须存在（路径已在入口转成绝对路径）。"""
    if not (os.path.exists(args.prompt) and not os.path.isdir(args.prompt)):
        raise Failed("input_missing", f"prompt={args.prompt}")
    if not os.path.isdir(args.cwd):
        raise Failed("input_missing", f"cwd={args.cwd}")
    for attr in ("schema", "image"):
        v = getattr(args, attr, None)
        if v and not os.path.isfile(v):
            raise Failed("input_missing", f"{attr}={v}")


def prepare(sub: str, args: argparse.Namespace) -> Tuple[str, List[str], str]:
    """参数检查 + 输入检查 + 选型。返回 (强度, 候选型号, luna 型号)。"""
    effort = check_args(sub, args)
    check_inputs(args)
    if args.role == "build":
        args.build_ctx = build_context(args.cwd, getattr(args, "allow_dirty", None) or [])
    if sub == "tui":
        if args.send_task and args.role != "operate":
            raise Refused("role_mode", "send_task_only_operate")
        size = os.path.getsize(args.prompt) if os.path.isfile(args.prompt) else 0
        if size + len(header_text(args.role).encode()) + 2048 > TUI_PROMPT_LIMIT:
            raise Refused("prompt_too_large", f"bytes={size}")
    cat = read_catalog()
    luna = select_family(cat, "luna")
    if not luna:
        raise CatalogError("目录里没有可见的 Luna 族型号")
    family = args.policy["resolved"]["family"]
    fam = select_family(cat, family)
    if not args.model and not fam:
        raise CatalogError(f"目录里没有可见的 {family} 族型号")
    model = args.model or fam[0]
    # 同族里版本低于所用型号的最高一个，供型号不可用时调用方用 --model 重起（脚本不自动换）
    mv = parse_slug(model)[0]  # type: ignore[index]
    lower = [m for m in fam if parse_slug(m)[0] < mv]  # type: ignore[index]
    args.next_model = lower[0] if lower else None
    return effort, [model], luna[0]


def init_call(args: argparse.Namespace, mode: str, effort: str, model: str, luna: str,
              send_task: bool = False) -> Tuple[str, Path, Dict[str, Any]]:
    role = args.role
    spec = ROLES[role]
    call_id = new_call_id(role)
    out = Path(args.out) / call_id
    out.mkdir(parents=True, exist_ok=False)
    caller = args.cwd
    workdir = str(out) if role == "draw" else caller
    body = Path(args.prompt).read_text(encoding="utf-8")
    ctx = getattr(args, "build_ctx", None) if role == "build" else None
    fill = None
    if ctx:
        rc, start = git_out(ctx["worktree"], "rev-parse", "HEAD")
        fill = {"WORKTREE": ctx["worktree"], "BRANCH": ctx["branch"], "START_SHA": start if rc == 0 else "-",
                "MAIN_CHECKOUT": ctx.get("main_checkout") or "-"}
    prompt = build_prompt(call_id, role, body, luna, caller_dir=caller, send_task=send_task, fill=fill)
    if mode == "tui" and len(prompt.encode()) > TUI_PROMPT_LIMIT:
        raise Refused("prompt_too_large", f"bytes={len(prompt.encode())}")
    (out / "prompt.full.md").write_text(prompt, encoding="utf-8")
    schema = getattr(args, "schema", None)
    if not schema and spec["schema"] and mode == "run":
        schema = str(templates_dir() / "codex_review_schema.json")
    call = {
        "call_id": call_id, "role": role, "policy": args.policy, "mode": mode,
        "detach": bool(getattr(args, "detach", False)),
        "model": model, "effort": effort, "sandbox": spec["sandbox"], "approval": spec["approval"],
        "caller_dir": caller, "workdir": workdir, "out_dir": str(out), "tmux_session": None,
        "schema": schema, "image": getattr(args, "image", None), "luna_model": luna,
        "sessions_root": args.sessions_root, "started_at": time.time(),
        "started_at_et": now_et().isoformat(timespec="seconds"),
        "next_model": getattr(args, "next_model", None),
        "turns": [{"call_id": call_id, "prompt": "prompt.full.md", "report": "report.md", "model": model,
                   "effort": effort, "sandbox": spec["sandbox"], "approval": spec["approval"],
                   "reviewer": spec.get("reviewer"), "cwd": workdir, "exit_code": None}],
        "exit_code": None, "attempts": [],
    }
    if ctx:
        # 钩子目录与起跑前快照都在输出目录建好之后再拍，输出目录自身的变化不算主检出变化
        ctx = dict(ctx, hooks_dir=str(write_hooks(out)))
        call["build"] = ctx
        call["turns"][0]["build_before"] = build_snapshot(ctx)
        call["build"]["origin"] = call["turns"][0]["build_before"].get("build_tip")  # 首次 build 的起点
        call["turns"][0]["committer_email"] = build_email(call_id)
    write_json(out / "call.json", call)
    return call_id, out, call


def unverified_report(path: Path) -> Path:
    return path.with_suffix(".unverified.md")


def demote_report(path: Path) -> None:
    with contextlib.suppress(FileNotFoundError):
        path.replace(unverified_report(path))


def report_verdict(call: Dict[str, Any], rec: Dict[str, Any], thread: str, turn: str,
                   report_text: str, schema: Optional[str], exit_code: Optional[int],
                   subagent_wait: float) -> Dict[str, Any]:
    if not report_text.strip():
        return {"verdict": "FAIL", "reason": "empty_report", "fields": {"thread": thread, "turn": turn},
                "details": {}}
    resolved = (call.get("policy") or {}).get("resolved", {})
    schema_errors = check_report_schema(report_text, schema) if schema else None
    res = verify_turn(Path(call["sessions_root"]), thread, turn, rec.get("model"),
                      resolved.get("effort", rec.get("effort")), rec.get("sandbox"), rec.get("approval"),
                      exit_code=exit_code, schema_errors=schema_errors, expect_cwd=rec.get("cwd"),
                      subagent_wait=subagent_wait, expect_reviewer=rec.get("reviewer"),
                      expect_family=resolved.get("family"))
    res["details"]["schema_errors"] = schema_errors or []
    return res


def publish_report(cpath: Path, idx: int, thread: str, turn: str, text: str,
                   res: Dict[str, Any], mode: str) -> None:
    # 交互 build 在绑定轮完成时冻结范围快照；verify 只复用已存结果或正常结束的快照。
    build_scope_for_turn(cpath, idx, ended=mode == "tui" and res["reason"] != "empty_report")

    with call_lock(cpath):
        c = read_json(cpath)
        apply_exit_override(c, idx, res, mode)
        rec = c["turns"][idx]
        rec.update(thread_id=thread, turn_id=turn, verdict=res["verdict"], reason=res["reason"],
                   verify=res["details"], fields=res["fields"], verified_at=time.time())
        write_json(cpath, c)
        path = cpath.parent / rec.get("report", "report.md")
        raw = unverified_report(path)
        scope_ok = c.get("role") != "build" or (rec.get("build_scope") or {}).get("verdict") == "PASS"
        if text.strip():
            raw.write_text(text, encoding="utf-8")
        if res["verdict"] == "PASS" and scope_ok:
            raw.replace(path)
        else:
            with contextlib.suppress(FileNotFoundError):
                path.unlink()


def finalize_bound(cpath: Path, idx: int, thread: str, turn: str, exit_code: Optional[int],
                   schema: Optional[str], subagent_wait: float, report_from_rollout: bool,
                   mode: str = "run") -> Dict[str, Any]:
    """绑定后：取报告（空报告即 FAIL）、校验 schema、核验；在写回判定的同一把锁内重读退出码，
    非 0 即覆盖为 FAIL reason=exit；交互界面会话已消失而退出码仍缺失即 exited。"""
    with call_lock(cpath):
        call = read_json(cpath)
    rec = call["turns"][idx]
    root = Path(call["sessions_root"])
    out = cpath.parent
    report_path = out / rec.get("report", "report.md")
    last = None
    try:
        p = find_rollout(root, thread)
        if p:
            last = Rollout(p).turn_completed.get(turn, {}).get("last_agent_message")
    except DuplicateRollout:
        pass
    text = "" if report_from_rollout else (read_text(unverified_report(report_path)) or read_text(report_path))
    if not text.strip() and isinstance(last, str):
        text = last
    res = report_verdict(call, rec, thread, turn, text, schema, exit_code, subagent_wait)
    publish_report(cpath, idx, thread, turn, text, res, mode)
    return res


def apply_exit_override(c: Dict[str, Any], idx: int, res: Dict[str, Any], mode: str) -> None:
    """在持锁状态下调用：重读退出码覆盖判定。"""
    rec = c["turns"][idx]
    ec = rec.get("exit_code") if idx > 0 else c.get("exit_code", rec.get("exit_code"))
    prev = rec.get("reason")
    # verify --call 按 call.json 记录的实际运行方式做与 collect 相同的检查
    eff_mode = ("tui" if c.get("mode") == "tui" and idx == 0 else "run") if mode == "verify" else mode
    if ec not in (None, 0):
        res.update(verdict="FAIL", reason="exit", fields={})
        res["details"]["exit_code"] = ec
    elif eff_mode == "tui" and ec is None and not tmux_alive(c.get("tmux_session")) \
            and not (c.get("closed_by_caller") and rec.get("verdict") == "PASS"):
        # 调用方经 close 正常关闭的、已保存 PASS 的会话，没写回退出码属正常，不判 exited
        res.update(verdict="FAIL", reason="exited", fields={})
    elif mode == "verify" and prev in ("exit", "exited") and ec != 0:
        # 已保存的 exit／exited 判定只有在退出码此时已是 0 时才可改写
        res.update(verdict="FAIL", reason=prev, fields={})


# ---------------------------------------------------------------- 子命令：run

def cmd_run(args: argparse.Namespace) -> int:
    effort, cands, luna = prepare("run", args)
    call_id, out, call = init_call(args, "run", effort, cands[0], luna)
    cpath = out / "call.json"
    spec = ROLES[args.role]
    report = unverified_report(out / "report.md")
    q = shlex.quote

    is_build = args.role == "build"
    hooks = (call.get("build") or {}).get("hooks_dir")
    extra_config = RESEARCH_EXTRA_CONFIG if args.role == "research" else ()
    parent = f"AGENT_CALL_PARENT=codex:{call_id}"
    if args.detach:
        argv = exec_argv(cands[0], effort, spec["sandbox"], call["workdir"], call["schema"], call["image"], report,
                         auto=is_build, extra_config=extra_config)
        log = out / "run.log"
        env_lines = []
        if is_build:
            # G3：在 tmux 里运行时按当时环境里的 GIT_CONFIG_COUNT 接着编号，注入只含 pre-push 钩子的 core.hooksPath
            env_lines = [
                "n=\"${GIT_CONFIG_COUNT:-0}\"",
                "case \"$n\" in ''|*[!0-9]*) n=0 ;; esac",
                "export \"GIT_CONFIG_KEY_$n=core.hooksPath\"",
                f"export \"GIT_CONFIG_VALUE_$n=\"{q(str(hooks))}",
                "export GIT_CONFIG_COUNT=$((n + 1))",
                f"export GIT_COMMITTER_EMAIL={q(build_email(call_id))}",
            ]
        script = "\n".join([
            "#!/bin/bash",
            "# codex_call.py 生成的后台运行脚本：输出 tee 到 run.log；退出码写回 call.json 成功后才追加 EXIT_CODE=",
            "set -o pipefail",
            *env_lines,
            f"cd {q(str(out))}",
            f"{' '.join(q(a) for a in argv)} < {q(str(out / 'prompt.full.md'))} 2> {q(str(out / 'stderr.log'))}"
            f" | tee {q(str(out / 'events.jsonl'))} > {q(str(log))}",
            "rc=$?",
            f"if {q(sys.executable)} {q(str(SCRIPT_PATH))} record-exit --call {q(str(cpath))} --code \"$rc\"; then",
            f"  echo \"EXIT_CODE=$rc\" >> {q(str(log))}",
            "  exit \"$rc\"",
            "fi",
            f"echo \"CODEX_CALL=FAIL reason=exit detail=record_exit_failed rc=$rc\" >> {q(str(log))}",
            "[ \"$rc\" -ne 0 ] && exit \"$rc\"",
            "exit 125",
            "",
        ])
        (out / "run.sh").write_text(script, encoding="utf-8")
        name = tmux_session_name(call_id)
        update_call(cpath, lambda c: c.update(tmux_session=name))
        rc = run_tmux(["new-session", "-d", "-s", name, "-e", parent, f"bash {q(str(out / 'run.sh'))}"])
        if rc != 0:
            emit(f"CODEX_CALL=FAIL reason=exit call={call_id} role={args.role} detail=tmux_new_session_rc_{rc}")
            return 1
        emit(f"CODEX_CALL=STARTED call={call_id} role={args.role} mode=detach session={name} "
             f"log={q(str(log))} call_json={q(str(cpath))}")
        return 0

    used = cands[0]
    root = Path(call["sessions_root"])
    argv = exec_argv(used, effort, spec["sandbox"], call["workdir"], call["schema"], call["image"], report,
                     auto=is_build, extra_config=extra_config)
    env = push_block_env(Path(hooks), email=build_email(call_id)) if is_build else dict(os.environ)
    env["AGENT_CALL_PARENT"] = f"codex:{call_id}"
    with open(out / "prompt.full.md", "rb") as fin, open(out / "events.jsonl", "wb") as fev, \
            open(out / "stderr.log", "wb") as ferr:
        try:
            rc: int = subprocess.run(argv, stdin=fin, stdout=fev, stderr=ferr, env=env).returncode
        except OSError as e:
            ferr.write(str(e).encode())
            rc = 127
    update_call(cpath, lambda c: c["attempts"].append({"model": used, "exit_code": rc}))

    def upd(c: Dict[str, Any]) -> None:
        c["model"] = used
        c["exit_code"] = rc
        c["turns"][0].update(model=used, exit_code=rc)
    update_call(cpath, upd)
    if is_build:
        build_scope_for_turn(cpath, 0, ended=True)  # 进程一结束就拍结束快照并存下，不等后面的核验与等待
    ret = _run_tail(args, cpath, call, out, root, call_id, rc)
    # build：进程一结束就拍结束快照比对（不论退出码与绑定结果），BUILD_SCOPE 行跟在 CODEX_CALL 行之后
    scope_ok = emit_build_scope(cpath, 0)
    return ret if scope_ok else 1


def _run_tail(args: argparse.Namespace, cpath: Path, call: Dict[str, Any], out: Path, root: Path, call_id: str,
              rc: int) -> int:
    if rc != 0:
        # 已知非 0 退出码优先于一切；型号诊断放 detail，并给出同族下一代供调用方用 --model 重起
        emit(f"CODEX_CALL=FAIL reason=exit call={call_id} role={args.role} exit_code={rc}"
             f"{model_detail(out, read_json(cpath).get('next_model'))}")
        return 1
    thread = thread_from_events(out / "events.jsonl")
    if thread is None:
        emit(f"CODEX_CALL=UNVERIFIED reason=no_thread call={call_id} role={args.role}")
        return 1
    turn, why = bind_in_thread(root, thread, call_id)
    if turn is None:
        emit(f"CODEX_CALL=UNVERIFIED reason={why} call={call_id} role={args.role} thread={thread}")
        return 1
    res = finalize_bound(cpath, 0, thread, turn, 0, call["schema"], args.subagent_wait, report_from_rollout=False)
    emit(format_call_line(res, call_id, args.role))
    return 0 if res["verdict"] == "PASS" else 1


def cmd_record_exit(args: argparse.Namespace) -> int:
    """run.sh／tui.sh 内部用：把退出码写进 call.json；成功才返回 0。"""
    cpath = Path(args.call)
    code = int(args.code)
    # build（--detach）：进程一结束先拍结束快照、把 BUILD_SCOPE 存进 call.json，再写退出码（完成信号）；
    # 之后 collect／verify 只读存下的判定，不受主会话随后 git fetch、合并等操作影响
    if read_json(cpath).get("role") == "build":
        build_scope_for_turn(cpath, 0, ended=True)

    def upd(c: Dict[str, Any]) -> None:
        c["exit_code"] = code
        if c.get("turns"):
            c["turns"][0]["exit_code"] = code
            if code:
                demote_report(cpath.parent / c["turns"][0].get("report", "report.md"))
    update_call(cpath, upd)
    return 0


# ---------------------------------------------------------------- 子命令：tui

def cmd_tui(args: argparse.Namespace) -> int:
    effort, cands, luna = prepare("tui", args)
    call_id, out, call = init_call(args, "tui", effort, cands[0], luna, send_task=args.send_task)
    cpath = out / "call.json"
    spec = ROLES[args.role]
    q = shlex.quote
    parts = [q(codex_bin()), "-m", q(cands[0]), "-c", q(f'model_reasoning_effort="{effort}"')]
    is_build = args.role == "build"
    env_lines: List[str] = []
    if is_build:
        # build 交互界面（2026-12-17）：与非交互相同，Auto Mode（--approve-for-me），不传 -s 与审批；
        # 注入只含 pre-push 钩子的 core.hooksPath 与本次调用的提交者邮箱
        parts += ["--approve-for-me"]
        hooks = (call.get("build") or {}).get("hooks_dir")
        env_lines = [
            "n=\"${GIT_CONFIG_COUNT:-0}\"",
            "case \"$n\" in ''|*[!0-9]*) n=0 ;; esac",
            "export \"GIT_CONFIG_KEY_$n=core.hooksPath\"",
            f"export \"GIT_CONFIG_VALUE_$n=\"{q(str(hooks))}",
            "export GIT_CONFIG_COUNT=$((n + 1))",
            f"export GIT_COMMITTER_EMAIL={q(build_email(call_id))}",
        ]
    elif args.role == "research":
        parts += [q(a) for a in ["-c", 'approval_policy="never"', *RESEARCH_EXTRA_CONFIG]]
    elif spec["sandbox"] is not None:
        parts += ["-c", q('approval_policy="never"'), "-s", q(spec["sandbox"])]
    parts += ["-C", q(call["workdir"]), f'"$(cat {q(str(out / "prompt.full.md"))})"']
    (out / "tui.sh").write_text("\n".join([
        "#!/bin/bash",
        "# codex_call.py 生成的交互界面启动脚本；退出后把退出码写回 call.json",
        *env_lines,
        " ".join(parts),
        "rc=$?",
        f"if {q(sys.executable)} {q(str(SCRIPT_PATH))} record-exit --call {q(str(cpath))} --code \"$rc\"; then",
        "  exit \"$rc\"",
        "fi",
        f"echo \"CODEX_CALL=FAIL reason=exit detail=record_exit_failed rc=$rc\" >> {q(str(out / 'tui.exit.log'))}",
        "[ \"$rc\" -ne 0 ] && exit \"$rc\"",
        "exit 125",
        "",
    ]), encoding="utf-8")
    name = tmux_session_name(call_id)
    update_call(cpath, lambda c: c.update(tmux_session=name))
    rc = run_tmux(["new-session", "-d", "-x", "120", "-y", "40", "-s", name,
                   "-e", f"AGENT_CALL_PARENT=codex:{call_id}", f"bash {q(str(out / 'tui.sh'))}"])
    if rc != 0:
        record_trust(cpath, "FAIL")
        emit(f"CODEX_CALL=FAIL reason=exit call={call_id} role={args.role} detail=tmux_new_session_rc_{rc}")
        return 1
    auto_trust(cpath, name, "codex")
    emit(f"CODEX_CALL=STARTED call={call_id} role={args.role} mode=tui session={name} call_json={q(str(cpath))}")
    emit(f"ATTACH: tmux attach -t '={name}'")
    print_term_wall_url()
    return 0


def cmd_claude_tui(args: argparse.Namespace) -> int:
    effort = resolve_call_policy(args, "claude")
    model = args.policy["resolved"]["family"]
    if os.environ.get("AGENT_CALL_PARENT", "").startswith("codex:") and model not in ("sonnet", "haiku"):
        raise Refused("reverse_target")
    check_effort(args, effort)
    check_inputs(args)
    role = args.policy_role
    call_id = new_call_id(role)
    session_id = str(uuid.uuid4())
    name = f"cc-claude-{call_id}"
    out = Path(args.out) / call_id
    header = (templates_dir() / "claude_call_header.md").read_text(encoding="utf-8")
    body = Path(args.prompt).read_text(encoding="utf-8")
    prompt = f"AGENT_CALL_ID={call_id}\n{header.rstrip()}\n\n{body}"
    if len(prompt.encode()) > TUI_PROMPT_LIMIT:
        raise Refused("prompt_too_large", f"bytes={len(prompt.encode())}")
    out.mkdir(parents=True, exist_ok=False)
    prompt_path = out / "prompt.full.md"
    prompt_path.write_text(prompt, encoding="utf-8")
    cpath = out / "call.json"
    write_json(cpath, {"host": "claude", "mode": "tui", "call_id": call_id, "role": role,
                      "session_id": session_id, "cwd": args.cwd, "out_dir": str(out),
                      "policy": args.policy, "model": model, "effort": effort, "tmux_session": name,
                      "started_at_et": now_et().isoformat(timespec="seconds"), "turns": [{}]})
    script = out / "claude.sh"
    command = shlex.join(["claude", "--session-id", session_id, "--remote-control", call_id,
                          "-n", call_id, "--model", model, "--effort", effort,
                          "--permission-mode", "auto"])
    # 末尾的点避免命令替换吃掉提示词末尾的换行，传参前再去掉它。
    script.write_text(
        f"#!/bin/bash\nprompt=\"$(cat {shlex.quote(str(prompt_path))} && printf .)\" || exit $?\n"
        f'exec {command} "${{prompt%.}}"\n',
        encoding="utf-8",
    )
    rc = run_tmux(["new-session", "-d", "-s", name, "-c", args.cwd,
                   "-e", f"AGENT_CALL_PARENT=claude:{call_id}", f"bash {shlex.quote(str(script))}"])
    if rc:
        record_trust(cpath, "FAIL")
        emit(f"CLAUDE_CALL=FAIL reason=exit call={call_id} role={role} detail=tmux_new_session_rc_{rc}")
        return 1
    auto_trust(cpath, name, "claude")
    emit(f"CLAUDE_CALL=STARTED call={call_id} role={role} mode=tui session={name} call_json={shlex.quote(str(cpath))}")
    emit(f"ATTACH: tmux attach -t '={name}'")
    print_term_wall_url()
    return 0


def record_trust(cpath: Path, status: str, seen: bool = False, pressed_at: Optional[str] = None) -> None:
    update_call(cpath, lambda c: c.update(trust_auto={"seen": seen, "pressed_at": pressed_at,
                                                     "ok": status != "FAIL"}))
    emit(f"TRUST_AUTO={status}")


def capture_trust_pane(target: str) -> Optional[str]:
    try:
        result = subprocess.run([tmux_bin(), "capture-pane", "-p", "-t", target],
                                capture_output=True, text=True)
    except OSError:
        return None
    return result.stdout if result.returncode == 0 else None


def auto_trust(cpath: Path, name: str, host: str) -> None:
    target = f"{name}:"
    marker = "Yes, I trust this folder" if host == "claude" else "Trust and continue"
    ready = r"(?m)^\s*❯" if host == "claude" else r"esc to interrupt|GPT-\S+ \S+ · /"
    for attempt in range(30):
        if attempt:
            time.sleep(1)
        pane = capture_trust_pane(target)
        if pane is None:
            record_trust(cpath, "FAIL")
            return
        if marker in pane:
            break
        if re.search(ready, pane):
            record_trust(cpath, "SKIP")
            return
    else:
        record_trust(cpath, "SKIP")
        return

    if host == "claude":
        if run_tmux(["send-keys", "-t", target, "Down"]):
            record_trust(cpath, "FAIL", seen=True)
            return
        time.sleep(0.5)
    pressed_at = now_et().isoformat(timespec="seconds")
    if run_tmux(["send-keys", "-t", target, "Enter"]) == 0:
        for _ in range(5):
            time.sleep(1)
            pane = capture_trust_pane(target)
            if pane is None:
                break
            if marker not in pane:
                record_trust(cpath, "PASS", seen=True, pressed_at=pressed_at)
                return
    record_trust(cpath, "FAIL", seen=True, pressed_at=pressed_at)


def print_term_wall_url() -> None:
    script = SCRIPT_PATH.with_name("term_wall_ensure.sh")
    if not script.is_file():
        emit("TERM_WALL=WARN reason=missing")
        return
    try:
        result = subprocess.run([str(script), "--print-url"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        emit("TERM_WALL=WARN reason=exit")
        return
    if result.returncode:
        emit("TERM_WALL=WARN reason=exit")
    else:
        print(result.stdout.decode(), end="", flush=True)


# ---------------------------------------------------------------- 子命令：collect

def _exit_detail(cpath: Path) -> str:
    """后台运行非 0 退出时的附加诊断：只看 stderr.log。"""
    try:
        nm = read_json(cpath).get("next_model")
    except (OSError, ValueError):
        nm = None
    return model_detail(cpath.parent, nm)


def _record_fail(cpath: Path, reason: str) -> None:
    """collect 判 exit／exited 时把判定存进 call.json，之后 verify --call 不会把它改写成 PASS。"""
    def upd(c: Dict[str, Any]) -> None:
        if c.get("turns"):
            c["turns"][0].update(verdict="FAIL", reason=reason)
            demote_report(cpath.parent / c["turns"][0].get("report", "report.md"))
    update_call(cpath, upd)


def _persisted_exit(cpath: Path) -> Optional[int]:
    with call_lock(cpath):
        return read_json(cpath).get("exit_code")


def claude_jsonl(path: Path) -> List[dict]:
    try:
        data = path.read_bytes()
        if data and not data.endswith(b"\n"):
            return []
        return [json.loads(line) for line in data.splitlines() if line]
    except (FileNotFoundError, ValueError):
        return []


def claude_blocks(record: dict) -> List[dict]:
    content = record.get("message", {}).get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return content if isinstance(content, list) else []


def claude_text(blocks: List[dict]) -> str:
    return "\n".join(block["text"] for block in blocks if block.get("type") == "text")


def claude_model_matches(model: Any, family: str) -> bool:
    return isinstance(model, str) and (model == family or model.startswith(f"claude-{family}-"))


def claude_effort(record: dict) -> Optional[str]:
    return record.get("effort") or (record.get("output_config") or {}).get("effort")


def claude_system_reminder(blocks: List[dict]) -> bool:
    return all(block.get("type") == "text" for block in blocks) and re.fullmatch(
        r"<system-reminder>(?:(?!</system-reminder>).)*</system-reminder>",
        claude_text(blocks).strip(), re.DOTALL,
    ) is not None


def claude_first_turn(records: List[dict], call_id: str) -> List[dict]:
    start = None
    for index, record in enumerate(records):
        if (record.get("type") != "user" or record.get("isMeta") or record.get("isSidechain")
                or record.get("queueTranscriptOnly")):
            continue
        kind = (record.get("origin") or {}).get("kind")
        if kind not in (None, "human"):
            continue
        blocks = claude_blocks(record)
        if any(block.get("type") == "tool_result" for block in blocks):
            continue
        text = claude_text(blocks)
        if not text.strip() or (kind is None and claude_system_reminder(blocks)):
            continue
        if start is not None:
            return records[start:index]
        if text.splitlines()[0] != f"AGENT_CALL_ID={call_id}":
            return []
        start = index + 1
    return records[start:] if start is not None else []


def claude_turn_result(path: Path, call: dict) -> Optional[Tuple[str, str, str, dict]]:
    records = claude_jsonl(path)
    turn = claude_first_turn(records, call["call_id"])
    assistant = [r for r in turn if r.get("type") == "assistant" and not r.get("isSidechain")]
    messages = [r for r in turn if r.get("type") in ("user", "assistant")]
    if not assistant or assistant[-1]["message"].get("stop_reason") != "end_turn":
        return None
    if messages[-1] is not assistant[-1]:
        final_index = next(i for i, record in enumerate(turn) if record is assistant[-1])
        duration = turn[final_index + 1]
        if duration.get("type") != "system" or duration.get("subtype") != "turn_duration":
            return None
        # 计时落盘后，未触发新回复的通知和提醒可留在本轮末尾。
        for record in turn[final_index + 2:]:
            if record.get("type") == "assistant":
                return None
            if record.get("type") == "user":
                kind = (record.get("origin") or {}).get("kind")
                if kind not in ("task-notification", "peer") and not (
                        kind is None and claude_system_reminder(claude_blocks(record))):
                    return None
    # 日志把 thinking 和文本分开写，两条都可能带 end_turn。
    report = next((text for r in reversed(assistant) if (text := claude_text(claude_blocks(r)))), "")
    if not claude_text(claude_blocks(assistant[-1])) and not any(
            r.get("subtype") == "turn_duration" for r in turn):
        return None

    tools = {b["id"] for r in assistant for b in claude_blocks(r) if b.get("type") == "tool_use"}
    completed = {b["tool_use_id"] for r in turn if r.get("type") == "user"
                 for b in claude_blocks(r) if b.get("type") == "tool_result"}
    if tools - completed:
        return None
    launched = [r["toolUseResult"] for r in turn if isinstance(r.get("toolUseResult"), dict)]
    base = path.with_suffix("")
    workflow_dir = base / "workflows"
    sub_dir = base / "subagents"
    try:
        sub_meta = {p: read_json(p) for p in sub_dir.glob("*.meta.json")}
    except (FileNotFoundError, ValueError):
        return None
    if any(meta.get("finished") is not True for meta in sub_meta.values()):
        return None
    for result in launched:
        if result.get("status") != "async_launched":
            continue
        if result.get("agentId"):
            agent = sub_dir / f"agent-{result['agentId']}"
            if agent.with_suffix(".meta.json") not in sub_meta or not read_text(agent.with_suffix(".jsonl")):
                return None
        elif result.get("runId") and not (workflow_dir / f"{result['runId']}.json").is_file():
            return None

    # 正式样本中元数据的 toolUseId 和 Workflow 的 runId 用于排除后续轮次。
    first_runs = {r["runId"] for r in launched if r.get("runId")}
    later_runs = {r["toolUseResult"].get("runId") for r in records
                  if isinstance(r.get("toolUseResult"), dict)} - first_runs
    workflows = [read_json(p) for p in sorted(workflow_dir.glob("*.json")) if p.stem not in later_runs]
    if any(w.get("status") in ("running", "pending") for w in workflows):
        return None
    sub_count = sub_bad = 0
    for p in sorted(sub_dir.glob("*.jsonl")):
        meta = sub_meta.get(p.with_suffix(".meta.json"), {})
        if meta.get("toolUseId") and meta["toolUseId"] not in tools:
            continue
        sub_count += 1
        rows = [r for r in claude_jsonl(p) if r.get("type") == "assistant"]
        if not rows or any(not claude_model_matches(r["message"].get("model"), "haiku")
                           or claude_effort(r) != "high" for r in rows):
            sub_bad += 1
    workflow_bad = any(not claude_model_matches(agent.get("model"), "haiku")
                       for w in workflows for agent in w.get("workflowProgress", [])
                       if agent.get("type") == "workflow_agent")

    policy = call["policy"]["resolved"]
    stats = {"model": assistant[-1]["message"].get("model") or "-", "effort": claude_effort(assistant[-1]) or "-",
             "subagents": sub_count, "sub_bad": sub_bad, "workflows": len(workflows)}
    if any(not claude_model_matches(r["message"].get("model"), policy["family"]) for r in assistant):
        return "FAIL", "model", report, stats
    efforts = [claude_effort(r) for r in assistant]
    if any(e is not None and e != policy["effort"] for e in efforts):
        return "FAIL", "effort", report, stats
    if sub_bad or workflow_bad:
        return "FAIL", "subagent_model", report, stats
    if None in efforts:
        return "UNVERIFIED", "claude_fields", report, stats
    return "PASS", "", report, stats


def verify_claude(cpath: Path, call: dict, timeout: Optional[float] = None) -> int:
    session = call["session_id"]
    call_id = call["call_id"]
    project = re.sub(r"[^A-Za-z0-9]", "-", call["cwd"])
    path = Path.home() / ".claude" / "projects" / project / f"{session}.jsonl"
    deadline = time.monotonic() + (timeout or 0)
    while (result := claude_turn_result(path, call)) is None:
        if time.monotonic() >= deadline:
            if timeout is not None:
                emit(f"CODEX_COLLECT=FAIL reason=timeout call={call_id}")
            else:
                emit(f"CLAUDE_CALL=UNVERIFIED reason=claude_fields call={call_id} role={call['role']} "
                     f"model=- effort=- session={session} subagents=0 sub_bad=0 workflows=0")
            return 1
        time.sleep(min(poll_interval() or 0.05, max(0, deadline - time.monotonic())))

    verdict, reason, text, stats = result
    report = cpath.parent / "report.md"
    raw = unverified_report(report)
    with call_lock(cpath):
        saved = read_json(cpath)
        publish, stale = (report, raw) if verdict == "PASS" else (raw, report)
        stale.unlink(missing_ok=True)
        publish.write_text(text, encoding="utf-8")
        saved["turns"][0].update(verdict=verdict, reason=reason, **stats)
        write_json(cpath, saved)
    if timeout is not None:
        emit(f"CODEX_COLLECT=PASS call={call_id} session={session}")
    why = f" reason={reason}" if reason else ""
    emit(f"CLAUDE_CALL={verdict}{why} call={call_id} role={call['role']} model={stats['model']} "
         f"effort={stats['effort']} session={session} subagents={stats['subagents']} "
         f"sub_bad={stats['sub_bad']} workflows={stats['workflows']}")
    return 0 if verdict == "PASS" else 1


def cmd_collect(args: argparse.Namespace) -> int:
    cpath, call = load_call(args.call)
    if call.get("host") == "claude":
        return verify_claude(cpath, call, args.timeout)
    call_id = call["call_id"]
    role = call.get("role", "-")
    root = Path(call["sessions_root"])
    detach = call.get("mode") == "run"
    if call.get("mode") not in ("run", "tui") or (detach and not call.get("detach")):
        raise Refused("role_mode", "collect_only_tui_or_detach")
    deadline = time.time() + args.timeout
    since = float(call.get("started_at") or 0) // 1
    name = call.get("tmux_session")
    bound: Optional[Tuple[str, str]] = None  # (thread, turn)
    retries_left = read_retries()

    def fail_exit(ec: int) -> int:
        # 已持久化的非 0 退出码优先于一切，原因统一为 exit；型号诊断放进 detail
        det = _exit_detail(cpath) if detach else ""
        _record_fail(cpath, "exit")
        emit(f"CODEX_COLLECT=FAIL reason=exit call={call_id} exit_code={ec}{det}")
        emit(f"CODEX_CALL=FAIL reason=exit call={call_id} role={role} exit_code={ec}{det}")
        emit_build_scope(cpath, 0)  # build：进程已结束，照样核验越界
        return 1

    while True:
        with call_lock(cpath):
            call = read_json(cpath)
        ec = call.get("exit_code")
        if ec not in (None, 0):  # 在任何绑定、歧义判断之前
            return fail_exit(ec)
        alive = tmux_alive(name)
        if not alive:
            # 两次读取之间进程可能恰好结束：会话已不存在时重读一次退出码
            ec = _persisted_exit(cpath)
            if ec not in (None, 0):
                return fail_exit(ec)
        if detach:
            thread = thread_from_events(cpath.parent / "events.jsonl")
            if thread:
                try:
                    p = find_rollout(root, thread)
                except DuplicateRollout:
                    emit(f"CODEX_COLLECT=UNVERIFIED reason=duplicate_rollout call={call_id} thread={thread}")
                    return 1
                if p is not None:
                    ro = Rollout(p)
                    turns = ro.turns_with_call_id(call_id)
                    if len(turns) > 1:
                        emit(f"CODEX_COLLECT=UNVERIFIED reason=ambiguous call={call_id} thread={thread}")
                        return 1
                    if turns and turns[0] in ro.turn_completed and not ro.partial:
                        bound = (thread, turns[0])
            if bound and ec == 0:
                break
            if ec == 0:
                # 进程已结束且退出码 0，但证据不完整：有限次读回重试
                if retries_left > 0:
                    retries_left -= 1
                    time.sleep(poll_interval() or 0.05)
                    continue
                why = "no_thread" if not thread else "no_match"
                emit(f"CODEX_COLLECT=UNVERIFIED reason={why} call={call_id}")
                emit_build_scope(cpath, 0)
                return 1
            if not alive:
                # 会话已消失却没有已持久化的退出码
                _record_fail(cpath, "exited")
                emit(f"CODEX_COLLECT=FAIL reason=exited call={call_id}")
                emit_build_scope(cpath, 0, ended=True)
                return 1
        else:
            hits = find_by_call_id(root, call_id, since)
            if len(hits) > 1:
                emit(f"CODEX_COLLECT=UNVERIFIED reason=ambiguous call={call_id} matches={len(hits)}")
                return 1
            if len(hits) == 1:
                ro = Rollout(hits[0][0])
                if hits[0][1] in ro.turn_completed and not ro.partial:
                    bound = (ro.thread_id or "", hits[0][1])
                    break
            if not alive:
                if retries_left > 0:
                    retries_left -= 1
                    time.sleep(poll_interval() or 0.05)
                    continue
                if not hits:
                    emit(f"CODEX_COLLECT=UNVERIFIED reason=no_match call={call_id}")
                else:
                    _record_fail(cpath, "exited")
                    emit(f"CODEX_COLLECT=FAIL reason=exited call={call_id} turn={hits[0][1]}")
                return 1
        if time.time() >= deadline:
            emit(f"CODEX_COLLECT=FAIL reason=timeout call={call_id}" + (f" turn={bound[1]}" if bound else ""))
            return 1
        time.sleep(poll_interval() or 0.05)

    thread, turn = bound
    ec = _persisted_exit(cpath)
    if ec not in (None, 0):
        return fail_exit(ec)
    ro = Rollout(find_rollout(root, thread))  # type: ignore[arg-type]
    extra = len([t for t in ro.turn_order if t != turn])
    last = ro.turn_completed[turn].get("last_agent_message")
    if not detach and not (isinstance(last, str) and last.strip()):
        # 空报告不能沿用交互会话以前发布的内容。
        with contextlib.suppress(FileNotFoundError):
            (cpath.parent / "report.md").unlink()
        emit(f"CODEX_COLLECT=FAIL reason=empty_report call={call_id} thread={thread} turn={turn}")
        return 1
    update_call(cpath, lambda c: c.update(extra_turns=extra))
    res = finalize_bound(cpath, 0, thread, turn, 0 if detach else None,
                         call.get("schema") if detach else None, args.subagent_wait,
                         report_from_rollout=not detach, mode="detach" if detach else "tui")
    if res["reason"] == "exit":  # 核验期间写回了非 0 退出码
        return fail_exit(res["details"]["exit_code"])
    if res["reason"] == "exited":
        _record_fail(cpath, "exited")
        emit(f"CODEX_COLLECT=FAIL reason=exited call={call_id} thread={thread} turn={turn}")
        emit_build_scope(cpath, 0, ended=True)
        return 1
    if res["reason"] == "empty_report":
        emit(f"CODEX_COLLECT=FAIL reason=empty_report call={call_id} thread={thread} turn={turn}")
        emit_build_scope(cpath, 0, ended=not detach)
        return 1
    emit(f"CODEX_COLLECT=PASS call={call_id} thread={thread} turn={turn} extra_turns={extra}")
    emit(format_call_line(res, call_id, role))
    # 交互界面的 build：绑定轮已完成而会话还开着（没有退出码），此刻拍结束快照并存下；
    # 用户之后在界面里追加的轮次不在这次 BUILD_SCOPE 之内
    scope_ok = emit_build_scope(cpath, 0, ended=not detach)
    return 0 if (res["verdict"] == "PASS" and scope_ok) else 1


# ---------------------------------------------------------------- 子命令：resume

def cmd_resume(args: argparse.Namespace) -> int:
    """续接本脚本记录的非交互 review 或 build。review 重新显式传只读沙箱与 never 审批；
    build 一律带 --approve-for-me（G5），工作目录或模式（沙箱、审批、自动审核员）变了即 RESUME=UNSUPPORTED。"""
    host_check()  # 先于读取调用文件
    require_interactive("resume")
    cpath, call = load_call(args.call)
    role = call.get("role")
    if role not in SUBCOMMAND_ROLES["resume"] or call.get("mode") != "run":
        raise Refused("role_mode")
    is_build = role == "build"
    spec = ROLES[role]
    resolved = (call.get("policy") or {}).get("resolved", {})
    model = call["model"]
    parsed_model = parse_slug(model)
    check_caller(resolved.get("family") or (parsed_model[1] if parsed_model else None))
    effort = resolved.get("effort", call.get("effort"))
    if args.effort is not None and args.effort != effort:
        raise Refused("effort_policy")
    if not (os.path.exists(args.prompt) and not os.path.isdir(args.prompt)):
        raise Failed("input_missing", f"prompt={args.prompt}")
    ctx: Optional[Dict[str, Any]] = None
    if is_build:
        # G1 在续改前重新检查：worktree、非默认分支、干净或只有声明过的未提交改动；分支不得换
        old = call.get("build") or {}
        ctx = build_context(call["workdir"], getattr(args, "allow_dirty", None) or [])
        if ctx["branch"] != old.get("branch"):
            raise Refused("build_cwd", f"branch_changed={ctx['branch']}")
        ctx = dict(old, allow_dirty=ctx["allow_dirty"])
    first = call["turns"][0] if call.get("turns") else {}
    thread, first_turn = first.get("thread_id"), first.get("turn_id")
    root = Path(call["sessions_root"])
    if not thread or not first_turn:
        emit(f"CODEX_CALL=UNVERIFIED reason=unbound call={call['call_id']}")
        return 1
    # 首轮工作目录证据
    try:
        p0 = find_rollout(root, thread)
    except DuplicateRollout:
        emit(f"CODEX_CALL=UNVERIFIED reason=duplicate_rollout call={call['call_id']}")
        return 1
    first_cwd = (Rollout(p0).turn_contexts.get(first_turn) or {}).get("cwd") if p0 else None
    if not first_cwd:
        emit(f"CODEX_CALL=UNVERIFIED reason=missing_fields call={call['call_id']} detail=first_turn_cwd")
        return 1
    schema = None if is_build else (call.get("schema") or str(templates_dir() / "codex_review_schema.json"))
    body = Path(args.prompt).read_text(encoding="utf-8")
    before = build_snapshot(ctx) if ctx else None

    def alloc(c: Dict[str, Any]) -> Tuple[int, str]:
        n = len(c["turns"])
        rid = f"{c['call_id']}.r{n}"
        rec = {"call_id": rid, "prompt": f"prompt.r{n}.md", "report": f"report.r{n}.md",
               "model": model, "effort": effort, "sandbox": spec["sandbox"], "approval": spec["approval"],
               "reviewer": spec.get("reviewer"), "cwd": first_cwd, "exit_code": None, "status": "running"}
        if before is not None:
            rec["build_before"] = before
            rec["committer_email"] = build_email(rid)
        c["turns"].append(rec)
        return n, rid
    n, rid = update_call(cpath, alloc)  # 加锁分配轮次，并发 resume 得到不同的 .r<n>
    out = cpath.parent
    (out / f"prompt.r{n}.md").write_text(f"CODEX_CALL_ID={rid}\n{body.rstrip(chr(10))}\n{AGENT_TYPE_LINE}\n", encoding="utf-8")
    report = unverified_report(out / f"report.r{n}.md")
    if is_build:
        # exec resume 不收 --approve-for-me 与 -C，须放在 exec 层（codex-cli 0.177.1 实测）
        argv = [codex_bin(), "exec", "--approve-for-me", "-C", call["workdir"], "resume", thread, "-m", model,
                "-c", f'model_reasoning_effort="{effort}"', "--skip-git-repo-check", "--json", "-o", str(report), "-"]
        env = push_block_env(Path(ctx["hooks_dir"]), email=build_email(rid)) if ctx and ctx.get("hooks_dir") else None
    else:
        argv = [codex_bin(), "exec", "resume", thread, "-m", model, "-c", f'model_reasoning_effort="{effort}"',
                "-c", 'approval_policy="never"', "-c", 'sandbox_mode="read-only"', "--skip-git-repo-check", "--json",
                "--output-schema", str(schema), "-o", str(report), "-"]
        env = dict(os.environ)
    env["AGENT_CALL_PARENT"] = f"codex:{rid}"
    with open(out / f"prompt.r{n}.md", "rb") as fin, open(out / f"events.r{n}.jsonl", "wb") as fev, \
            open(out / f"stderr.r{n}.log", "wb") as ferr:
        try:
            rc = subprocess.run(argv, stdin=fin, stdout=fev, stderr=ferr, cwd=call["workdir"], env=env).returncode
        except OSError as e:
            ferr.write(str(e).encode())
            rc = 127
    update_call(cpath, lambda c: c["turns"][n].update(exit_code=rc, status="done"))
    if is_build:
        build_scope_for_turn(cpath, n, ended=True)  # 进程一结束就拍结束快照并存下
    ret = _resume_tail(cpath, n, rid, role, thread, root, rc, first_cwd, schema, args.subagent_wait)
    scope_ok = emit_build_scope(cpath, n)
    return ret if scope_ok else 1


def _resume_tail(cpath: Path, n: int, rid: str, role: str, thread: str, root: Path, rc: int, first_cwd: str,
                 schema: Optional[str], subagent_wait: float) -> int:
    spec = ROLES[role]
    if rc != 0:
        emit(f"CODEX_CALL=FAIL reason=exit call={rid} role={role} exit_code={rc}")
        return 1
    turn, why = bind_in_thread(root, thread, rid)
    if turn is None:
        emit(f"CODEX_CALL=UNVERIFIED reason={why} call={rid} role={role} thread={thread}")
        return 1
    ro = Rollout(find_rollout(root, thread))  # type: ignore[arg-type]
    ctx = ro.turn_contexts.get(turn) or {}
    if not ctx:
        emit(f"CODEX_CALL=UNVERIFIED reason=no_turn_context call={rid} role={role} thread={thread}")
        return 1

    def unsupported(reason: str, extra: str = "") -> int:
        update_call(cpath, lambda c: c["turns"][n].update(thread_id=thread, turn_id=turn, verdict="UNSUPPORTED",
                                                          reason=reason))
        emit(f"RESUME=UNSUPPORTED reason={reason} call={rid}{extra}")
        return 1
    sb = _ctx_sandbox(ctx)
    if sb != spec["sandbox"]:
        return unsupported("sandbox", f" sandbox={sb}")
    if norm_path(ctx.get("cwd")) != norm_path(first_cwd):
        return unsupported("cwd")
    if role == "build" and (ctx.get("approval_policy") != spec["approval"]
                            or ctx.get("approvals_reviewer") != spec["reviewer"]):
        return unsupported("mode", f" approval={ctx.get('approval_policy')} reviewer={ctx.get('approvals_reviewer')}")
    res = finalize_bound(cpath, n, thread, turn, 0, schema, subagent_wait, report_from_rollout=False)
    emit(format_call_line(res, rid, role))
    return 0 if res["verdict"] == "PASS" else 1


# ---------------------------------------------------------------- 子命令：verify

def cmd_verify(args: argparse.Namespace) -> int:
    if args.expect_effort is not None and args.expect_effort.lower() not in EFFORT_ORDER:
        raise Refused("bad_args", f"expect_effort={args.expect_effort}")
    if args.call:
        cpath, call = load_call(args.call)
        try:
            idx = int(args.turn) if args.turn is not None else 0
        except ValueError:
            raise Refused("bad_args", f"turn={args.turn}")
        if idx < 0:
            raise Refused("bad_args", f"turn={idx}")
        if call.get("host") == "claude" and idx == 0:
            return verify_claude(cpath, call)
        turns = call.get("turns") or []
        if idx >= len(turns):
            emit(f"CODEX_CALL=UNVERIFIED reason=no_turn call={call.get('call_id')}")
            return 1
        rec = turns[idx]
        report_path = cpath.parent / rec.get("report", "report.md")
        # 先处理已持久化的失败，再看是否已绑定
        ec = rec.get("exit_code") if idx > 0 else call.get("exit_code", rec.get("exit_code"))
        if ec not in (None, 0):
            demote_report(report_path)
            update_call(cpath, lambda c: c["turns"][idx].update(verdict="FAIL", reason="exit"))
            emit(f"CODEX_CALL=FAIL reason=exit call={rec.get('call_id')} role={call.get('role', '-')} "
                 f"exit_code={ec}")
            emit_build_scope(cpath, idx)
            return 1
        if rec.get("reason") in ("exit", "exited") and ec != 0:
            demote_report(report_path)
            emit(f"CODEX_CALL=FAIL reason={rec['reason']} call={rec.get('call_id')} role={call.get('role', '-')}")
            emit_build_scope(cpath, idx)
            return 1
        if not rec.get("thread_id") or not rec.get("turn_id"):
            demote_report(report_path)
            emit(f"CODEX_CALL=UNVERIFIED reason=unbound call={rec.get('call_id')}")
            emit_build_scope(cpath, idx)
            return 1
        report_text = read_text(report_path) or read_text(unverified_report(report_path))
        schema = call.get("schema") if call.get("mode") == "run" else None
        res = report_verdict(call, rec, rec["thread_id"], rec["turn_id"], report_text, schema,
                             rec.get("exit_code"), args.subagent_wait)
        publish_report(cpath, idx, rec["thread_id"], rec["turn_id"], report_text, res, "verify")
        emit(format_call_line(res, rec.get("call_id", "-"), call.get("role", "-")))
        scope_ok = emit_build_scope(cpath, idx)  # build：报出已存的 BUILD_SCOPE（没有才现拍现比）
        return 0 if (res["verdict"] == "PASS" and scope_ok) else 1
    if not (args.rollout_dir and args.thread and args.turn and args.expect_model and args.expect_effort):
        raise Refused("bad_args", "need --call or --rollout-dir/--thread/--turn/--expect-model/--expect-effort")
    res = verify_turn(Path(args.rollout_dir), args.thread, args.turn, args.expect_model, args.expect_effort.lower(),
                      args.expect_sandbox, args.expect_approval, expect_cwd=args.expect_cwd,
                      subagent_wait=args.subagent_wait)
    emit(format_call_line(res))
    return 0 if res["verdict"] == "PASS" else 1


# ---------------------------------------------------------------- 子命令：close

def cmd_close(args: argparse.Namespace) -> int:
    """关闭交互界面的会话：要求已有保存的判定；锁内写 closed_at／closed_by_caller，再按确切名 kill-session。"""
    host_check()
    cpath, call = load_call(args.call)
    if call.get("mode") != "tui":
        raise Refused("role_mode", "close_only_tui")
    turns = call.get("turns") or []
    if not turns or not turns[0].get("verdict"):
        raise Refused("bad_args", "no_saved_verdict_run_collect_first")
    name = call.get("tmux_session")

    def upd(c: Dict[str, Any]) -> None:
        c["closed_at"] = now_et().isoformat(timespec="seconds")
        c["closed_by_caller"] = True
    update_call(cpath, upd)
    if name:
        run_tmux(["kill-session", "-t", f"={name}"])  # 会话已不存在也算成功
    emit(f"CODEX_CLOSE=PASS call={call['call_id']} session={name or '-'}")
    return 0


# ---------------------------------------------------------------- 命令行

class BadArgs(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise BadArgs(message)


def nonneg_float(s: str) -> float:
    try:
        v = float(s)
    except ValueError:
        raise argparse.ArgumentTypeError(f"不是数字：{s}")
    if v < 0 or v != v:
        raise argparse.ArgumentTypeError(f"不能为负：{s}")
    return v


def build_parser() -> argparse.ArgumentParser:
    ap = Parser(prog="codex_call.py", description="Claude Code 调用 Codex CLI 的包装脚本（第 39 条）")
    sub = ap.add_subparsers(dest="cmd", required=True, parser_class=Parser)

    sub.add_parser("models", help="读实时模型目录，打印三族选中的型号与 CLI 版本")

    def common(p: argparse.ArgumentParser, with_schema: bool) -> None:
        p.add_argument("--as", dest="policy_role", help="分工表角色（必填）")
        p.add_argument("--role", help="兼容参数，须与 --as 映射出的机制角色一致")
        p.add_argument("--prompt", required=True, help="任务正文文件")
        p.add_argument("--cwd", required=True, help="调用方目录")
        p.add_argument("--out", required=True, help="输出根目录；本次调用写到 <out>/<调用编号>/")
        p.add_argument("--effort")
        p.add_argument("--model")
        p.add_argument("--sessions-root")
        if with_schema:
            p.add_argument("--schema")
            p.add_argument("--image")

    def wait_opt(p: argparse.ArgumentParser) -> None:
        p.add_argument("--subagent-wait", type=nonneg_float, default=DEFAULT_SUBAGENT_WAIT,
                       help="后代仍在运行时最多等待的秒数（默认 60）")

    def dirty_opt(p: argparse.ArgumentParser) -> None:
        p.add_argument("--allow-dirty", action="append", default=[], metavar="PATH",
                       help="仅 build：起跑前允许存在的已知未提交改动（git status --porcelain 里的路径，可重复）")

    p = sub.add_parser("run", help="非交互起一次调用")
    common(p, True)
    p.add_argument("--detach", action="store_true")
    dirty_opt(p)
    wait_opt(p)

    p = sub.add_parser("tui", help="交互界面方式起一次调用（tmux，不阻塞）")
    common(p, False)
    p.add_argument("--send-task", action="store_true",
                   help="仅 operate：本任务即主会话下达的、带用户已确认终稿的发送任务")

    p = sub.add_parser("claude-tui", help="在 tmux 启动 Claude 交互会话")
    p.add_argument("--as", dest="policy_role", help="分工表角色（必填）")
    p.add_argument("--prompt", required=True)
    p.add_argument("--cwd", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--effort")

    p = sub.add_parser("collect", help="绑定交互界面或 --detach 的调用并取结果")
    p.add_argument("--call", required=True)
    p.add_argument("--timeout", type=nonneg_float, default=1800.0)
    wait_opt(p)

    p = sub.add_parser("resume", help="续接本脚本记录的非交互 review 或 build")
    p.add_argument("--call", required=True)
    p.add_argument("--prompt", required=True)
    p.add_argument("--effort")
    dirty_opt(p)
    wait_opt(p)

    p = sub.add_parser("verify", help="核验某一轮")
    p.add_argument("--call")
    p.add_argument("--turn", help="与 --call 连用为 call.json 里第几轮（从 0 起）；与 --rollout-dir 连用为 turn_id")
    p.add_argument("--rollout-dir")
    p.add_argument("--thread")
    p.add_argument("--expect-model")
    p.add_argument("--expect-effort")
    p.add_argument("--expect-sandbox")
    p.add_argument("--expect-approval")
    p.add_argument("--expect-cwd")
    wait_opt(p)

    p = sub.add_parser("close", help="关闭交互界面调用的 tmux 会话（须已有保存的判定）")
    p.add_argument("--call", required=True)

    p = sub.add_parser("record-exit", help=argparse.SUPPRESS)
    p.add_argument("--call", required=True)
    p.add_argument("--code", required=True, type=int)
    return ap


PATH_ARGS = ("prompt", "cwd", "out", "schema", "image", "sessions_root", "call", "rollout_dir")


def absolutize(args: argparse.Namespace) -> None:
    """路径参数在接收时按调用方当前目录转成绝对路径（Sol 8）。"""
    for attr in PATH_ARGS:
        v = getattr(args, attr, None)
        if isinstance(v, str) and v:
            setattr(args, attr, os.path.abspath(os.path.expanduser(v)))
    if hasattr(args, "sessions_root") and getattr(args, "cmd", "") in ("run", "tui"):
        if not args.sessions_root:
            args.sessions_root = str(default_sessions_root())


def main(argv: Optional[Sequence[str]] = None) -> int:
    handlers = {"models": cmd_models, "run": cmd_run, "tui": cmd_tui, "claude-tui": cmd_claude_tui,
                "collect": cmd_collect,
                "resume": cmd_resume, "verify": cmd_verify, "close": cmd_close, "record-exit": cmd_record_exit}
    try:
        args = build_parser().parse_args(argv)
        absolutize(args)
        return handlers[args.cmd](args)
    except BadArgs as e:
        emit(f"CODEX_CALL=REFUSED reason=bad_args detail={qd(e)}")
        return 2
    except Refused as e:
        emit(f"CODEX_CALL=REFUSED reason={e.reason}" + (f" detail={qd(e.detail)}" if e.detail else ""))
        return 2
    except Failed as e:
        emit(f"CODEX_CALL=FAIL reason={e.reason}" + (f" detail={qd(e.detail)}" if e.detail else ""))
        return 1
    except CatalogError as e:
        emit(f"CODEX_CALL=FAIL reason=model_unavailable detail={qd(e)}")
        return 1
    except SystemExit as e:  # argparse --help 等
        return int(e.code or 0) if isinstance(e.code, int) else 0
    except Exception as e:  # 任何其他异常也要落一行具名判定
        traceback.print_exc(file=sys.stderr)
        emit(f"CODEX_CALL=FAIL reason=internal detail={qd(type(e).__name__ + ':' + str(e))}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
