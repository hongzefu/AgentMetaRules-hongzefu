#!/usr/bin/env python3
"""Claude Code 调用本机 Codex CLI 的包装脚本（AGENTS.md 第 39 条，计划 1205-claude-codex-cli-plan.html 第二部分 1.1）。

只用标准库，经 ``uv run --no-project python scripts/codex_call.py <子命令> ...`` 运行。

子命令：
- ``models``：读 ``codex debug models`` 实时目录，打印三族各自选中的型号与 CLI 版本。
- ``run``：非交互（``codex exec --json``）起一次 review／think／explore／draw，绑定会话与轮次后核验；
  ``--detach`` 时写 run.sh 放进 detached tmux，结束后由 ``collect`` 绑定与核验。
- ``tui``：交互界面方式起 review／think／draw／chat／operate，放进 detached tmux，不阻塞。
- ``collect``：绑定交互界面或 ``--detach`` 的调用，等该轮完成后取结果并核验。
- ``resume``：续接本脚本记录的非交互 review，重新显式传模型、强度、审批与只读沙箱并核验新一轮。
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
    "review": {"family": "sol", "default_effort": "high", "sandbox": "read-only", "approval": "never",
               "header": "standard", "schema": True},
    "think": {"family": "astra", "default_effort": "high", "sandbox": "read-only", "approval": "never",
              "header": "standard", "schema": False},
    "explore": {"family": "luna", "default_effort": "high", "sandbox": "read-only", "approval": "never",
                "header": "standard", "schema": False},
    "draw": {"family": "astra", "default_effort": "high", "sandbox": "workspace-write", "approval": "never",
             "header": "standard", "schema": False},
    "chat": {"family": "astra", "default_effort": "high", "sandbox": None, "approval": None,
             "header": "chat", "schema": False},
    "operate": {"family": "sol", "default_effort": "high", "sandbox": None, "approval": None,
                "header": "chat", "schema": False},
}

SUBCOMMAND_ROLES: Dict[str, Tuple[str, ...]] = {
    "run": ("review", "think", "explore", "draw"),
    "tui": ("review", "think", "draw", "chat", "operate"),
    "resume": ("review",),
}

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


def host_check() -> None:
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


# ---------------------------------------------------------------- 型号与强度

def effort_rank(effort: Optional[str]) -> int:
    if effort is None:
        return -1
    e = str(effort).strip().strip('"').lower()
    return EFFORT_ORDER.index(e) if e in EFFORT_ORDER else -1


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


def check_args(sub: str, role: str, effort: Optional[str], model: Optional[str]) -> str:
    """参数检查（顺序：主机 → role_mode → bad_args → effort_below_medium → luna_effort → model_not_in_family）。"""
    host_check()
    if role not in ROLES or role not in SUBCOMMAND_ROLES.get(sub, ()):
        raise Refused("role_mode")
    spec = ROLES[role]
    eff = (effort or spec["default_effort"]).strip().lower()
    if eff not in EFFORT_ORDER:
        raise Refused("bad_args", f"effort={eff}")
    if effort_rank(eff) < effort_rank("medium"):
        raise Refused("effort_below_medium")
    if spec["family"] == "luna" and eff != "high":
        raise Refused("luna_effort")
    if model is not None and not in_family(model, spec["family"]):
        raise Refused("model_not_in_family")
    return eff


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


def header_text(role: str) -> str:
    name = "codex_call_header.md" if ROLES[role]["header"] == "standard" else "codex_call_header_chat.md"
    return (templates_dir() / name).read_text(encoding="utf-8")


def build_prompt(call_id: str, role: str, body: str, luna_model: str,
                 caller_dir: Optional[str] = None, send_task: bool = False) -> str:
    header = header_text(role).replace("{SUBAGENT_LINE}", subagent_line(luna_model, role))
    header = header.replace("{SEND_LINE}", OPERATE_SEND_LINE if (role == "operate" and send_task) else "")
    parts = [f"CODEX_CALL_ID={call_id}", header.rstrip("\n")]
    if role == "draw" and caller_dir:
        parts.append(f"调用方目录（只读上下文）：{caller_dir}")
    parts.append(body.rstrip("\n"))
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
        "approval": approval, "cwd": cwd, "rollout": str(path),
        "subagents": [{k: v for k, v in n.items() if k != "rollout"} for n in nodes],
        "subagent_commands": sub_cmds, "subagent_flags": {k: v for k, v in flags.items() if v},
        "last_agent_message": ro.turn_completed[turn_id].get("last_agent_message"),
    }

    reasons: List[str] = []
    if expect.get("model") and model != expect["model"]:
        reasons.append("model")
    if expect.get("effort") and effort_rank(effort) < effort_rank(expect["effort"]):
        reasons.append("effort")
    if expect.get("sandbox") and sandbox != expect["sandbox"]:
        reasons.append("sandbox")
    if expect.get("approval") and approval != expect["approval"]:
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
                subagent_wait: float = 0.0) -> Dict[str, Any]:
    """核验一轮。后代仍在运行或记录未落盘时有限等待（subagent_wait 秒），仍不完整即 UNVERIFIED。"""
    expect = {"model": expect_model, "effort": expect_effort, "sandbox": expect_sandbox,
              "approval": expect_approval, "exit_code": exit_code, "schema_errors": schema_errors,
              "cwd": expect_cwd}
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


def exec_argv(model: str, effort: str, sandbox: str, workdir: str, schema: Optional[str],
              image: Optional[str], report: Path) -> List[str]:
    argv = [codex_bin(), "exec", "-m", model, "-c", f'model_reasoning_effort="{effort}"',
            "-c", 'approval_policy="never"', "-s", sandbox, "-C", workdir, "--skip-git-repo-check", "--json"]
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
    effort = check_args(sub, args.role, args.effort, args.model)
    check_inputs(args)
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
    fam = select_family(cat, ROLES[args.role]["family"])
    if not args.model and not fam:
        raise CatalogError(f"目录里没有可见的 {ROLES[args.role]['family']} 族型号")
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
    prompt = build_prompt(call_id, role, body, luna, caller_dir=caller, send_task=send_task)
    if mode == "tui" and len(prompt.encode()) > TUI_PROMPT_LIMIT:
        raise Refused("prompt_too_large", f"bytes={len(prompt.encode())}")
    (out / "prompt.full.md").write_text(prompt, encoding="utf-8")
    schema = getattr(args, "schema", None)
    if not schema and spec["schema"] and mode == "run":
        schema = str(templates_dir() / "codex_review_schema.json")
    call = {
        "call_id": call_id, "role": role, "mode": mode, "detach": bool(getattr(args, "detach", False)),
        "model": model, "effort": effort, "sandbox": spec["sandbox"], "approval": spec["approval"],
        "caller_dir": caller, "workdir": workdir, "out_dir": str(out), "tmux_session": None,
        "schema": schema, "image": getattr(args, "image", None), "luna_model": luna,
        "sessions_root": args.sessions_root, "started_at": time.time(),
        "started_at_et": now_et().isoformat(timespec="seconds"),
        "next_model": getattr(args, "next_model", None),
        "turns": [{"call_id": call_id, "prompt": "prompt.full.md", "report": "report.md", "model": model,
                   "effort": effort, "sandbox": spec["sandbox"], "approval": spec["approval"],
                   "cwd": workdir, "exit_code": None}],
        "exit_code": None, "attempts": [],
    }
    write_json(out / "call.json", call)
    return call_id, out, call


def finalize_bound(cpath: Path, idx: int, thread: str, turn: str, exit_code: Optional[int],
                   schema: Optional[str], subagent_wait: float, report_from_rollout: bool,
                   report_src: Optional[Path] = None, mode: str = "run") -> Dict[str, Any]:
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
    text = "" if report_from_rollout else read_text(report_src or report_path)
    if not text.strip() and isinstance(last, str):
        text = last
    if not text.strip():
        with contextlib.suppress(FileNotFoundError):
            report_path.unlink()
        res = {"verdict": "FAIL", "reason": "empty_report", "fields": {"thread": thread, "turn": turn},
               "details": {}}
    else:
        report_path.write_text(text, encoding="utf-8")
        schema_errors = check_report_schema(text, schema) if schema else None
        res = verify_turn(root, thread, turn, rec.get("model"), rec.get("effort"), rec.get("sandbox"),
                          rec.get("approval"), exit_code=exit_code, schema_errors=schema_errors,
                          expect_cwd=rec.get("cwd"), subagent_wait=subagent_wait)
        res["details"]["schema_errors"] = schema_errors or []

    def upd(c: Dict[str, Any]) -> None:
        apply_exit_override(c, idx, res, mode)
        c["turns"][idx].update({"thread_id": thread, "turn_id": turn, "verdict": res["verdict"],
                                "reason": res["reason"], "verify": res["details"], "fields": res["fields"]})
    update_call(cpath, upd)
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
    report = out / "report.md"
    q = shlex.quote

    if args.detach:
        argv = exec_argv(cands[0], effort, spec["sandbox"], call["workdir"], call["schema"], call["image"], report)
        log = out / "run.log"
        script = "\n".join([
            "#!/bin/bash",
            "# codex_call.py 生成的后台运行脚本：输出 tee 到 run.log；退出码写回 call.json 成功后才追加 EXIT_CODE=",
            "set -o pipefail",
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
        rc = run_tmux(["new-session", "-d", "-s", name, f"bash {q(str(out / 'run.sh'))}"])
        if rc != 0:
            emit(f"CODEX_CALL=FAIL reason=exit call={call_id} role={args.role} detail=tmux_new_session_rc_{rc}")
            return 1
        emit(f"CODEX_CALL=STARTED call={call_id} role={args.role} mode=detach session={name} "
             f"log={q(str(log))} call_json={q(str(cpath))}")
        return 0

    used = cands[0]
    root = Path(call["sessions_root"])
    # 只尝试一次，不自动换型号；codex 的 -o 先写到暂存文件，零退出且唯一绑定成功后才发布为 report.md
    pending = out / "report.pending.md"
    argv = exec_argv(used, effort, spec["sandbox"], call["workdir"], call["schema"], call["image"], pending)
    with open(out / "prompt.full.md", "rb") as fin, open(out / "events.jsonl", "wb") as fev, \
            open(out / "stderr.log", "wb") as ferr:
        try:
            rc: int = subprocess.run(argv, stdin=fin, stdout=fev, stderr=ferr).returncode
        except OSError as e:
            ferr.write(str(e).encode())
            rc = 127
    update_call(cpath, lambda c: c["attempts"].append({"model": used, "exit_code": rc}))

    def upd(c: Dict[str, Any]) -> None:
        c["model"] = used
        c["exit_code"] = rc
        c["turns"][0].update(model=used, exit_code=rc)
    update_call(cpath, upd)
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
    res = finalize_bound(cpath, 0, thread, turn, 0, call["schema"], args.subagent_wait, report_from_rollout=False,
                         report_src=pending, mode="run")
    with contextlib.suppress(FileNotFoundError):
        pending.unlink()
    emit(format_call_line(res, call_id, args.role))
    return 0 if res["verdict"] == "PASS" else 1


def cmd_record_exit(args: argparse.Namespace) -> int:
    """run.sh／tui.sh 内部用：把退出码写进 call.json；成功才返回 0。"""
    cpath = Path(args.call)
    code = int(args.code)

    def upd(c: Dict[str, Any]) -> None:
        c["exit_code"] = code
        if c.get("turns"):
            c["turns"][0]["exit_code"] = code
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
    if spec["sandbox"] is not None:
        parts += ["-c", q('approval_policy="never"'), "-s", q(spec["sandbox"])]
    parts += ["-C", q(call["workdir"]), f'"$(cat {q(str(out / "prompt.full.md"))})"']
    (out / "tui.sh").write_text("\n".join([
        "#!/bin/bash",
        "# codex_call.py 生成的交互界面启动脚本；退出后把退出码写回 call.json",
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
    rc = run_tmux(["new-session", "-d", "-x", "120", "-y", "40", "-s", name, f"bash {q(str(out / 'tui.sh'))}"])
    if rc != 0:
        emit(f"CODEX_CALL=FAIL reason=exit call={call_id} role={args.role} detail=tmux_new_session_rc_{rc}")
        return 1
    emit(f"CODEX_CALL=STARTED call={call_id} role={args.role} mode=tui session={name} call_json={q(str(cpath))}")
    emit(f"ATTACH: tmux attach -t '={name}'")
    return 0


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
    update_call(cpath, lambda c: c["turns"][0].update(verdict="FAIL", reason=reason) if c.get("turns") else None)


def _persisted_exit(cpath: Path) -> Optional[int]:
    with call_lock(cpath):
        return read_json(cpath).get("exit_code")


def cmd_collect(args: argparse.Namespace) -> int:
    cpath, call = load_call(args.call)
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
                return 1
            if not alive:
                # 会话已消失却没有已持久化的退出码
                _record_fail(cpath, "exited")
                emit(f"CODEX_COLLECT=FAIL reason=exited call={call_id}")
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
    if not detach:
        # 交互界面：报告只取绑定轮自己的最终回答；先删掉旧报告
        with contextlib.suppress(FileNotFoundError):
            (cpath.parent / "report.md").unlink()
    last = ro.turn_completed[turn].get("last_agent_message")
    if not detach and not (isinstance(last, str) and last.strip()):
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
        return 1
    if res["reason"] == "empty_report":
        emit(f"CODEX_COLLECT=FAIL reason=empty_report call={call_id} thread={thread} turn={turn}")
        return 1
    emit(f"CODEX_COLLECT=PASS call={call_id} thread={thread} turn={turn} extra_turns={extra}")
    emit(format_call_line(res, call_id, role))
    return 0 if res["verdict"] == "PASS" else 1


# ---------------------------------------------------------------- 子命令：resume

def cmd_resume(args: argparse.Namespace) -> int:
    host_check()  # 先于读取调用文件
    effort_arg = args.effort.lower() if args.effort else None
    if effort_arg is not None and effort_arg not in EFFORT_ORDER:
        raise Refused("bad_args", f"effort={effort_arg}")
    cpath, call = load_call(args.call)
    if call.get("role") not in SUBCOMMAND_ROLES["resume"] or call.get("mode") != "run":
        raise Refused("role_mode")
    effort = effort_arg or call.get("effort") or "high"
    if effort_rank(effort) < effort_rank("medium"):
        raise Refused("effort_below_medium")
    if not (os.path.exists(args.prompt) and not os.path.isdir(args.prompt)):
        raise Failed("input_missing", f"prompt={args.prompt}")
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
    model = call["model"]
    schema = call.get("schema") or str(templates_dir() / "codex_review_schema.json")
    body = Path(args.prompt).read_text(encoding="utf-8")

    def alloc(c: Dict[str, Any]) -> Tuple[int, str]:
        n = len(c["turns"])
        rid = f"{c['call_id']}.r{n}"
        c["turns"].append({"call_id": rid, "prompt": f"prompt.r{n}.md", "report": f"report.r{n}.md",
                           "model": model, "effort": effort, "sandbox": "read-only", "approval": "never",
                           "cwd": first_cwd, "exit_code": None, "status": "running"})
        return n, rid
    n, rid = update_call(cpath, alloc)  # 加锁分配轮次，并发 resume 得到不同的 .r<n>
    out = cpath.parent
    (out / f"prompt.r{n}.md").write_text(f"CODEX_CALL_ID={rid}\n{body.rstrip(chr(10))}\n", encoding="utf-8")
    argv = [codex_bin(), "exec", "resume", thread, "-m", model, "-c", f'model_reasoning_effort="{effort}"',
            "-c", 'approval_policy="never"', "-c", 'sandbox_mode="read-only"', "--skip-git-repo-check", "--json",
            "--output-schema", schema, "-o", str(out / f"report.r{n}.md"), "-"]
    with open(out / f"prompt.r{n}.md", "rb") as fin, open(out / f"events.r{n}.jsonl", "wb") as fev, \
            open(out / f"stderr.r{n}.log", "wb") as ferr:
        try:
            rc = subprocess.run(argv, stdin=fin, stdout=fev, stderr=ferr, cwd=call["workdir"]).returncode
        except OSError as e:
            ferr.write(str(e).encode())
            rc = 127
    update_call(cpath, lambda c: c["turns"][n].update(exit_code=rc, status="done"))
    if rc != 0:
        emit(f"CODEX_CALL=FAIL reason=exit call={rid} role=review exit_code={rc}")
        return 1
    turn, why = bind_in_thread(root, thread, rid)
    if turn is None:
        emit(f"CODEX_CALL=UNVERIFIED reason={why} call={rid} role=review thread={thread}")
        return 1
    ro = Rollout(find_rollout(root, thread))  # type: ignore[arg-type]
    ctx = ro.turn_contexts.get(turn) or {}
    if not ctx:
        emit(f"CODEX_CALL=UNVERIFIED reason=no_turn_context call={rid} role=review thread={thread}")
        return 1
    sb = _ctx_sandbox(ctx)
    if sb != "read-only":
        update_call(cpath, lambda c: c["turns"][n].update(thread_id=thread, turn_id=turn, verdict="UNSUPPORTED",
                                                          reason="sandbox"))
        emit(f"RESUME=UNSUPPORTED reason=sandbox call={rid} sandbox={sb}")
        return 1
    if norm_path(ctx.get("cwd")) != norm_path(first_cwd):
        update_call(cpath, lambda c: c["turns"][n].update(thread_id=thread, turn_id=turn, verdict="UNSUPPORTED",
                                                          reason="cwd"))
        emit(f"RESUME=UNSUPPORTED reason=cwd call={rid}")
        return 1
    res = finalize_bound(cpath, n, thread, turn, 0, schema, args.subagent_wait, report_from_rollout=False)
    emit(format_call_line(res, rid, "review"))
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
        turns = call.get("turns") or []
        if idx >= len(turns):
            emit(f"CODEX_CALL=UNVERIFIED reason=no_turn call={call.get('call_id')}")
            return 1
        rec = turns[idx]
        # 先处理已持久化的失败，再看是否已绑定
        ec = rec.get("exit_code") if idx > 0 else call.get("exit_code", rec.get("exit_code"))
        if ec not in (None, 0):
            update_call(cpath, lambda c: c["turns"][idx].update(verdict="FAIL", reason="exit"))
            emit(f"CODEX_CALL=FAIL reason=exit call={rec.get('call_id')} role={call.get('role', '-')} "
                 f"exit_code={ec}")
            return 1
        if rec.get("reason") in ("exit", "exited") and ec != 0:
            emit(f"CODEX_CALL=FAIL reason={rec['reason']} call={rec.get('call_id')} role={call.get('role', '-')}")
            return 1
        if not rec.get("thread_id") or not rec.get("turn_id"):
            emit(f"CODEX_CALL=UNVERIFIED reason=unbound call={rec.get('call_id')}")
            return 1
        # 重新确认报告文件存在且非空
        report_text = read_text(cpath.parent / rec.get("report", "report.md"))
        if not report_text.strip():
            res = {"verdict": "FAIL", "reason": "empty_report",
                   "fields": {"thread": rec["thread_id"], "turn": rec["turn_id"]}, "details": {}}
        else:
            schema = call.get("schema") if call.get("mode") == "run" else None
            schema_errors = check_report_schema(report_text, schema) if schema else None
            res = verify_turn(Path(call["sessions_root"]), rec["thread_id"], rec["turn_id"], rec.get("model"),
                              rec.get("effort"), rec.get("sandbox"), rec.get("approval"),
                              exit_code=rec.get("exit_code"), schema_errors=schema_errors,
                              expect_cwd=rec.get("cwd"), subagent_wait=args.subagent_wait)
            res["details"]["schema_errors"] = schema_errors or []

        def upd(c: Dict[str, Any]) -> None:  # 打印判定前先把本次核验结果写回 call.json（同一把锁内重读退出码）
            apply_exit_override(c, idx, res, "verify")
            c["turns"][idx].update({"verdict": res["verdict"], "reason": res["reason"], "verify": res["details"],
                                    "fields": res["fields"], "verified_at": time.time()})
        update_call(cpath, upd)
        emit(format_call_line(res, rec.get("call_id", "-"), call.get("role", "-")))
        return 0 if res["verdict"] == "PASS" else 1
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
        p.add_argument("--role", required=True)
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

    p = sub.add_parser("run", help="非交互起一次调用")
    common(p, True)
    p.add_argument("--detach", action="store_true")
    wait_opt(p)

    p = sub.add_parser("tui", help="交互界面方式起一次调用（tmux，不阻塞）")
    common(p, False)
    p.add_argument("--send-task", action="store_true",
                   help="仅 operate：本任务即主会话下达的、带用户已确认终稿的发送任务")

    p = sub.add_parser("collect", help="绑定交互界面或 --detach 的调用并取结果")
    p.add_argument("--call", required=True)
    p.add_argument("--timeout", type=nonneg_float, default=1800.0)
    wait_opt(p)

    p = sub.add_parser("resume", help="续接本脚本记录的非交互 review")
    p.add_argument("--call", required=True)
    p.add_argument("--prompt", required=True)
    p.add_argument("--effort")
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
    handlers = {"models": cmd_models, "run": cmd_run, "tui": cmd_tui, "collect": cmd_collect,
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
