#!/usr/bin/env python3
"""codex_call.py 的单测（用 unittest，不起真实 codex 或 Claude）。

运行：``uv run --no-project python scripts/test_codex_call.py``，末行打印
``CODEX_CALL_TESTS=PASS n=<用例数>`` 或 ``CODEX_CALL_TESTS=FAIL ...``。

真实 codex 与 tmux 分别由临时目录里的假可执行文件替代（环境变量 CODEX_CALL_CODEX_BIN、CODEX_CALL_TMUX_BIN）：
- 假 codex 按参数写出与真实格式相同的会话记录（session_meta／task_started 带 turn_attribution／turn_context／
  task_complete），支持 ``debug models``、``--version``、``exec``、``exec resume`` 与交互方式；
- 假 tmux 不执行命令：new-session 只记录参数并立即返回，has-session 按「存活标记文件」是否存在回答。
  后台与交互界面的时序（日志追加、退出码写回、会话消失）由测试分步驱动。
- 长提示词回归另用私有 tmux socket 执行启动脚本，Claude 由 printf 桩替代。
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import uuid
from pathlib import Path
from unittest import mock

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import codex_call as cc  # noqa: E402
import policy_sync  # noqa: E402

SAMPLES = HERE / "testdata" / "codex_rollouts"
SCRIPT = HERE / "codex_call.py"
PRINT_TERM_WALL_URL = cc.print_term_wall_url
POLICY_ROLE = {"review": "review_plan_cx", "build": "code", "explore": "cx_explore", "draw": "draw_cx",
               "research": "research_cx"}
DEFAULT_POLICY_PATH = HERE.parent / "policy" / "model-policy.json"


@pytest.mark.parametrize("policy_role", sorted(policy_sync.load_policy(DEFAULT_POLICY_PATH)["layers"]["default"]))
def test_tui_accepts_each_policy_role_on_codex(policy_role, tmp_path, monkeypatch):
    repo = tmp_path / "RoboMME-2-v3"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    model = "codex:luna" if policy_role in {"cx_explore", "cx_web", "explore", "research_web"} else "codex:sol"
    effort = "high" if policy_role in policy_sync.HIGH_ROLES else "medium"
    policy = policy_sync.load_policy(DEFAULT_POLICY_PATH)
    policy["layers"]["projects"]["robomme2"][policy_role] = {"m": model, "e": effort}
    policy_path = tmp_path / "model-policy.json"
    policy_path.write_text(json.dumps(policy), encoding="utf-8")
    monkeypatch.setenv("AGENT_POLICY_FILE", str(policy_path))
    monkeypatch.delenv("AGENT_CALL_PARENT", raising=False)
    monkeypatch.setattr(cc, "host_check", lambda: "test-machine")
    args = cc.build_parser().parse_args([
        "tui", "--as", policy_role, "--cwd", str(repo), "--prompt", "x", "--out", "y",
    ])

    assert cc.check_args("tui", args) == effort
    assert args.policy["resolved"]["host"] == "codex"


class StubPolicyError(Exception):
    @property
    def reason(self):
        return str(self)

# 样本里的 thread / turn（样本由真实记录脱敏重建）
SOL2_THREAD = "01a24837-f8d8-7081-81bc-289f27808330"
SOL2_TURN1 = "01a24837-fc51-7ea2-8374-7ae1749a7e02"
SOL2_TURN2 = "01a24839-867c-78e2-9da4-15c018e0a1af"
PARENT_THREAD = "01a24837-f8d8-70b1-a74d-20864c5e960d"
PARENT_TURN = "01a24837-fc9f-7060-a3a7-666274a94437"
CHILD_A = "01a24838-164b-79b2-9aa0-312df1fa4d12"
CHILD_B = "01a24838-2501-76d0-b57e-bd44e3ef2564"
LUNA_THREAD = "01a24837-f8d7-7040-993c-65e67796853d"
LUNA_TURN = "01a24837-fbce-7651-976b-346fdaf05dc1"
TUI_THREAD = "01a24855-56f9-74e1-b012-b0650b984e09"
TUI_TURN = "01a24855-572d-7e10-9dd9-3620d6e8de07"
TUI_CHILD_A = "01a24855-8916-75f0-a619-d12d4de04194"
TUI_CHILD_B = "01a24855-a67d-7150-8f3f-bfc6f183f06c"
TUI_CALL_ID = "review-1205173121-aff0"

CATALOG = {"models": [
    {"slug": "gpt-6.2-sol", "visibility": "list"},
    {"slug": "gpt-6.2-astra", "visibility": "list"},
    {"slug": "gpt-6.1-terra", "visibility": "list"},
    {"slug": "gpt-reserve", "visibility": "hide"},
    {"slug": "gpt-6.1-sol", "visibility": "list"},
    {"slug": "gpt-6-astra", "visibility": "list"},
    {"slug": "gpt-6-sol", "visibility": "list"},
    {"slug": "gpt-6-luna", "visibility": "list"},
    {"slug": "gpt-6.3-sol", "visibility": "hide"},
    {"slug": "gpt-5.6-sol", "visibility": "hide"},
    {"slug": "gpt-5.6-terra", "visibility": "hide"},
    {"slug": "gpt-5.6-luna", "visibility": "list"},
    {"slug": "gpt-7-luna", "visibility": "hide"},
    {"slug": "codex-auto-review", "visibility": "hide"},
]}

FAKE_CODEX = r'''
import json, os, subprocess, sys, uuid
args = sys.argv[1:]
log = os.environ.get("FAKE_CODEX_LOG")
if log:
    with open(log, "a") as f:
        f.write(json.dumps({"argv": args, "cwd": os.getcwd(), "parent": os.environ.get("AGENT_CALL_PARENT")}) + "\n")
if args[:1] == ["--version"]:
    print("codex-cli 9.9.9-fake"); sys.exit(0)
if args[:2] == ["debug", "models"]:
    sys.stdout.write(open(os.environ["FAKE_CODEX_CATALOG"]).read()); sys.exit(0)

def opt(name, default=None):
    return args[args.index(name) + 1] if name in args else default

cfg = {}
for i, a in enumerate(args):
    if a == "-c":
        k, v = args[i + 1].split("=", 1)
        cfg[k] = v.strip('"')
model = opt("-m")
interactive = "exec" not in args
resume = (not interactive) and "resume" in args[1:]
unavail = [x for x in os.environ.get("FAKE_CODEX_UNAVAILABLE", "").split(",") if x]
if model in unavail:
    sys.stderr.write("Error: model %s not found\n" % model); sys.exit(1)
prompt = args[-1] if interactive else sys.stdin.read()
root = os.environ["FAKE_CODEX_SESSIONS"]
day = os.path.join(root, "2026", "12", "05")
os.makedirs(day, exist_ok=True)
ts = "2026-12-05T22:00:00.000Z"
if resume:
    tid = args[args.index("resume") + 1]
    path = [os.path.join(day, n) for n in os.listdir(day) if n.endswith(tid + ".jsonl")][0]
    recs = []
else:
    tid = str(uuid.uuid4())
    path = os.path.join(day, "rollout-2026-12-05T22-00-00-%s.jsonl" % tid)
    recs = [{"timestamp": ts, "type": "session_meta", "payload": {"id": tid, "timestamp": ts,
             "cwd": opt("-C", os.getcwd()), "source": "cli" if interactive else "exec", "cli_version": "9.9.9"}}]
sandbox = opt("-s") or cfg.get("sandbox_mode") or "workspace-write"
if resume and os.environ.get("FAKE_CODEX_RESUME_SANDBOX"):
    sandbox = os.environ["FAKE_CODEX_RESUME_SANDBOX"]
effort = os.environ.get("FAKE_CODEX_ACTUAL_EFFORT") or cfg.get("model_reasoning_effort", "high")
cwd = os.environ.get("FAKE_CODEX_CWD") or opt("-C") or os.getcwd()
if resume and os.environ.get("FAKE_CODEX_RESUME_CWD"):
    cwd = os.environ["FAKE_CODEX_RESUME_CWD"]
reviewer = "auto_review" if "--approve-for-me" in args else None
if os.environ.get("FAKE_CODEX_REVIEWER") is not None:
    reviewer = os.environ["FAKE_CODEX_REVIEWER"] or None
approval = cfg.get("approval_policy", "on-request")
if resume and os.environ.get("FAKE_CODEX_RESUME_REVIEWER") is not None:
    reviewer = os.environ["FAKE_CODEX_RESUME_REVIEWER"] or None
# build 测试用：在工作目录里执行一段 shell（模拟 Codex 改文件、提交、push 等），环境原样继承
sh = os.environ.get("FAKE_CODEX_RESUME_SHELL" if resume else "FAKE_CODEX_SHELL")
if sh:
    subprocess.run(sh, shell=True, cwd=opt("-C") or os.getcwd())
report = os.environ.get("FAKE_CODEX_REPORT", json.dumps({"verdict": "PASS", "findings": []}))
if os.environ.get("FAKE_CODEX_REPORT_NULL") == "1":
    report = None

def turn(text, msg, complete=True):
    t = str(uuid.uuid4())
    meta = {"turn_id": t}
    rs = [
        {"timestamp": ts, "type": "event_msg", "payload": {"type": "task_started", "turn_id": t,
         "turn_attribution": {"turn_id": t, "parent_turn_id": None, "root_turn_id": t}}},
        {"timestamp": ts, "type": "response_item", "payload": {"type": "message", "role": "user",
         "content": [{"type": "input_text", "text": "# AGENTS.md instructions\n\n<INSTRUCTIONS>"}],
         "internal_chat_message_metadata_passthrough": meta}},
        {"timestamp": ts, "type": "response_item", "payload": {"type": "message", "role": "user",
         "content": [{"type": "input_text", "text": text}], "internal_chat_message_metadata_passthrough": meta}},
        {"timestamp": ts, "type": "turn_context", "payload": {"turn_id": t,
         "model": os.environ.get("FAKE_CODEX_ACTUAL_MODEL") or model, "effort": effort,
         "sandbox_policy": {"type": sandbox}, "approval_policy": approval, "approvals_reviewer": reviewer,
         "cwd": cwd}},
    ]
    if complete:
        rs.append({"timestamp": ts, "type": "event_msg", "payload": {"type": "task_complete", "turn_id": t,
                   "last_agent_message": msg}})
    return rs
recs += turn(prompt, report)
if os.environ.get("FAKE_CODEX_GUARDIAN") == "1":
    # Auto Mode 的自动审核员子会话（真实记录形状：source.subagent.other=guardian、codex-auto-review、只读）
    ptid = [r["payload"]["turn_id"] for r in recs if r["payload"].get("type") == "task_started"][-1]
    gid, gt = str(uuid.uuid4()), str(uuid.uuid4())
    g = [{"timestamp": ts, "type": "session_meta", "payload": {"id": gid, "parent_thread_id": tid, "timestamp": ts,
          "cwd": cwd, "source": {"subagent": {"other": "guardian"}}, "thread_source": "guardian_review"}},
         {"timestamp": ts, "type": "event_msg", "payload": {"type": "task_started", "turn_id": gt,
          "turn_attribution": {"turn_id": gt, "turn_trigger": "guardian_review", "parent_turn_id": ptid,
                               "root_turn_id": ptid}}},
         {"timestamp": ts, "type": "turn_context", "payload": {"turn_id": gt, "model": "codex-auto-review",
          "effort": "low", "sandbox_policy": {"type": "read-only"}, "approval_policy": "never", "cwd": cwd}},
         {"timestamp": ts, "type": "event_msg", "payload": {"type": "task_complete", "turn_id": gt,
          "last_agent_message": "{}"}}]
    with open(os.path.join(day, "rollout-2026-12-05T22-00-01-%s.jsonl" % gid), "w") as f:
        for r in g:
            f.write(json.dumps(r) + "\n")
for i in range(int(os.environ.get("FAKE_CODEX_EXTRA_TURNS", "0"))):
    recs += turn("追加一句 %d" % i, "追加回答 %d" % i)
with open(path, "a") as f:
    for r in recs:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
if not interactive:
    print(json.dumps({"type": "thread.started", "thread_id": tid}))
    print(json.dumps({"type": "turn.completed"}))
    out = opt("-o")
    if out and report is not None:
        open(out, "w").write(report)
sys.exit(int(os.environ.get("FAKE_CODEX_EXIT", "0")))
'''

FAKE_TMUX = r'''
import json, os, sys
args = sys.argv[1:]
log = os.environ.get("FAKE_TMUX_LOG")
if log:
    with open(log, "a") as f:
        f.write(json.dumps(args) + "\n")
if args[:1] == ["has-session"]:
    sys.exit(0 if os.path.exists(os.environ.get("FAKE_TMUX_ALIVE_FILE", "/nonexistent")) else 1)
if args[:1] == ["capture-pane"]:
    print("  GPT-6-Luna high · /x\n❯")
sys.exit(int(os.environ.get("FAKE_TMUX_RC", "0")))
'''

TS = "2026-12-05T21:00:00.000Z"


def ev(t, payload, ts=TS):
    return {"timestamp": ts, "type": t, "payload": payload}


def make_rollout(dirpath: Path, thread: str, turns, parent=None, agent=None, cwd="/w", ts=TS,
                 name_ts="2026-12-05T21-00-00", parent_turn=None, attribution=True, spawn_outputs=(),
                 provenance=None, turn_parents=None):
    """造一份会话记录。turns: [(turn_id, model, effort, sandbox, user_text, tool_calls, final)]；
    final 为 None 表示该轮尚未完成。子会话的首轮带 turn_attribution.parent_turn_id。"""
    meta = {"id": thread, "timestamp": ts, "cwd": cwd, "source": "exec"}
    if parent:
        meta["parent_thread_id"] = parent
        meta["source"] = {"subagent": {"thread_spawn": {"parent_thread_id": parent, "depth": 1,
                                                        "agent_path": f"/root/{agent}"}}}
    recs = [ev("session_meta", meta, ts)]
    for i, (tid, model, effort, sandbox, text, tools, final) in enumerate(turns):
        m = {"turn_id": tid}
        st = {"type": "task_started", "turn_id": tid}
        if attribution == "no_parent_key":
            st["turn_attribution"] = {"turn_id": tid, "root_turn_id": tid}
        elif attribution:
            if turn_parents is not None:
                pt_ = turn_parents[i]
            else:
                pt_ = parent_turn if parent else None
            st["turn_attribution"] = {"turn_id": tid, "parent_turn_id": pt_, "root_turn_id": tid}
        recs.append(ev("event_msg", st, ts))
        msgs = text if isinstance(text, list) else [(text, provenance)]
        for mtext, mprov in msgs:
            mm = dict(m)
            if mprov:
                mm["content_item_metadata"] = [{"provenance": {"type": mprov}}]
            recs.append(ev("response_item", {"type": "message", "role": "user",
                                             "content": [{"type": "input_text", "text": mtext}],
                                             "internal_chat_message_metadata_passthrough": mm}, ts))
        recs.append(ev("turn_context", {"turn_id": tid, "model": model, "effort": effort,
                                        "sandbox_policy": {"type": sandbox}, "approval_policy": "never", "cwd": cwd}, ts))
        for tc in tools:
            tc = dict(tc)
            tc["internal_chat_message_metadata_passthrough"] = m
            recs.append(ev("response_item", tc, ts))
        for call_id, out in spawn_outputs:
            recs.append(ev("response_item", {"type": "function_call_output", "call_id": call_id, "output": out,
                                             "internal_chat_message_metadata_passthrough": m}, ts))
        if final is not None:
            recs.append(ev("event_msg", {"type": "task_complete", "turn_id": tid, "last_agent_message": final}, ts))
    dirpath.mkdir(parents=True, exist_ok=True)
    p = dirpath / f"rollout-{name_ts}-{thread}.jsonl"
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
    return p


def spawn(task, model="gpt-6-luna", effort="high", fork="none", raw=None):
    a = {"task_name": task, "model": model, "reasoning_effort": effort, "message": "任务"}
    if fork is not None:
        a["fork_turns"] = fork
    return {"type": "function_call", "name": "spawn_agent", "namespace": "collaboration",
            "arguments": raw if raw is not None else json.dumps(a, ensure_ascii=False), "call_id": f"call_{task}"}


def tid():
    return str(uuid.uuid4())


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cct-")).resolve()
        self.root = self.tmp / "sessions"
        self.day = self.root / "2026" / "12" / "05"
        self.day.mkdir(parents=True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        (self.bin / "fake_codex.py").write_text(FAKE_CODEX)
        (self.bin / "fake_tmux.py").write_text(FAKE_TMUX)
        for n in ("codex", "tmux"):
            w = self.bin / n
            w.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{self.bin / ("fake_" + n + ".py")}" "$@"\n')
            w.chmod(0o755)
        (self.tmp / "catalog.json").write_text(json.dumps(CATALOG))
        self.targets = self.tmp / "sync-targets.json"
        self.targets.write_text(json.dumps({"machines": {
            "_comment": "x", "ip-10-242-11-177": {"_env": "aws", "_comment": "y"}, "Some-Other-Host": {}}}))
        self.codex_log = self.tmp / "codex.log"
        self.tmux_log = self.tmp / "tmux.log"
        self.alive = self.tmp / "tmux.alive"
        self.env_backup = dict(os.environ)
        self.cwd_backup = os.getcwd()
        for k in list(os.environ):
            if k.startswith("FAKE_") or k in ("AGENTMETARULES_MACHINE", "AGENT_CALL_PARENT"):
                del os.environ[k]
        os.environ.update({
            "CODEX_CALL_CODEX_BIN": str(self.bin / "codex"),
            "CODEX_CALL_TMUX_BIN": str(self.bin / "tmux"),
            "CODEX_CALL_SYNC_TARGETS": str(self.targets),
            "CODEX_CALL_SESSIONS_ROOT": str(self.root),
            "CODEX_CALL_POLL": "0.01",
            "CODEX_CALL_ALLOW_NONINTERACTIVE": "1",  # 单测照旧覆盖 run／resume；默认拒绝另有专测
            "CODEX_CALL_READ_RETRIES": "1",
            "FAKE_CODEX_LOG": str(self.codex_log),
            "FAKE_TMUX_LOG": str(self.tmux_log),
            "FAKE_TMUX_ALIVE_FILE": str(self.alive),
            "FAKE_CODEX_CATALOG": str(self.tmp / "catalog.json"),
            "FAKE_CODEX_SESSIONS": str(self.root),
        })
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.out = self.tmp / "out"
        self.prompt = self.tmp / "prompt.md"
        self.prompt.write_text("请审查。\n", encoding="utf-8")
        self.policy_rows = {
            "review_plan_cx": ("codex", "sol", "high"),
            "code": ("codex", "sol", "high"),
            "think": ("codex", "astra", "high"),
            "cx_explore": ("codex", "luna", "high"),
            "cx_web": ("codex", "luna", "high"),
            "draw_cx": ("codex", "astra", "high"),
            "chat": ("codex", "astra", "high"),
            "operate": ("codex", "sol", "high"),
            "run": ("codex", "sol", "medium"),
            "research_cx": ("codex", "sol", "medium"),
            "explore": ("claude", "haiku", "high"),
        }
        self.policy = types.SimpleNamespace(PolicyError=StubPolicyError, resolve=mock.Mock(side_effect=self.resolve))
        for patcher in (mock.patch.dict(sys.modules, {"policy_sync": self.policy}),
                        mock.patch.object(cc.socket, "gethostname", return_value="Some-Other-Host.local"),
                        mock.patch.object(cc, "print_term_wall_url")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def resolve(self, role, *, machine_key, project):
        if role not in self.policy_rows:
            raise StubPolicyError("unknown_role")
        host, family, effort = self.policy_rows[role]
        return {"role": role, "host": host, "family": family, "effort": effort, "version": 7,
                "digest": "sha256:" + "a" * 64}

    def tearDown(self):
        os.chdir(self.cwd_backup)
        os.environ.clear()
        os.environ.update(self.env_backup)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def stage(self, sample, thread, name_ts="2026-12-05T21-59-18"):
        dst = self.day / f"rollout-{name_ts}-{thread}.jsonl"
        shutil.copy(SAMPLES / sample, dst)
        return dst

    def cli(self, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            rc = cc.main(list(argv))
        return rc, buf.getvalue()

    def assert_line(self, out, pattern, rc=None, expect_rc=None):
        """输出里必须有一行完整匹配 pattern（正则，fullmatch）；可同时断言退出码。"""
        lines = out.strip().splitlines()
        self.assertTrue(any(re.fullmatch(pattern, ln) for ln in lines), f"未匹配：{pattern}\n实际：\n{out}")
        if expect_rc is not None:
            self.assertEqual(rc, expect_rc, out)

    def codex_calls(self):
        if not self.codex_log.exists():
            return []
        return [json.loads(x) for x in self.codex_log.read_text().splitlines() if x.strip()]

    def exec_calls(self):
        return [c["argv"] for c in self.codex_calls()
                if c["argv"][:2] != ["debug", "models"] and c["argv"][:1] != ["--version"]]

    def only_call_json(self, out=None):
        hits = list((out or self.out).glob("*/call.json"))
        self.assertEqual(len(hits), 1, hits)
        return hits[0]

    def run_script(self, path):
        return subprocess.run(["bash", str(path)], capture_output=True, text=True).returncode


ID = r"[a-z]+-\d{10}-[0-9a-f]{4}"
UUIDR = r"[0-9a-f-]{36}"


class TestSelection(Base):
    def test_family_selection(self):
        self.assertEqual(cc.select_family(CATALOG, "sol"), ["gpt-6.2-sol", "gpt-6.1-sol", "gpt-6-sol"])
        self.assertEqual(cc.select_family(CATALOG, "astra"), ["gpt-6.2-astra", "gpt-6-astra"])
        self.assertEqual(cc.select_family(CATALOG, "luna"), ["gpt-6-luna"])  # gpt-5.6-luna 与隐藏的 gpt-7-luna 不选

    def test_top_level_list_catalog(self):
        self.assertEqual(cc.select_family(CATALOG["models"], "astra")[0], "gpt-6.2-astra")

    def test_models_command(self):
        rc, out = self.cli("models")
        self.assert_line(out, r"CODEX_MODELS=PASS sol=gpt-6\.2-sol astra=gpt-6\.2-astra luna=gpt-6-luna cli=9\.9\.9-fake",
                         rc, 0)

    def test_models_catalog_unreadable(self):
        (self.tmp / "catalog.json").write_text("not json")
        rc, out = self.cli("models")
        self.assert_line(out, r"CODEX_MODELS=FAIL reason=catalog detail=\S+", rc, 1)

    def test_models_refused_on_aws(self):
        os.environ["AGENTMETARULES_MACHINE"] = "ip-10-242-11-177"
        rc, out = self.cli("models")
        self.assert_line(out, r"CODEX_CALL=REFUSED reason=aws_host detail=ip-10-242-11-177", rc, 2)
        self.assertEqual(self.codex_calls(), [])


class TestRefused(Base):
    def refused(self, line, *argv):
        rc, out = self.cli(*argv)
        self.assert_line(out, line, rc, 2)
        self.assertEqual(self.codex_calls(), [], "拒绝时不得起任何 codex 进程")
        self.assertFalse(self.tmux_log.exists(), "拒绝时不得起 tmux")
        self.assertFalse(self.out.exists())

    def base(self, sub="run", role="review"):
        return [sub, "--as", POLICY_ROLE.get(role, role), "--prompt", str(self.prompt), "--cwd", str(self.work), "--out", str(self.out)]

    def test_effort_below_medium(self):
        self.refused(r"CODEX_CALL=REFUSED reason=effort_policy", *self.base(), "--effort", "low")

    def test_luna_effort(self):
        self.refused(r"CODEX_CALL=REFUSED reason=effort_policy", *self.base(role="explore"), "--effort", "medium")

    def test_policy_role_required(self):
        for sub in ("run", "tui"):
            self.refused(r"CODEX_CALL=REFUSED reason=policy_role_required", sub, "--role", "review",
                         *self.base()[3:])

    def test_mismatched_mechanism_role(self):
        self.refused(r"CODEX_CALL=REFUSED reason=bad_args detail=role_policy_mismatch",
                     *self.base(), "--role", "think")

    def test_host_mismatch(self):
        for sub in ("run", "tui"):
            self.refused(r"CODEX_CALL=REFUSED reason=host_mismatch", sub, "--as", "explore", *self.base()[3:])

    def test_policy_errors(self):
        for reason in ("policy_missing", "policy_corrupt", "policy_invalid:effort"):
            self.policy.resolve.side_effect = StubPolicyError(reason)
            self.refused(f"CODEX_CALL=REFUSED reason=policy detail={reason}", *self.base())
        with mock.patch.dict(sys.modules, {"policy_sync": None}):
            self.refused(r"CODEX_CALL=REFUSED reason=policy detail=policy_missing", *self.base())

    def test_unknown_policy_role(self):
        self.refused(r"CODEX_CALL=REFUSED reason=unknown_role", *self.base(role="nosuch"))

    def test_unregistered_hostname(self):
        with mock.patch.object(cc.socket, "gethostname", return_value="unregistered.local"):
            self.refused(r"CODEX_CALL=REFUSED reason=machine_unknown detail=unregistered\.local", *self.base())

    def test_caller_not_main(self):
        for parent in ("codex:outer", "claude:outer"):
            with mock.patch.dict(os.environ, {"AGENT_CALL_PARENT": parent}):
                for sub, role in (("tui", "review"), ("run", "think")):
                    self.refused(r"CODEX_CALL=REFUSED reason=caller_not_main", *self.base(sub, role))

    def test_model_not_in_family(self):
        self.refused(r"CODEX_CALL=REFUSED reason=model_not_in_family", *self.base(), "--model", "gpt-6.2-astra")
        self.refused(r"CODEX_CALL=REFUSED reason=model_not_in_family", *self.base(), "--model", "gpt-5.6-sol")

    def test_role_mode(self):
        self.refused(r"CODEX_CALL=REFUSED reason=role_mode", *self.base(role="chat"))
        self.refused(r"CODEX_CALL=REFUSED reason=role_mode detail=send_task_only_operate",
                     *self.base(sub="tui", role="chat"), "--send-task")

    def test_interactive_only_by_default(self):
        """一律交互（2026-12-17）：没设放行变量时 run／resume 一律拒绝，tui 不受影响。"""
        del os.environ["CODEX_CALL_ALLOW_NONINTERACTIVE"]
        for role in ("review", "explore", "build"):
            self.refused(r"CODEX_CALL=REFUSED reason=role_mode detail=interactive_only", *self.base(role=role))
        rc, out = self.cli("resume", "--call", str(self.tmp / "nosuch.json"), "--prompt", str(self.prompt))
        self.assert_line(out, r"CODEX_CALL=REFUSED reason=role_mode detail=interactive_only", rc)
        self.assertEqual(self.exec_calls(), [])

    def test_aws_host(self):
        os.environ["AGENTMETARULES_MACHINE"] = "ip-10-242-11-177"
        self.refused(r"CODEX_CALL=REFUSED reason=aws_host detail=ip-10-242-11-177", *self.base(), "--effort", "low")

    def test_aws_by_hostname_prefix(self):
        with mock.patch.object(cc.socket, "gethostname", return_value="ip-10-242-11-177.ec2.internal"):
            self.refused(r"CODEX_CALL=REFUSED reason=aws_host detail=ip-10-242-11-177", *self.base())
        with mock.patch.object(cc.socket, "gethostname", return_value="Some-Other-Host.local"):
            self.refused(r"CODEX_CALL=REFUSED reason=effort_policy", *self.base(), "--effort", "low")

    def test_machine_unknown(self):
        os.environ["AGENTMETARULES_MACHINE"] = "ip-10-242-11-17"  # 拼错
        self.refused(r"CODEX_CALL=REFUSED reason=machine_unknown detail=ip-10-242-11-17", *self.base())

    def test_machine_config_missing_and_invalid(self):
        os.environ["CODEX_CALL_SYNC_TARGETS"] = str(self.tmp / "nope.json")
        self.refused(r"CODEX_CALL=REFUSED reason=machine_config detail=\S+", *self.base())
        self.targets.write_text("{bad")
        os.environ["CODEX_CALL_SYNC_TARGETS"] = str(self.targets)
        self.refused(r"CODEX_CALL=REFUSED reason=machine_config detail=\S+", *self.base())
        rc, out = self.cli("models")
        self.assert_line(out, r"CODEX_CALL=REFUSED reason=machine_config detail=\S+", rc, 2)

    def test_check_order(self):
        # 主机 → 角色模式 → 策略强度 → 模型族 → 输入路径
        os.environ["AGENTMETARULES_MACHINE"] = "ip-10-242-11-177"
        self.refused(r"CODEX_CALL=REFUSED reason=aws_host detail=\S+", *self.base(role="chat"), "--effort", "zzz")
        del os.environ["AGENTMETARULES_MACHINE"]
        self.refused(r"CODEX_CALL=REFUSED reason=role_mode", *self.base(role="chat"), "--effort", "zzz")
        self.refused(r"CODEX_CALL=REFUSED reason=effort_policy", *self.base(), "--effort", "zzz",
                     "--model", "x")
        self.refused(r"CODEX_CALL=REFUSED reason=effort_policy", *self.base(role="explore"), "--effort", "low",
                     "--model", "gpt-6.2-sol")
        self.refused(r"CODEX_CALL=REFUSED reason=effort_policy", *self.base(role="explore"), "--effort", "xhigh",
                     "--model", "gpt-6.2-sol")
        rc, out = self.cli("run", "--as", "review_plan_cx", "--prompt", str(self.tmp / "missing.md"), "--cwd", str(self.work),
                           "--out", str(self.out), "--model", "gpt-6-luna")
        self.assert_line(out, r"CODEX_CALL=REFUSED reason=model_not_in_family", rc, 2)

    def test_bad_args(self):
        self.refused(r"CODEX_CALL=REFUSED reason=bad_args detail=\S+", "bogus")
        self.refused(r"CODEX_CALL=REFUSED reason=bad_args detail=\S+", "run", "--as", "review_plan_cx")
        self.refused(r"CODEX_CALL=REFUSED reason=bad_args detail=\S+", "collect", "--call", "x", "--timeout", "abc")
        self.refused(r"CODEX_CALL=REFUSED reason=bad_args detail=\S+", "collect", "--call", "x", "--timeout", "-1")
        self.refused(r"CODEX_CALL=REFUSED reason=bad_args detail=expect_effort=hgih", "verify", "--rollout-dir",
                     str(self.root), "--thread", "t", "--turn", "u", "--expect-model", "m", "--expect-effort", "hgih")
        self.refused(r"CODEX_CALL=REFUSED reason=bad_args detail=\S+", "verify", "--rollout-dir", str(self.root))

    def test_verify_negative_turn(self):
        d = self.tmp / "c"
        d.mkdir()
        cc.write_json(d / "call.json", {"call_id": "review-1-aaaa", "role": "review", "mode": "run",
                                        "sessions_root": str(self.root), "turns": [{}]})
        self.refused(r"CODEX_CALL=REFUSED reason=bad_args detail=turn=-1", "verify", "--call", str(d / "call.json"),
                     "--turn", "-1")

    def test_input_missing(self):
        rc, out = self.cli("run", "--as", "review_plan_cx", "--prompt", str(self.tmp / "missing.md"), "--cwd", str(self.work),
                           "--out", str(self.out))
        self.assert_line(out, r"CODEX_CALL=FAIL reason=input_missing detail=prompt=\S+", rc, 1)
        rc, out = self.cli("run", "--as", "review_plan_cx", "--prompt", str(self.prompt), "--cwd", str(self.tmp / "nodir"),
                           "--out", str(self.out))
        self.assert_line(out, r"CODEX_CALL=FAIL reason=input_missing detail=cwd=\S+", rc, 1)
        rc, out = self.cli(*self.base(), "--schema", str(self.tmp / "no.json"))
        self.assert_line(out, r"CODEX_CALL=FAIL reason=input_missing detail=schema=\S+", rc, 1)
        rc, out = self.cli("collect", "--call", str(self.tmp / "no" / "call.json"))
        self.assert_line(out, r"CODEX_CALL=FAIL reason=input_missing detail=call_json=\S+", rc, 1)
        bad = self.tmp / "bad.json"
        bad.write_text("{oops")
        rc, out = self.cli("verify", "--call", str(bad))
        self.assert_line(out, r"CODEX_CALL=FAIL reason=input_missing detail=call_json_invalid=\S+", rc, 1)
        self.assertEqual(self.codex_calls(), [])

    def test_prompt_too_large(self):
        self.prompt.write_text("长" * 40000, encoding="utf-8")  # 约 120 KB
        self.refused(r"CODEX_CALL=REFUSED reason=prompt_too_large detail=bytes=\d+", *self.base(sub="tui"))


class TestBinding(Base):
    def test_bind_thread_and_turn_from_sample(self):
        p = self.stage("tui_nonce_review.jsonl", TUI_THREAD)
        self.assertEqual(cc.find_rollout(self.root, TUI_THREAD), p)
        self.assertEqual(cc.find_by_call_id(self.root, TUI_CALL_ID, None), [(p, TUI_TURN)])
        self.assertEqual(cc.find_by_call_id(self.root, TUI_CALL_ID[:-1], None), [])

    def test_only_first_line_of_first_real_message(self):
        cid = "review-1205180000-abcd"
        t1, t2, t3 = tid(), tid(), tid()
        make_rollout(self.day, tid(), [
            (t1, "gpt-6.2-sol", "high", "read-only", f"请对比下面这个调用：\nCODEX_CALL_ID={cid}\n", [], "a")])
        make_rollout(self.day, tid(), [
            (t2, "gpt-6.2-sol", "high", "read-only", f"CODEX_CALL_ID={cid}.r1\n正文", [], "b")])
        p3 = make_rollout(self.day, tid(), [(t3, "gpt-6.2-sol", "high", "read-only", f"CODEX_CALL_ID={cid}\n正文", [], "c")])
        self.assertEqual(cc.find_by_call_id(self.root, cid, None), [(p3, t3)])

    def test_call_id_in_second_user_message_not_bound(self):
        cid = "review-1205180000-1234"
        t = tid()
        p = make_rollout(self.day, tid(), [(t, "gpt-6.2-sol", "high", "read-only", "真实请求", [], "a")])
        with open(p, "a") as f:
            f.write(json.dumps(ev("response_item", {"type": "message", "role": "user",
                                                    "content": [{"type": "input_text", "text": f"CODEX_CALL_ID={cid}"}],
                                                    "internal_chat_message_metadata_passthrough": {"turn_id": t}})) + "\n")
        self.assertEqual(cc.find_by_call_id(self.root, cid, None), [])

    def test_duplicate_thread_records(self):
        th, t = tid(), tid()
        make_rollout(self.day, th, [(t, "gpt-6-luna", "high", "read-only", "x", [], "ok")])
        make_rollout(self.root / "2026" / "12" / "06", th, [(t, "gpt-6-luna", "high", "read-only", "x", [], "ok")],
                     name_ts="2026-12-06T00-00-00")
        r = cc.verify_turn(self.root, th, t, "gpt-6-luna", "high")
        self.assertEqual((r["verdict"], r["reason"]), ("UNVERIFIED", "duplicate_rollout"))

    def test_same_dir_same_second_unique_binding(self):
        ids = ["explore-1205180000-0001", "explore-1205180000-0002", "explore-1205180000-0003"]
        turns = {}
        for i in ids:
            t = tid()
            turns[i] = t
            make_rollout(self.day, tid(), [(t, "gpt-6-luna", "high", "read-only", f"CODEX_CALL_ID={i}\nx", [], "ok")],
                         cwd="/same")
        for i in ids:
            hits = cc.find_by_call_id(self.root, i, None)
            self.assertEqual([h[1] for h in hits], [turns[i]])

    def _fake_tui_call(self, cid):
        d = self.out / cid
        d.mkdir(parents=True)
        call = {"call_id": cid, "role": "review", "mode": "tui", "model": "gpt-6.2-sol", "effort": "high",
                "sandbox": "read-only", "approval": "never", "sessions_root": str(self.root), "exit_code": None,
                "started_at": 0, "tmux_session": f"cc-codex-{cid}", "schema": None,
                "turns": [{"call_id": cid, "model": "gpt-6.2-sol", "effort": "high", "sandbox": "read-only",
                           "approval": "never", "report": "report.md", "cwd": "/w", "exit_code": None}]}
        cc.write_json(d / "call.json", call)
        return d / "call.json"

    def test_collect_missing_and_ambiguous(self):
        cid = "review-1205180000-beef"
        cpath = self._fake_tui_call(cid)
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assert_line(out, rf"CODEX_COLLECT=UNVERIFIED reason=no_match call={cid}", rc, 1)
        for _ in range(2):
            make_rollout(self.day, tid(), [(tid(), "gpt-6.2-sol", "high", "read-only", f"CODEX_CALL_ID={cid}\nx", [], "r")])
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assert_line(out, rf"CODEX_COLLECT=UNVERIFIED reason=ambiguous call={cid} matches=2", rc, 1)

    def test_collect_ignores_subagent_records(self):
        cid = "review-1205180000-cafe"
        cpath = self._fake_tui_call(cid)
        parent, t = tid(), tid()
        make_rollout(self.day, parent, [(t, "gpt-6.2-sol", "high", "read-only", f"CODEX_CALL_ID={cid}\nx", [], "r")])
        make_rollout(self.day, tid(), [(tid(), "gpt-6-luna", "high", "read-only", f"CODEX_CALL_ID={cid}\n转述", [], "s")],
                     parent=parent, agent="a", parent_turn=tid())
        self.alive.write_text("")  # 会话仍在、退出码未写回：可以 PASS
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0", "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_COLLECT=PASS call={cid} thread={parent} turn={t} extra_turns=0", rc, None)


class TestVerify(Base):
    def test_per_turn_effort(self):
        self.stage("two_turn_sol.jsonl", SOL2_THREAD)
        r1 = cc.verify_turn(self.root, SOL2_THREAD, SOL2_TURN1, "gpt-6.2-sol", "medium", "read-only")
        self.assertEqual((r1["verdict"], r1["fields"]["effort"]), ("PASS", "medium"), r1)
        r2 = cc.verify_turn(self.root, SOL2_THREAD, SOL2_TURN2, "gpt-6.2-sol", "high", "read-only")
        self.assertEqual((r2["verdict"], r2["fields"]["effort"]), ("PASS", "high"), r2)
        r3 = cc.verify_turn(self.root, SOL2_THREAD, SOL2_TURN1, "gpt-6.2-sol", "high")
        self.assertEqual((r3["verdict"], r3["reason"]), ("FAIL", "effort"))
        r4 = cc.verify_turn(self.root, SOL2_THREAD, SOL2_TURN1, "gpt-6.2-sol", "medium", "read-only", "never")
        self.assertEqual((r4["verdict"], r4["reason"]), ("FAIL", "approval"))
        r5 = cc.verify_turn(self.root, SOL2_THREAD, SOL2_TURN1, "gpt-6.2-sol", "medium", expect_cwd="/elsewhere")
        self.assertEqual((r5["verdict"], r5["reason"]), ("FAIL", "cwd"))
        r6 = cc.verify_turn(self.root, SOL2_THREAD, SOL2_TURN1, "gpt-6.2-sol", "medium", expect_cwd="/tmp/sample/codexverify/work")
        self.assertEqual(r6["verdict"], "PASS")

    def test_verify_cli_second_form(self):
        self.stage("two_turn_sol.jsonl", SOL2_THREAD)
        rc, out = self.cli("verify", "--rollout-dir", str(self.root), "--thread", SOL2_THREAD, "--turn", SOL2_TURN2,
                           "--expect-model", "gpt-6.2-sol", "--expect-effort", "high", "--expect-sandbox", "read-only")
        self.assert_line(out, rf"CODEX_CALL=PASS call=- role=- model=gpt-6\.2-sol effort=high sandbox=read-only "
                              rf"thread={SOL2_THREAD} turn={SOL2_TURN2} subagents=0 depth=0 sub_bad=0 sub_review=none "
                              rf"external_tools=none sub_external_tools=none", rc, 0)
        rc, out = self.cli("verify", "--rollout-dir", str(self.root), "--thread", SOL2_THREAD, "--turn", SOL2_TURN1,
                           "--expect-model", "gpt-6.2-sol", "--expect-effort", "high")
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=effort call=- role=- model=gpt-6\.2-sol effort=medium "
                              rf"sandbox=read-only thread={SOL2_THREAD} turn={SOL2_TURN1} subagents=0 depth=0 sub_bad=0 "
                              rf"sub_review=none external_tools=none sub_external_tools=none", rc, 1)

    def test_model_mismatch(self):
        self.stage("luna_single.jsonl", LUNA_THREAD)
        r = cc.verify_turn(self.root, LUNA_THREAD, LUNA_TURN, "gpt-6.2-sol", "high")
        self.assertEqual((r["verdict"], r["reason"]), ("FAIL", "model"))
        r = cc.verify_turn(self.root, LUNA_THREAD, LUNA_TURN, "gpt-6-luna", "high", "read-only")
        self.assertEqual(r["verdict"], "PASS")

    def test_missing_rollout_or_turn(self):
        self.assertEqual(cc.verify_turn(self.root, tid(), tid(), "m", "high")["reason"], "no_rollout")
        self.stage("luna_single.jsonl", LUNA_THREAD)
        r = cc.verify_turn(self.root, LUNA_THREAD, tid(), "m", "high")
        self.assertEqual((r["verdict"], r["reason"]), ("UNVERIFIED", "no_turn_context"))

    def test_known_nonzero_exit_first(self):
        self.stage("luna_single.jsonl", LUNA_THREAD)
        r = cc.verify_turn(self.root, LUNA_THREAD, LUNA_TURN, "gpt-6.2-sol", "low", exit_code=2)
        self.assertEqual((r["verdict"], r["reason"], r["fields"]), ("FAIL", "exit", {}))

    def test_sample_two_luna_children(self):
        self.stage("parent_two_luna.jsonl", PARENT_THREAD)
        self.stage("parent_two_luna.child_a.jsonl", CHILD_A, "2026-12-05T21-59-25")
        self.stage("parent_two_luna.child_b.jsonl", CHILD_B, "2026-12-05T21-59-28")
        r = cc.verify_turn(self.root, PARENT_THREAD, PARENT_TURN, "gpt-6.2-sol", "medium", "read-only")
        self.assertEqual(r["verdict"], "PASS", r)
        self.assertEqual((r["fields"]["subagents"], r["fields"]["depth"], r["fields"]["sub_bad"]), (2, 1, 0))
        self.assertEqual(r["fields"]["sub_review"], "none")

    def test_sample_tui_with_children(self):
        self.stage("tui_nonce_review.jsonl", TUI_THREAD)
        self.stage("tui_nonce_review.child_a.jsonl", TUI_CHILD_A, "2026-12-05T22-31-34")
        self.stage("tui_nonce_review.child_b.jsonl", TUI_CHILD_B, "2026-12-05T22-31-42")
        r = cc.verify_turn(self.root, TUI_THREAD, TUI_TURN, "gpt-6.2-sol", "high", "read-only", "never")
        self.assertEqual(r["verdict"], "PASS", r)
        self.assertEqual((r["fields"]["subagents"], r["fields"]["depth"]), (2, 1))

    def test_sample_child_missing_is_unverified(self):
        self.stage("parent_two_luna.jsonl", PARENT_THREAD)
        r = cc.verify_turn(self.root, PARENT_THREAD, PARENT_TURN, "gpt-6.2-sol", "medium")
        self.assertEqual((r["verdict"], r["reason"]), ("UNVERIFIED", "subagent_missing"))

    def _tree(self, child_model="gpt-6-luna", child_effort="high", grand=True, child_tools=(), fork="none",
              parent_sandbox="read-only", child_final="c", spawn_raw=None, child_attr=True, grand_final="g"):
        p, pt, c, ct, g, gt = tid(), tid(), tid(), tid(), tid(), tid()
        make_rollout(self.day, p, [(pt, "gpt-6.2-sol", "high", parent_sandbox, "CODEX_CALL_ID=x\n任务",
                                    [spawn("lvl1", fork=fork, raw=spawn_raw)], "done")],
                     spawn_outputs=[("call_lvl1", json.dumps({"task_name": "/root/lvl1"}))])
        tools = list(child_tools) + ([spawn("lvl2")] if grand else [])
        make_rollout(self.day, c, [(ct, child_model, child_effort, parent_sandbox, "子任务", tools, child_final)],
                     parent=p, agent="lvl1", parent_turn=pt, attribution=child_attr)
        if grand:
            make_rollout(self.day, g, [(gt, "gpt-6-luna", "high", parent_sandbox, "孙任务",
                                        [{"type": "custom_tool_call", "name": "exec", "namespace": None,
                                          "input": "tools.exec_command({cmd:'ls'})"}], grand_final)],
                         parent=c, agent="lvl2", parent_turn=ct)
        self.tree = {"p": p, "pt": pt, "c": c, "ct": ct, "g": g, "gt": gt}
        return p, pt

    def test_two_level_luna_pass(self):
        p, pt = self._tree()
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high", "read-only", "never")
        self.assertEqual(r["verdict"], "PASS", r)
        self.assertEqual((r["fields"]["subagents"], r["fields"]["depth"], r["fields"]["sub_bad"]), (2, 2, 0))

    def test_non_luna_child_is_subagent_model(self):
        p, pt = self._tree(child_model="gpt-6.2-sol", grand=False)
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high")
        self.assertEqual((r["verdict"], r["reason"], r["fields"]["sub_bad"]), ("FAIL", "subagent_model", 1))

    def test_luna_medium_child_is_subagent_model(self):
        p, pt = self._tree(child_effort="medium", grand=False)
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high")
        self.assertEqual((r["verdict"], r["reason"]), ("FAIL", "subagent_model"))

    def test_fork_turns_not_none_is_subagent_model(self):
        p, pt = self._tree(fork="all", grand=False)
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high")
        self.assertEqual((r["verdict"], r["reason"]), ("FAIL", "subagent_model"))

    def test_spawn_args_unparseable(self):
        p, pt = self._tree(grand=False, spawn_raw='{"task_name":"lvl1","model":"gpt-6-luna","mess')
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high")
        self.assertEqual((r["verdict"], r["reason"]), ("UNVERIFIED", "subagent_unparsed"))

    def test_child_without_attribution(self):
        p, pt = self._tree(grand=False, child_attr=False)
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high")
        self.assertEqual((r["verdict"], r["reason"]), ("UNVERIFIED", "subagent_unparsed"))

    def test_js_spawn_without_structured_record(self):
        p, pt, c, ct = tid(), tid(), tid(), tid()
        make_rollout(self.day, p, [(pt, "gpt-6.2-sol", "high", "read-only", "x",
                                    [{"type": "custom_tool_call", "name": "exec", "namespace": None,
                                      "input": "await tools.spawn_agent({task_name:'j'})"}], "done")])
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high")
        self.assertEqual((r["verdict"], r["reason"]), ("UNVERIFIED", "subagent_unparsed"))
        make_rollout(self.day, c, [(ct, "gpt-6-luna", "high", "read-only", "y", [], "ok")], parent=p, agent="j",
                     parent_turn=pt)
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high")
        self.assertEqual((r["verdict"], r["reason"], r["fields"]["subagents"]), ("UNVERIFIED", "subagent_unparsed", 1))

    def test_child_of_later_turn_not_counted(self):
        # 首轮结束后紧接着第二轮派出的子代理，不算进首轮
        p, t1, t2, c, ct = tid(), tid(), tid(), tid(), tid()
        make_rollout(self.day, p, [(t1, "gpt-6.2-sol", "high", "read-only", "a", [], "r1"),
                                   (t2, "gpt-6.2-sol", "high", "read-only", "b", [spawn("late", model="gpt-6.2-sol")], "r2")])
        make_rollout(self.day, c, [(ct, "gpt-6.2-sol", "high", "read-only", "z", [], "ok")], parent=p, agent="late",
                     parent_turn=t2)
        r1 = cc.verify_turn(self.root, p, t1, "gpt-6.2-sol", "high")
        self.assertEqual((r1["verdict"], r1["fields"]["subagents"]), ("PASS", 0))
        r2 = cc.verify_turn(self.root, p, t2, "gpt-6.2-sol", "high")
        self.assertEqual((r2["verdict"], r2["reason"]), ("FAIL", "subagent_model"))

    def test_child_still_running(self):
        p, pt = self._tree(grand=False, child_final=None)
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high", subagent_wait=0)
        self.assertEqual((r["verdict"], r["reason"]), ("UNVERIFIED", "subagent_running"))

    def test_grandchild_running(self):
        p, pt = self._tree(grand_final=None)
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high", subagent_wait=0)
        self.assertEqual((r["verdict"], r["reason"]), ("UNVERIFIED", "subagent_running"))

    def test_child_completes_during_wait(self):
        p, pt = self._tree(grand=False, child_final=None)
        cpath = next(self.day.glob(f"*{self.tree['c']}.jsonl"))

        def finish():
            with open(cpath, "a") as f:
                f.write(json.dumps(ev("event_msg", {"type": "task_complete", "turn_id": self.tree["ct"],
                                                    "last_agent_message": "完成"})) + "\n")
        threading.Timer(0.2, finish).start()
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high", subagent_wait=5)
        self.assertEqual(r["verdict"], "PASS", r)

    def test_child_partial_last_line_is_running(self):
        p, pt = self._tree(grand=False)
        cpath = next(self.day.glob(f"*{self.tree['c']}.jsonl"))
        with open(cpath, "a") as f:
            f.write('{"timestamp": "x", "type": "event_msg", "payl')
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high", subagent_wait=0)
        self.assertEqual((r["verdict"], r["reason"]), ("UNVERIFIED", "subagent_running"))

    def test_corrupt_rollout(self):
        th, t = tid(), tid()
        path = make_rollout(self.day, th, [(t, "gpt-6-luna", "high", "read-only", "x", [], "ok")])
        lines = path.read_text().splitlines()
        lines.insert(2, "{broken")
        path.write_text("\n".join(lines) + "\n")
        r = cc.verify_turn(self.root, th, t, "gpt-6-luna", "high")
        self.assertEqual((r["verdict"], r["reason"]), ("UNVERIFIED", "corrupt_rollout"))

    def test_luna_apply_patch_is_subagent_write(self):
        p, pt = self._tree(grand=False, child_tools=[
            {"type": "custom_tool_call", "name": "apply_patch", "namespace": None, "input": "*** Begin Patch"}])
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high")
        self.assertEqual((r["verdict"], r["reason"]), ("FAIL", "subagent_write"))

    def test_luna_apply_patch_inside_exec_is_subagent_write(self):
        p, pt = self._tree(grand=False, child_tools=[
            {"type": "custom_tool_call", "name": "exec", "namespace": None, "input": "await tools.apply_patch({x:1})"}])
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high")
        self.assertEqual((r["verdict"], r["reason"]), ("FAIL", "subagent_write"))

    def test_external_tools_sub_review_and_full_args(self):
        long_input = "tools.exec_command({cmd:'" + "x" * 500 + " && rm -rf important'})"
        p, pt = self._tree(grand=False, parent_sandbox="workspace-write", child_tools=[
            {"type": "function_call", "name": "mcp__browser__screenshot", "namespace": None, "arguments": "{}"},
            {"type": "custom_tool_call", "name": "exec", "namespace": None, "input": long_input}])
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high", "workspace-write")
        self.assertEqual(r["verdict"], "PASS", r)
        self.assertEqual(r["fields"]["sub_external_tools"], "mcp__browser__screenshot")
        self.assertEqual(r["fields"]["sub_review"], "needed")
        self.assertEqual(r["fields"]["external_tools"], "none")
        cmds = r["details"]["subagent_commands"]
        self.assertIn(long_input, [c["input"] for c in cmds])  # 完整参数，不截断
        self.assertTrue(all(isinstance(c["line"], int) and c["rollout"] for c in cmds))

    def test_schema_validator(self):
        schema = json.loads((HERE.parent / "templates" / "codex_review_schema.json").read_text())
        ok = {"verdict": "FAIL", "findings": [{"file": "a", "anchor": "b", "quote": "c", "reason": "d",
                                              "severity": "major", "suggestion": "e"}]}
        self.assertEqual(cc.validate_schema(ok, schema), [])
        errs = cc.validate_schema({"verdict": "MAYBE", "findings": [{"file": "a"}], "extra": 1}, schema)
        self.assertTrue(any("extra" in e for e in errs))
        self.assertTrue(any("severity" in e for e in errs))
        self.assertTrue(any("取值" in e for e in errs))


class TestSamples(unittest.TestCase):
    def test_samples_sanitized_and_parseable(self):
        for p in SAMPLES.glob("*.jsonl"):
            text = p.read_text(encoding="utf-8")
            for bad in ("gAAAA", "/Users/hong", "232273547413", "claude-501"):
                self.assertNotIn(bad, text, p.name)
            for line in text.splitlines():
                r = json.loads(line)
                pl = r["payload"]
                if pl.get("type") == "function_call":
                    self.assertIsInstance(json.loads(pl["arguments"]), dict)


class TestRunEndToEnd(Base):
    def run_args(self, role="review", *extra):
        return ["run", "--as", POLICY_ROLE.get(role, role), "--prompt", str(self.prompt), "--cwd", str(self.work), "--out", str(self.out),
                "--subagent-wait", "0", *extra]

    def test_policy_low_effort_allowed(self):
        self.policy_rows["think"] = ("codex", "astra", "low")
        rc, out = self.cli(*self.run_args("think", "--effort", "low"))
        self.assert_line(out, rf"CODEX_CALL=PASS call={ID} role=think .* effort=low .*", rc, 0)

    def test_run_policy_uses_config(self):
        rc, out = self.cli(*self.run_args("run"))
        self.assert_line(out, rf"CODEX_CALL=PASS call={ID} role=operate model=gpt-6\.2-sol effort=medium .*", rc, 0)
        argv = self.exec_calls()[0]
        self.assertNotIn("-s", argv)
        self.assertFalse(any("approval_policy" in arg for arg in argv))

    def test_run_review_pass_full_argv(self):
        self.policy_rows["review_plan_cx"] = ("codex", "sol", "medium")
        rc, out = self.cli(*self.run_args("review", "--effort", "medium"))
        self.assert_line(out, rf"CODEX_CALL=PASS call=review-\d{{10}}-[0-9a-f]{{4}} role=review model=gpt-6\.2-sol "
                              rf"effort=medium sandbox=read-only thread={UUIDR} turn={UUIDR} subagents=0 depth=0 sub_bad=0 "
                              rf"sub_review=none external_tools=none sub_external_tools=none", rc, 0)
        cpath = self.only_call_json()
        d = cpath.parent
        self.assertEqual(self.exec_calls()[0], [
            "exec", "-m", "gpt-6.2-sol", "-c", 'model_reasoning_effort="medium"', "-c", 'approval_policy="never"',
            "-s", "read-only", "-C", str(self.work), "--skip-git-repo-check", "--json",
            "--output-schema", str(HERE.parent / "templates" / "codex_review_schema.json"),
            "-o", str(d / "report.unverified.md"), "-"])
        self.assertTrue((d / "report.md").exists())
        self.assertFalse((d / "report.unverified.md").exists())
        call = cc.read_json(cpath)
        self.assertEqual(call["turns"][0]["verdict"], "PASS")
        self.assertEqual(call["exit_code"], 0)
        prompt = (d / "prompt.full.md").read_text()
        self.assertTrue(prompt.startswith(f"CODEX_CALL_ID={call['call_id']}\n"))
        self.assertIn('model="gpt-6-luna"', prompt)
        self.assertNotIn("{SUBAGENT_LINE}", prompt)

    def test_run_schema_fail(self):
        os.environ["FAKE_CODEX_REPORT"] = json.dumps({"verdict": "PASS"})
        rc, out = self.cli(*self.run_args("review"))
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=schema call={ID} role=review model=gpt-6\.2-sol effort=high "
                              rf"sandbox=read-only thread={UUIDR} turn={UUIDR} subagents=0 depth=0 sub_bad=0 "
                              rf"sub_review=none external_tools=none sub_external_tools=none", rc, 1)

    def test_run_relative_schema_absolutized(self):
        schema = self.tmp / "我的 schema.json"
        shutil.copy(HERE.parent / "templates" / "codex_review_schema.json", schema)
        os.chdir(self.tmp)
        rc, out = self.cli("run", "--as", "review_plan_cx", "--prompt", "prompt.md", "--cwd", "work", "--out", "out",
                           "--schema", "我的 schema.json", "--subagent-wait", "0")
        self.assertEqual(rc, 0, out)
        call = cc.read_json(self.only_call_json())
        self.assertEqual(call["schema"], str(schema))
        self.assertEqual(call["caller_dir"], str(self.work))
        self.assertTrue(Path(call["sessions_root"]).is_absolute())

    def test_run_exit_nonzero(self):
        os.environ["FAKE_CODEX_EXIT"] = "3"
        rc, out = self.cli(*self.run_args("think"))
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=exit call={ID} role=think exit_code=3", rc, 1)

    def test_run_actual_effort_lower(self):
        os.environ["FAKE_CODEX_ACTUAL_EFFORT"] = "medium"
        rc, out = self.cli(*self.run_args("think"))
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=effort call={ID} role=think model=gpt-6\.2-astra effort=medium "
                              rf"sandbox=read-only thread=\S+ turn=\S+ subagents=0 depth=0 sub_bad=0 sub_review=none "
                              rf"external_tools=none sub_external_tools=none", rc, 1)

    def test_run_cwd_mismatch(self):
        os.environ["FAKE_CODEX_CWD"] = str(self.tmp)
        rc, out = self.cli(*self.run_args("draw"))
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=cwd call={ID} role=draw model=gpt-6\.2-astra effort=high "
                              rf"sandbox=workspace-write thread=\S+ turn=\S+ subagents=0 depth=0 sub_bad=0 sub_review=none "
                              rf"external_tools=none sub_external_tools=none", rc, 1)

    def test_run_empty_report(self):
        os.environ["FAKE_CODEX_REPORT_NULL"] = "1"
        rc, out = self.cli(*self.run_args("think"))
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=empty_report call={ID} role=think thread=\S+ turn=\S+", rc, 1)
        self.assertFalse((self.only_call_json().parent / "report.md").exists())

    def test_explicit_model_no_fallback(self):
        os.environ["FAKE_CODEX_UNAVAILABLE"] = "gpt-6.1-sol"
        rc, out = self.cli(*self.run_args("review", "--model", "gpt-6.1-sol"))
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=exit call={ID} role=review exit_code=1 detail=model_unavailable "
                              rf"next_model=gpt-6-sol", rc, 1)
        self.assertEqual(len(self.exec_calls()), 1)
        self.assertFalse((self.only_call_json().parent / "report.md").exists())

    def test_draw_workdir_is_out_dir(self):
        rc, out = self.cli(*self.run_args("draw"))
        self.assertEqual(rc, 0, out)
        cpath = self.only_call_json()
        argv = self.exec_calls()[0]
        self.assertEqual(argv[argv.index("-C") + 1], str(cpath.parent))
        self.assertEqual(argv[argv.index("-s") + 1], "workspace-write")
        self.assertIn(f"调用方目录（只读上下文）：{self.work}", (cpath.parent / "prompt.full.md").read_text())

    def test_paths_with_space_and_chinese(self):
        work = self.tmp / "工作 目录"
        work.mkdir()
        out = self.tmp / "输出 根"
        prompt = self.tmp / "任务 正文.md"
        prompt.write_text("看看\n", encoding="utf-8")
        rc, o = self.cli("run", "--as", "cx_explore", "--prompt", str(prompt), "--cwd", str(work), "--out", str(out),
                         "--subagent-wait", "0")
        self.assert_line(o, rf"CODEX_CALL=PASS call={ID} role=explore model=gpt-6-luna effort=high sandbox=read-only .*",
                         rc, 0)
        self.assertEqual(self.exec_calls()[0][self.exec_calls()[0].index("-C") + 1], str(work))

    def test_resume_per_turn(self):
        self.policy_rows["review_plan_cx"] = ("codex", "sol", "medium")
        rc, out = self.cli(*self.run_args("review", "--effort", "medium"))
        self.assertEqual(rc, 0, out)
        cpath = self.only_call_json()
        self.assertEqual(self.codex_calls()[-1]["parent"], f"codex:{cc.read_json(cpath)['call_id']}")
        p2 = self.tmp / "p2.md"
        p2.write_text("旧 sha 1111111 新 sha 2222222\n")
        with mock.patch.dict(os.environ, {"AGENT_CALL_PARENT": "claude:outer"}):
            rc, out = self.cli("resume", "--call", str(cpath), "--prompt", str(p2))
        self.assert_line(out, r"CODEX_CALL=REFUSED reason=caller_not_main", rc, 2)
        self.assertEqual(len(self.exec_calls()), 1)
        rc, out = self.cli("resume", "--call", str(cpath), "--prompt", str(p2), "--effort", "high")
        self.assert_line(out, r"CODEX_CALL=REFUSED reason=effort_policy", rc, 2)
        rc, out = self.cli("resume", "--call", str(cpath), "--prompt", str(p2), "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=PASS call={ID}\.r1 role=review model=gpt-6\.2-sol effort=medium "
                              rf"sandbox=read-only .*", rc, 0)
        argv = self.exec_calls()[-1]
        call = cc.read_json(cpath)
        self.assertEqual(self.codex_calls()[-1]["parent"], f"codex:{call['call_id']}.r1")
        self.assertEqual(argv[:3], ["exec", "resume", call["turns"][0]["thread_id"]])
        self.assertIn('sandbox_mode="read-only"', argv)
        self.assertEqual([t["effort"] for t in call["turns"]], ["medium", "medium"])
        rc, out = self.cli("verify", "--call", str(cpath), "--turn", "0", "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=PASS call={ID} role=review model=gpt-6\.2-sol effort=medium .*", rc, 0)

    def test_resume_sandbox_unsupported(self):
        self.cli(*self.run_args("review"))
        cpath = self.only_call_json()
        os.environ["FAKE_CODEX_RESUME_SANDBOX"] = "workspace-write"
        rc, out = self.cli("resume", "--call", str(cpath), "--prompt", str(self.prompt))
        self.assert_line(out, rf"RESUME=UNSUPPORTED reason=sandbox call={ID}\.r1 sandbox=workspace-write", rc, 1)

    def test_resume_cwd_unsupported(self):
        self.cli(*self.run_args("review"))
        cpath = self.only_call_json()
        os.environ["FAKE_CODEX_RESUME_CWD"] = str(self.tmp)
        rc, out = self.cli("resume", "--call", str(cpath), "--prompt", str(self.prompt))
        self.assert_line(out, rf"RESUME=UNSUPPORTED reason=cwd call={ID}\.r1", rc, 1)

    def test_resume_refuses_non_review_and_aws_first(self):
        self.cli(*self.run_args("think"))
        cpath = self.only_call_json()
        n = len(self.exec_calls())
        rc, out = self.cli("resume", "--call", str(cpath), "--prompt", str(self.prompt))
        self.assert_line(out, r"CODEX_CALL=REFUSED reason=role_mode", rc, 2)
        os.environ["AGENTMETARULES_MACHINE"] = "ip-10-242-11-177"
        rc, out = self.cli("resume", "--call", str(self.tmp / "absent.json"), "--prompt", str(self.prompt))
        self.assert_line(out, r"CODEX_CALL=REFUSED reason=aws_host detail=\S+", rc, 2)
        self.assertEqual(len(self.exec_calls()), n)

    def test_concurrent_resume_gets_distinct_rounds(self):
        self.cli(*self.run_args("review"))
        cpath = self.only_call_json()
        env = dict(os.environ, AGENTMETARULES_MACHINE="Some-Other-Host")
        procs = [subprocess.Popen([sys.executable, str(SCRIPT), "resume", "--call", str(cpath), "--prompt",
                                   str(self.prompt), "--subagent-wait", "0"], stdout=subprocess.PIPE, text=True, env=env)
                 for _ in range(2)]
        outs = [p.communicate()[0] for p in procs]
        call = cc.read_json(cpath)
        self.assertEqual(sorted(t["call_id"].rsplit(".", 1)[-1] for t in call["turns"][1:]), ["r1", "r2"], outs)
        for o in outs:
            self.assertRegex(o, rf"CODEX_CALL=PASS call={ID}\.r[12] role=review")


class TestDetach(Base):
    def start(self, role="explore", *extra):
        rc, out = self.cli("run", "--as", POLICY_ROLE.get(role, role), "--prompt", str(self.prompt), "--cwd", str(self.work),
                           "--out", str(self.out), "--detach", *extra)
        self.assert_line(out, rf"CODEX_CALL=STARTED call={ID} role={role} mode=detach session=cc-codex-{ID} "
                              rf"log=\S+ call_json=\S+", rc, 0)
        self.assertEqual(self.exec_calls(), [], "假 tmux 不执行命令：启动立即返回")
        return self.only_call_json()

    def test_detach_full_sequence(self):
        cpath = self.start()
        self.alive.write_text("")
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assert_line(out, rf"CODEX_COLLECT=FAIL reason=timeout call={ID}", rc, 1)
        self.assertEqual(self.run_script(cpath.parent / "run.sh"), 0)
        log = (cpath.parent / "run.log").read_text()
        self.assertTrue(log.rstrip().endswith("EXIT_CODE=0"), log)
        self.assertEqual(cc.read_json(cpath)["exit_code"], 0)
        self.alive.unlink()
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "5", "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_COLLECT=PASS call={ID} thread={UUIDR} turn={UUIDR} extra_turns=0", rc, 0)
        self.assert_line(out, rf"CODEX_CALL=PASS call={ID} role=explore model=gpt-6-luna effort=high sandbox=read-only .*")

    def test_completed_but_exit_not_persisted_alive(self):
        cpath = self.start()
        self.assertEqual(self.run_script(cpath.parent / "run.sh"), 0)
        cc.update_call(cpath, lambda c: c.update(exit_code=None))  # 模拟退出码尚未写回
        self.alive.write_text("")
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assert_line(out, rf"CODEX_COLLECT=FAIL reason=timeout call={ID}( turn=\S+)?", rc, 1)

    def test_session_gone_without_exit_code(self):
        cpath = self.start()
        self.assertEqual(self.run_script(cpath.parent / "run.sh"), 0)
        cc.update_call(cpath, lambda c: c.update(exit_code=None))
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assert_line(out, rf"CODEX_COLLECT=FAIL reason=exited call={ID}", rc, 1)

    def test_detach_bad_model(self):
        os.environ["FAKE_CODEX_UNAVAILABLE"] = "gpt-6.1-sol"
        cpath = self.start("review", "--model", "gpt-6.1-sol")
        self.run_script(cpath.parent / "run.sh")
        log = (cpath.parent / "run.log").read_text()
        self.assertTrue(log.rstrip().endswith("EXIT_CODE=1"), log)
        self.assertEqual(cc.read_json(cpath)["exit_code"], 1)
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assert_line(out, rf"CODEX_COLLECT=FAIL reason=exit call={ID} exit_code=1 detail=model_unavailable "
                              rf"next_model=gpt-6-sol", rc, 1)
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=exit call={ID} role=review exit_code=1 detail=model_unavailable "
                              rf"next_model=gpt-6-sol")

    def test_detach_nonzero_exit(self):
        os.environ["FAKE_CODEX_EXIT"] = "4"
        cpath = self.start()
        self.run_script(cpath.parent / "run.sh")
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=exit call={ID} role=explore exit_code=4", rc, 1)

    def test_record_exit_failure_no_exit_code_line(self):
        cpath = self.start()
        sh = cpath.parent / "run.sh"
        sh.write_text(sh.read_text().replace(str(cpath), str(cpath.parent / "gone.json")))
        self.run_script(sh)
        log = (cpath.parent / "run.log").read_text()
        self.assertNotIn("EXIT_CODE=", log)
        self.assertIn("CODEX_CALL=FAIL reason=exit detail=record_exit_failed rc=0", log)


class TestTui(Base):
    def test_collect_uses_pinned_policy_and_publishes_after_pass(self):
        self.policy_rows["review_plan_cx"] = ("codex", "sol", "medium")
        self.policy.project_for = mock.Mock(return_value="example")
        cpath = self.start("review")
        call = cc.read_json(cpath)
        self.policy.project_for.assert_called_once_with(str(self.work))
        self.policy.resolve.assert_called_once_with("review_plan_cx", machine_key="Some-Other-Host", project="example")
        self.assertEqual(call["policy"], {
            "role": "review_plan_cx", "version": 7, "digest": "sha256:" + "a" * 64,
            "resolved": {"host": "codex", "family": "sol", "effort": "medium"},
            "project": "example", "machine": "Some-Other-Host",
        })
        self.assertIn(f"AGENT_CALL_PARENT=codex:{call['call_id']}", json.loads(self.tmux_log.read_text().splitlines()[0]))
        self.policy.resolve.side_effect = AssertionError("核验时不能重新读策略")
        self.assertEqual(self.run_script(cpath.parent / "tui.sh"), 0)
        report = cpath.parent / "report.md"
        self.assertFalse(report.exists())
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0", "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=PASS call={ID} role=review .* effort=medium .*", rc, 0)
        self.assertTrue(report.is_file())
        rc, out = self.cli("verify", "--call", str(cpath), "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=PASS call={ID} role=review .* effort=medium .*", rc, 0)

    def test_collect_and_verify_reject_higher_effort(self):
        self.policy_rows["review_plan_cx"] = ("codex", "sol", "medium")
        os.environ["FAKE_CODEX_ACTUAL_EFFORT"] = "high"
        os.environ["FAKE_CODEX_REPORT"] = "待核验报告"
        cpath = self.start("review")
        self.assertEqual(self.run_script(cpath.parent / "tui.sh"), 0)
        report = cpath.parent / "report.md"
        raw = cc.unverified_report(report)
        for command in (("collect", "--timeout", "0"), ("verify",)):
            rc, out = self.cli(*command, "--call", str(cpath), "--subagent-wait", "0")
            self.assert_line(out, rf"CODEX_CALL=FAIL reason=effort call={ID} role=review .* effort=high .*", rc, 1)
            self.assertFalse(report.exists())
            self.assertEqual(raw.read_text(), "待核验报告")

    def test_research_overrides_pass_through(self):
        cpath = self.start("research")
        script = (cpath.parent / "tui.sh").read_text()
        argv = shlex.split(script.splitlines()[2])
        for field in ("gpt-6.2-sol", 'approval_policy="never"', *cc.RESEARCH_EXTRA_CONFIG):
            self.assertIn(field, argv)
        self.assertNotIn("-s", argv)
        self.assertFalse(any(item.startswith("sandbox_mode=") for item in argv))

    def test_project_lookup_does_not_fall_back(self):
        self.policy.project_for = mock.Mock(return_value=None)
        self.start()
        self.policy.project_for.assert_called_once_with(str(self.work))
        self.policy.resolve.assert_called_once_with("review_plan_cx", machine_key="Some-Other-Host", project="")

    def test_terminal_wall_output_after_attach(self):
        wall = self.bin / "term_wall_ensure.sh"
        wall.write_text('#!/bin/sh\n[ "$1" = --print-url ] || exit 1\nprintf "TERM_WALL=fake\\n"\n')
        wall.chmod(0o755)
        with mock.patch.object(cc, "SCRIPT_PATH", self.bin / SCRIPT.name), \
                mock.patch.object(cc, "print_term_wall_url", PRINT_TERM_WALL_URL):
            rc, out = self.cli(*self.tui_args())
        self.assertEqual(rc, 0, out)
        self.assertTrue(out.splitlines()[-2].startswith("ATTACH:"))
        self.assertEqual(out.splitlines()[-1], "TERM_WALL=fake")

    def tui_args(self, role="review", *extra, prompt=None, work=None, out=None):
        return ["tui", "--as", POLICY_ROLE.get(role, role), "--prompt", str(prompt or self.prompt), "--cwd", str(work or self.work),
                "--out", str(out or self.out), *extra]

    def start(self, role="review", *extra, **kw):
        rc, out = self.cli(*self.tui_args(role, *extra, **kw))
        self.assert_line(out, rf"CODEX_CALL=STARTED call={ID} role={role} mode=tui session=cc-codex-{ID} call_json=.+",
                         rc, 0)
        self.assertEqual(self.exec_calls(), [])
        return self.only_call_json(kw.get("out"))

    def test_tui_explore(self):
        """explore（Luna）也走交互界面（2026-12-17）。"""
        del os.environ["CODEX_CALL_ALLOW_NONINTERACTIVE"]
        os.environ["AGENT_CALL_PARENT"] = "codex:outer"
        os.environ["FAKE_CODEX_REPORT"] = "检索结果"
        cpath = self.start("explore")
        sh = (cpath.parent / "tui.sh").read_text()
        self.assertIn("read-only", sh)
        self.assertIn("gpt-6-luna", sh)
        self.alive.write_text("")
        self.assertEqual(self.run_script(cpath.parent / "tui.sh"), 0)
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0", "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=PASS call={ID} role=explore model=gpt-6-luna effort=high sandbox=read-only .*",
                         rc, 0)

    def test_tui_start_and_collect_extra_turns(self):
        os.environ["FAKE_CODEX_EXTRA_TURNS"] = "1"
        os.environ["FAKE_CODEX_REPORT"] = "首轮报告"
        cpath = self.start("review")
        tm = [json.loads(x) for x in self.tmux_log.read_text().splitlines()]
        self.assertEqual(tm[0][:7], ["new-session", "-d", "-x", "120", "-y", "40", "-s"])
        sh = (cpath.parent / "tui.sh").read_text()
        self.assertIn("approval_policy=", sh)
        self.assertIn("read-only", sh)
        self.alive.write_text("")
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assert_line(out, rf"CODEX_COLLECT=FAIL reason=timeout call={ID}", rc, 1)
        self.assertEqual(self.run_script(cpath.parent / "tui.sh"), 0)
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0", "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_COLLECT=PASS call={ID} thread={UUIDR} turn={UUIDR} extra_turns=1", rc, 0)
        self.assertEqual((cpath.parent / "report.md").read_text(), "首轮报告")
        self.assert_line(out, rf"CODEX_CALL=PASS call={ID} role=review model=gpt-6\.2-sol effort=high sandbox=read-only .*")

    def test_collect_extra_turns_zero_then_one(self):
        os.environ["FAKE_CODEX_REPORT"] = "首轮报告"
        cpath = self.start("think")
        self.run_script(cpath.parent / "tui.sh")
        rc, out1 = self.cli("collect", "--call", str(cpath), "--timeout", "0", "--subagent-wait", "0")
        self.assert_line(out1, rf"CODEX_COLLECT=PASS call={ID} thread=\S+ turn=\S+ extra_turns=0", rc, 0)
        ro_path = next(self.day.glob("rollout-*.jsonl"))
        t = tid()
        with open(ro_path, "a") as f:
            for r in [ev("event_msg", {"type": "task_started", "turn_id": t}),
                      ev("event_msg", {"type": "task_complete", "turn_id": t, "last_agent_message": "第二轮"})]:
                f.write(json.dumps(r) + "\n")
        rc, out2 = self.cli("collect", "--call", str(cpath), "--timeout", "0", "--subagent-wait", "0")
        self.assert_line(out2, rf"CODEX_COLLECT=PASS call={ID} thread=\S+ turn=\S+ extra_turns=1", rc, 0)
        turn1 = [x for x in out1.split() if x.startswith("turn=")][0]
        self.assertIn(turn1, out2)
        self.assertEqual((cpath.parent / "report.md").read_text(), "首轮报告")

    def test_chat_does_not_pass_sandbox(self):
        cpath = self.start("chat")
        sh = (cpath.parent / "tui.sh").read_text()
        self.assertNotIn("approval_policy", sh)
        self.assertNotIn(" -s ", sh)
        self.assertIn("用户会直接在这里与你对话", (cpath.parent / "prompt.full.md").read_text())

    def test_operate_send_line(self):
        cpath = self.start("operate", "--send-task")
        prompt = (cpath.parent / "prompt.full.md").read_text()
        self.assertIn(cc.OPERATE_SEND_LINE, prompt)
        self.assertIn(cc.OPERATE_EXTRA, prompt)

    def test_tui_path_with_space_and_chinese(self):
        work = self.tmp / "工作 目录"
        work.mkdir()
        out = self.tmp / "输出 根"
        prompt = self.tmp / "任务 正文.md"
        prompt.write_text("聊聊 $(echo 不应执行) `id`\n", encoding="utf-8")
        cpath = self.start("think", prompt=prompt, work=work, out=out)
        self.run_script(cpath.parent / "tui.sh")
        call_argv = self.exec_calls()[0]
        self.assertEqual(call_argv[call_argv.index("-C") + 1], str(work))
        self.assertIn("$(echo 不应执行) `id`", call_argv[-1])  # 提示词原样作为一个参数，不被 shell 再解释
        rc, o = self.cli("collect", "--call", str(cpath), "--timeout", "0", "--subagent-wait", "0")
        self.assert_line(o, rf"CODEX_COLLECT=PASS call={ID} thread=\S+ turn=\S+ extra_turns=0", rc, 0)

    def test_empty_report_removes_old(self):
        os.environ["FAKE_CODEX_REPORT_NULL"] = "1"
        cpath = self.start("review")
        (cpath.parent / "report.md").write_text("旧报告")
        self.run_script(cpath.parent / "tui.sh")
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assert_line(out, rf"CODEX_COLLECT=FAIL reason=empty_report call={ID} thread=\S+ turn=\S+", rc, 1)
        self.assertFalse((cpath.parent / "report.md").exists())
        self.assertNotIn("CODEX_COLLECT=PASS", out)

    def test_collect_exited_without_completion(self):
        cpath = self.start("review")
        call = cc.read_json(cpath)
        make_rollout(self.day, tid(), [(tid(), "gpt-6.2-sol", "high", "read-only",
                                        f"CODEX_CALL_ID={call['call_id']}\nx", [], None)])
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assert_line(out, rf"CODEX_COLLECT=FAIL reason=exited call={ID} turn=\S+", rc, 1)

    def test_collect_tui_nonzero_exit_without_match(self):
        os.environ["FAKE_CODEX_UNAVAILABLE"] = "gpt-6.2-sol"
        cpath = self.start("review")
        self.run_script(cpath.parent / "tui.sh")
        self.assertEqual(cc.read_json(cpath)["exit_code"], 1)
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assert_line(out, rf"CODEX_COLLECT=FAIL reason=exit call={ID} exit_code=1", rc, 1)

    def test_collect_timeout_when_alive(self):
        cpath = self.start("review")
        self.alive.write_text("")
        call = cc.read_json(cpath)
        make_rollout(self.day, tid(), [(tid(), "gpt-6.2-sol", "high", "read-only",
                                        f"CODEX_CALL_ID={call['call_id']}\nx", [], None)])
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assert_line(out, rf"CODEX_COLLECT=FAIL reason=timeout call={ID}", rc, 1)


class TestRound3(Base):
    """第三轮：来源字段绑定、主机否决、退出码优先、派发参数、每轮归属、verify 回写、脚本退出码、回退条件。"""

    # 1
    def test_provenance_real_user_starting_with_agents_md(self):
        cid = "review-1205190000-aaaa"
        t = tid()
        make_rollout(self.day, tid(), [(t, "gpt-6.2-sol", "high", "read-only",
                                        [("# AGENTS.md instructions\n真实用户写的", "user"),
                                         (f"CODEX_CALL_ID={cid}\n第二条", "user")], [], "r")])
        self.assertEqual(cc.find_by_call_id(self.root, cid, None), [])

    def test_provenance_skips_agents_md_and_harness(self):
        cid = "review-1205190000-bbbb"
        t = tid()
        p = make_rollout(self.day, tid(), [(t, "gpt-6.2-sol", "high", "read-only",
                                            [("注入的说明", "agents_md"), ("宿主上下文", "harness"),
                                             (f"CODEX_CALL_ID={cid}\n正文", "user")], [], "r")])
        self.assertEqual(cc.find_by_call_id(self.root, cid, None), [(p, t)])

    def test_sample_has_provenance(self):
        p = self.stage("tui_nonce_review.jsonl", TUI_THREAD)
        ro = cc.Rollout(p)
        self.assertTrue(all(isinstance(x[1], bool) for x in ro.user_msgs[TUI_TURN]))
        self.assertEqual(ro.turns_with_call_id(TUI_CALL_ID), [TUI_TURN])

    # 2
    def base(self):
        return ["run", "--as", "review_plan_cx", "--prompt", str(self.prompt), "--cwd", str(self.work), "--out", str(self.out)]

    def test_hostname_aws_not_overridden_by_forced_key(self):
        os.environ["AGENTMETARULES_MACHINE"] = "Some-Other-Host"
        with mock.patch.object(cc.socket, "gethostname", return_value="ip-10-242-11-177"):
            rc, out = self.cli(*self.base())
        self.assert_line(out, r"CODEX_CALL=REFUSED reason=aws_host detail=ip-10-242-11-177", rc, 2)
        self.assertEqual(self.codex_calls(), [])

    def test_machine_config_structure(self):
        for content in ("[]", "{}", '{"machines": []}', '"x"'):
            self.targets.write_text(content)
            rc, out = self.cli(*self.base())
            self.assert_line(out, r"CODEX_CALL=REFUSED reason=machine_config detail=\S+", rc, 2)
        self.assertEqual(self.codex_calls(), [])

    # 3
    def _tui(self):
        rc, out = self.cli("tui", "--as", "review_plan_cx", "--prompt", str(self.prompt), "--cwd", str(self.work),
                           "--out", str(self.out))
        self.assertEqual(rc, 0, out)
        return self.only_call_json()

    def test_tui_completed_but_exit_nonzero(self):
        os.environ["FAKE_CODEX_EXIT"] = "4"
        cpath = self._tui()
        self.assertEqual(self.run_script(cpath.parent / "tui.sh"), 4)
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0", "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_COLLECT=FAIL reason=exit call={ID} exit_code=4", rc, 1)
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=exit call={ID} role=review exit_code=4")
        self.assertNotIn("PASS", out)

    def test_exit_before_ambiguity(self):
        cpath = self._tui()
        call = cc.read_json(cpath)
        for _ in range(2):
            make_rollout(self.day, tid(), [(tid(), "gpt-6.2-sol", "high", "read-only",
                                            f"CODEX_CALL_ID={call['call_id']}\nx", [], "r")])
        cc.update_call(cpath, lambda c: c.update(exit_code=7))
        self.alive.write_text("")
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assert_line(out, rf"CODEX_COLLECT=FAIL reason=exit call={ID} exit_code=7", rc, 1)

    # 4
    def _parent_child(self, args, child_model="gpt-6-luna"):
        p, pt, c, ct = tid(), tid(), tid(), tid()
        make_rollout(self.day, p, [(pt, "gpt-6.2-sol", "high", "read-only", "x",
                                    [{"type": "function_call", "name": "spawn_agent", "namespace": "collaboration",
                                      "arguments": json.dumps(args), "call_id": "call_k"}], "done")])
        make_rollout(self.day, c, [(ct, child_model, "high", "read-only", "y", [], "ok")], parent=p, agent="k",
                     parent_turn=pt)
        return p, pt

    def test_spawn_args_missing_keys_unparsed(self):
        for missing in ("model", "reasoning_effort", "fork_turns"):
            full = {"task_name": "k", "model": "gpt-6-luna", "reasoning_effort": "high", "fork_turns": "none"}
            full.pop(missing)
            p, pt = self._parent_child(full)
            r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high")
            self.assertEqual((r["verdict"], r["reason"]), ("UNVERIFIED", "subagent_unparsed"), missing)

    def test_js_bracket_spawn_unparsed(self):
        for src in ('await tools["spawn_agent"]({})', "collaboration['spawn_agent']({})"):
            p, pt = tid(), tid()
            make_rollout(self.day, p, [(pt, "gpt-6.2-sol", "high", "read-only", "x",
                                        [{"type": "custom_tool_call", "name": "exec", "namespace": None, "input": src}],
                                        "done")])
            r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high")
            self.assertEqual((r["verdict"], r["reason"]), ("UNVERIFIED", "subagent_unparsed"), src)

    # 5
    def test_followup_in_turn_b_of_child_created_in_turn_a(self):
        p, ta, tb, c, c1, c2 = tid(), tid(), tid(), tid(), tid(), tid()
        make_rollout(self.day, p, [(ta, "gpt-6.2-sol", "high", "read-only", "a", [spawn("k")], "ra"),
                                   (tb, "gpt-6.2-sol", "high", "read-only", "b",
                                    [{"type": "function_call", "name": "followup_task", "namespace": "collaboration",
                                      "arguments": "{}"}], "rb")],
                     spawn_outputs=[("call_k", json.dumps({"task_name": "/root/k"}))])
        make_rollout(self.day, c, [(c1, "gpt-6-luna", "high", "read-only", "y1", [], "ok1"),
                                   (c2, "gpt-6-luna", "high", "read-only", "y2", [], None)],
                     parent=p, agent="k", turn_parents=[ta, tb])
        ra = cc.verify_turn(self.root, p, ta, "gpt-6.2-sol", "high", subagent_wait=0)
        self.assertEqual((ra["verdict"], ra["fields"]["subagents"]), ("PASS", 1), ra)
        rb = cc.verify_turn(self.root, p, tb, "gpt-6.2-sol", "high", subagent_wait=0)
        self.assertEqual((rb["verdict"], rb["reason"]), ("UNVERIFIED", "subagent_running"))

    def test_multi_turn_descendant_running(self):
        p, pt, c, c1, c2 = tid(), tid(), tid(), tid(), tid()
        make_rollout(self.day, p, [(pt, "gpt-6.2-sol", "high", "read-only", "a", [spawn("k")], "ra")])
        make_rollout(self.day, c, [(c1, "gpt-6-luna", "high", "read-only", "y1", [], "ok1"),
                                   (c2, "gpt-6-luna", "high", "read-only", "y2", [], None)],
                     parent=p, agent="k", turn_parents=[pt, pt])
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high", subagent_wait=0)
        self.assertEqual((r["verdict"], r["reason"]), ("UNVERIFIED", "subagent_running"))

    def test_head_only_child_is_running_not_missing(self):
        p, pt, c = tid(), tid(), tid()
        make_rollout(self.day, p, [(pt, "gpt-6.2-sol", "high", "read-only", "a", [spawn("k")], "ra")])
        make_rollout(self.day, c, [], parent=p, agent="k")
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high", subagent_wait=0)
        self.assertEqual((r["verdict"], r["reason"]), ("UNVERIFIED", "subagent_running"))

    def test_attribution_without_parent_key_unparsed(self):
        p, pt, c, ct = tid(), tid(), tid(), tid()
        make_rollout(self.day, p, [(pt, "gpt-6.2-sol", "high", "read-only", "a", [spawn("k")], "ra")])
        make_rollout(self.day, c, [(ct, "gpt-6-luna", "high", "read-only", "y", [], "ok")], parent=p, agent="k",
                     attribution="no_parent_key")
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high", subagent_wait=0)
        self.assertEqual((r["verdict"], r["reason"]), ("UNVERIFIED", "subagent_unparsed"))

    # 6
    def test_verify_call_rechecks_report_and_writes_back(self):
        rc, out = self.cli("run", "--as", "think", "--prompt", str(self.prompt), "--cwd", str(self.work),
                           "--out", str(self.out), "--subagent-wait", "0")
        self.assertEqual(rc, 0, out)
        cpath = self.only_call_json()
        cc.update_call(cpath, lambda c: c["turns"][0].pop("verify"))
        rc, out = self.cli("verify", "--call", str(cpath), "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=PASS call={ID} role=think .*", rc, 0)
        self.assertIn("subagent_commands", cc.read_json(cpath)["turns"][0]["verify"])
        (cpath.parent / "report.md").unlink()
        rc, out = self.cli("verify", "--call", str(cpath), "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=empty_report call={ID} role=think thread=\S+ turn=\S+", rc, 1)
        self.assertEqual(cc.read_json(cpath)["turns"][0]["reason"], "empty_report")

    def test_parent_partial_line_is_incomplete(self):
        th, t = tid(), tid()
        path = make_rollout(self.day, th, [(t, "gpt-6-luna", "high", "read-only", "x", [], "ok")])
        with open(path, "a") as f:
            f.write('{"timestamp": "x", "ty')
        r = cc.verify_turn(self.root, th, t, "gpt-6-luna", "high")
        self.assertEqual((r["verdict"], r["reason"]), ("UNVERIFIED", "incomplete_turn"))

    # 9
    def _detach(self):
        rc, out = self.cli("run", "--as", "cx_explore", "--prompt", str(self.prompt), "--cwd", str(self.work),
                           "--out", str(self.out), "--detach")
        self.assertEqual(rc, 0, out)
        return self.only_call_json()

    def test_run_sh_exit_codes(self):
        cpath = self._detach()
        self.assertEqual(self.run_script(cpath.parent / "run.sh"), 0)
        shutil.rmtree(self.out)
        os.environ["FAKE_CODEX_EXIT"] = "4"
        cpath = self._detach()
        self.assertEqual(self.run_script(cpath.parent / "run.sh"), 4)
        shutil.rmtree(self.out)
        os.environ["FAKE_CODEX_EXIT"] = "0"
        cpath = self._detach()
        sh = cpath.parent / "run.sh"
        sh.write_text(sh.read_text().replace(str(cpath), str(cpath.parent / "gone.json")))
        self.assertEqual(self.run_script(sh), 125)

    def test_tui_sh_exit_codes(self):
        cpath = self._tui()
        self.assertEqual(self.run_script(cpath.parent / "tui.sh"), 0)
        shutil.rmtree(self.out)
        cpath = self._tui()
        sh = cpath.parent / "tui.sh"
        sh.write_text(sh.read_text().replace(f"--call {cpath}", f"--call {cpath.parent / 'gone.json'}"))
        self.assertEqual(self.run_script(sh), 125)
        self.assertIn("CODEX_CALL=FAIL reason=exit detail=record_exit_failed rc=0",
                      (cpath.parent / "tui.exit.log").read_text())

    # 10
    def test_model_text_in_events_no_model_detail(self):
        # 模型回答里出现「model not found」字样（在事件流里），stderr 干净 → 不附 detail
        os.environ["FAKE_CODEX_EXIT"] = "2"
        os.environ["FAKE_CODEX_REPORT"] = "Error: model gpt-x not found"
        rc, out = self.cli("run", "--as", "think", "--prompt", str(self.prompt), "--cwd", str(self.work),
                           "--out", str(self.out), "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=exit call={ID} role=think exit_code=2", rc, 1)
        self.assertEqual(len(self.exec_calls()), 1)


class TestRound4(Base):
    """第四轮：写回时重读退出码、续派待核验、回退前提、来源未知、失败派发、字符串里的派发名、报告发布时机。"""

    def _tui_with_child_running(self):
        rc, out = self.cli("tui", "--as", "review_plan_cx", "--prompt", str(self.prompt), "--cwd", str(self.work),
                           "--out", str(self.out))
        self.assertEqual(rc, 0, out)
        cpath = self.only_call_json()
        call = cc.read_json(cpath)
        p, pt, c, ct = tid(), tid(), tid(), tid()
        make_rollout(self.day, p, [(pt, "gpt-6.2-sol", "high", "read-only",
                                    f"CODEX_CALL_ID={call['call_id']}\n正文", [spawn("k")], "报告")],
                     cwd=str(self.work), spawn_outputs=[("call_k", json.dumps({"task_name": "/root/k"}))])
        cp = make_rollout(self.day, c, [(ct, "gpt-6-luna", "high", "read-only", "y", [], None)], parent=p, agent="k",
                          parent_turn=pt, cwd=str(self.work))
        return cpath, cp, ct

    # 1
    def test_exit_written_while_waiting_for_descendants(self):
        cpath, cp, ct = self._tui_with_child_running()
        self.alive.write_text("")

        def later():
            cc.update_call(cpath, lambda c: c.update(exit_code=3))
            with open(cp, "a") as f:
                f.write(json.dumps(ev("event_msg", {"type": "task_complete", "turn_id": ct,
                                                    "last_agent_message": "完成"})) + "\n")
        threading.Timer(0.2, later).start()
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0", "--subagent-wait", "5")
        self.assert_line(out, rf"CODEX_COLLECT=FAIL reason=exit call={ID} exit_code=3", rc, 1)
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=exit call={ID} role=review exit_code=3")
        self.assertNotIn("PASS", out)

    def test_tui_gone_without_exit_code_is_exited(self):
        cpath, cp, ct = self._tui_with_child_running()
        with open(cp, "a") as f:
            f.write(json.dumps(ev("event_msg", {"type": "task_complete", "turn_id": ct, "last_agent_message": "完成"}))
                    + "\n")
        (cpath.parent / "tui.exit.log").write_text("CODEX_CALL=FAIL reason=exit detail=record_exit_failed rc=0\n")
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0", "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_COLLECT=FAIL reason=exited call={ID}( thread=\S+ turn=\S+)?", rc, 1)
        self.assertNotIn("PASS", out)

    def test_verify_call_rereads_exit(self):
        rc, out = self.cli("run", "--as", "think", "--prompt", str(self.prompt), "--cwd", str(self.work),
                           "--out", str(self.out), "--subagent-wait", "0")
        cpath = self.only_call_json()
        cc.update_call(cpath, lambda c: c.update(exit_code=5))
        rc, out = self.cli("verify", "--call", str(cpath), "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=exit call={ID} role=think exit_code=5", rc, 1)
        self.assertEqual(cc.read_json(cpath)["turns"][0]["reason"], "exit")

    # 2
    def _followup_tree(self, child_b_turn):
        p, ta, tb, c, c1, c2 = tid(), tid(), tid(), tid(), tid(), tid()
        make_rollout(self.day, p, [(ta, "gpt-6.2-sol", "high", "read-only", "a", [spawn("k")], "ra"),
                                   (tb, "gpt-6.2-sol", "high", "read-only", "b",
                                    [{"type": "function_call", "name": "followup_task", "namespace": "collaboration",
                                      "arguments": json.dumps({"target": "k", "message": "再查"}), "call_id": "fu1"},
                                     {"type": "function_call", "name": "send_message", "namespace": "collaboration",
                                      "arguments": json.dumps({"target": "k", "message": "提示"}), "call_id": "sm1"}],
                                    "rb")],
                     spawn_outputs=[("call_k", json.dumps({"task_name": "/root/k"})), ("fu1", ""), ("sm1", "")])
        turns = [(c1, "gpt-6-luna", "high", "read-only", "y1", [], "ok1")]
        parents = [ta]
        if child_b_turn:
            turns.append((c2, "gpt-6-luna", "high", "read-only", "y2", [], "ok2"))
            parents.append(tb)
        make_rollout(self.day, c, turns, parent=p, agent="k", turn_parents=parents)
        return p, tb

    def test_followup_turn_not_yet_written(self):
        p, tb = self._followup_tree(child_b_turn=False)
        r = cc.verify_turn(self.root, p, tb, "gpt-6.2-sol", "high", subagent_wait=0)
        self.assertEqual((r["verdict"], r["reason"]), ("UNVERIFIED", "subagent_running"))

    def test_followup_turn_written_and_done(self):
        p, tb = self._followup_tree(child_b_turn=True)
        r = cc.verify_turn(self.root, p, tb, "gpt-6.2-sol", "high", subagent_wait=0)
        self.assertEqual((r["verdict"], r["fields"]["subagents"]), ("PASS", 1), r)

    def test_failed_followup_not_required(self):
        p, ta, tb, c, c1 = tid(), tid(), tid(), tid(), tid()
        make_rollout(self.day, p, [(ta, "gpt-6.2-sol", "high", "read-only", "a", [spawn("k")], "ra"),
                                   (tb, "gpt-6.2-sol", "high", "read-only", "b",
                                    [{"type": "function_call", "name": "followup_task", "namespace": "collaboration",
                                      "arguments": json.dumps({"target": "k"}), "call_id": "fu1"}], "rb")],
                     spawn_outputs=[("call_k", json.dumps({"task_name": "/root/k"})),
                                    ("fu1", "failed to parse function arguments: missing field `message`")])
        make_rollout(self.day, c, [(c1, "gpt-6-luna", "high", "read-only", "y1", [], "ok1")], parent=p, agent="k",
                     turn_parents=[ta])
        r = cc.verify_turn(self.root, p, tb, "gpt-6.2-sol", "high", subagent_wait=0)
        self.assertEqual((r["verdict"], r["fields"]["subagents"]), ("PASS", 0), r)

    # 3
    # 4
    def test_provenance_array_without_type_falls_back_to_prefix(self):
        cid = "review-1205200000-cccc"
        t, th = tid(), tid()
        p = make_rollout(self.day, th, [(t, "gpt-6.2-sol", "high", "read-only", f"CODEX_CALL_ID={cid}\n正文", [], "r")])
        lines = p.read_text().splitlines()
        recs = [json.loads(x) for x in lines]
        for r in recs:
            if r["payload"].get("role") == "user":
                r["payload"]["internal_chat_message_metadata_passthrough"]["content_item_metadata"] = [{}]
        p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs))
        self.assertEqual(cc.find_by_call_id(self.root, cid, None), [(p, t)])

    # 5
    def test_failed_spawn_then_successful_retry(self):
        p, pt, c, ct = tid(), tid(), tid(), tid()
        bad = spawn("k")
        bad["call_id"] = "call_bad"
        good = spawn("k")
        good["call_id"] = "call_good"
        make_rollout(self.day, p, [(pt, "gpt-6.2-sol", "high", "read-only", "x", [bad, good], "done")],
                     spawn_outputs=[("call_bad", "failed to parse function arguments: unknown field `target`"),
                                    ("call_good", json.dumps({"task_name": "/root/k"}))])
        make_rollout(self.day, c, [(ct, "gpt-6-luna", "high", "read-only", "y", [], "ok")], parent=p, agent="k",
                     parent_turn=pt)
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high", subagent_wait=0)
        self.assertEqual((r["verdict"], r["fields"]["subagents"]), ("PASS", 1), r)

    # 6
    def test_spawn_name_in_string_or_comment_not_counted(self):
        for src in ('text("tools.spawn_agent")', "// tools.spawn_agent({})\ntext('x')",
                    "/* collaboration['spawn_agent'] */ text(1)", "const s = `tools[\"spawn_agent\"]`;"):
            p, pt = tid(), tid()
            make_rollout(self.day, p, [(pt, "gpt-6.2-sol", "high", "read-only", "x",
                                        [{"type": "custom_tool_call", "name": "exec", "namespace": None, "input": src}],
                                        "done")])
            r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high", subagent_wait=0)
            self.assertEqual(r["verdict"], "PASS", (src, r))
        self.assertTrue(cc.js_spawns('await tools . spawn_agent({})'))
        self.assertTrue(cc.js_spawns("collaboration['spawn_agent']({})"))
        self.assertFalse(cc.js_spawns("tools['other']({})"))

    # 7
    def test_report_not_published_on_failure(self):
        os.environ["FAKE_CODEX_EXIT"] = "3"
        rc, out = self.cli("run", "--as", "think", "--prompt", str(self.prompt), "--cwd", str(self.work),
                           "--out", str(self.out), "--subagent-wait", "0")
        self.assertEqual(rc, 1, out)
        self.assertFalse((self.only_call_json().parent / "report.md").exists())


class TestRound5(Base):
    """第五轮：取消自动回退、verify --call 不改写 collect 的失败、模板插值里的派发。"""

    def test_no_auto_fallback_gives_next_model(self):
        os.environ["FAKE_CODEX_UNAVAILABLE"] = "gpt-6.2-astra"
        rc, out = self.cli("run", "--as", "think", "--prompt", str(self.prompt), "--cwd", str(self.work),
                           "--out", str(self.out), "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=exit call={ID} role=think exit_code=1 detail=model_unavailable "
                              rf"next_model=gpt-6-astra", rc, 1)
        self.assertEqual([a[a.index("-m") + 1] for a in self.exec_calls()], ["gpt-6.2-astra"])
        self.assertFalse((self.only_call_json().parent / "report.md").exists())

    def test_lowest_model_has_no_next(self):
        os.environ["FAKE_CODEX_UNAVAILABLE"] = "gpt-6-astra"
        rc, out = self.cli("run", "--as", "think", "--prompt", str(self.prompt), "--cwd", str(self.work),
                           "--out", str(self.out), "--model", "gpt-6-astra", "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=exit call={ID} role=think exit_code=1 detail=model_unavailable",
                         rc, 1)

    def test_catalog_family_empty_is_model_unavailable(self):
        (self.tmp / "catalog.json").write_text(json.dumps({"models": [{"slug": "gpt-6-luna", "visibility": "list"}]}))
        rc, out = self.cli("run", "--as", "think", "--prompt", str(self.prompt), "--cwd", str(self.work),
                           "--out", str(self.out))
        self.assert_line(out, r"CODEX_CALL=FAIL reason=model_unavailable detail=\S+", rc, 1)

    def test_verify_after_collect_exited_stays_fail(self):
        rc, out = self.cli("tui", "--as", "review_plan_cx", "--prompt", str(self.prompt), "--cwd", str(self.work),
                           "--out", str(self.out))
        cpath = self.only_call_json()
        sh = cpath.parent / "tui.sh"
        sh.write_text(sh.read_text().replace(f"--call {cpath}", f"--call {cpath.parent / 'gone.json'}"))
        self.run_script(sh)  # 交互轮完成，但退出码写回失败；tmux 已退出
        self.assertIsNone(cc.read_json(cpath)["exit_code"])
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0", "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_COLLECT=FAIL reason=exited call={ID}( thread=\S+ turn=\S+)?", rc, 1)
        rc, out = self.cli("verify", "--call", str(cpath), "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=exited call={ID} role=review", rc, 1)
        self.assertEqual(cc.read_json(cpath)["turns"][0]["reason"], "exited")
        # 退出码此时已是 0（例如人工补写）才可重新核验为 PASS
        cc.update_call(cpath, lambda c: c.update(exit_code=0))
        rc, out = self.cli("verify", "--call", str(cpath), "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=PASS call={ID} role=review .*", rc, 0)

    def test_template_interpolation_spawn(self):
        self.assertTrue(cc.js_spawns("text(`${await tools.spawn_agent({})}`)"))
        self.assertFalse(cc.js_spawns("text(`tools.spawn_agent`)"))
        self.assertTrue(cc.js_spawns('x(`a ${tools["spawn_agent"]({})} b`)'))


class TestPostMerge(Base):
    """合并后小修：插值里字符串中的花括号、verify --call 先处理已持久化的失败。"""

    def test_interp_with_brace_in_string(self):
        self.assertTrue(cc.js_spawns('text(`${("}", await tools.spawn_agent(args))}`)'))
        self.assertTrue(cc.js_spawns('text(`${/* } */ tools.spawn_agent(a)}`)'))
        self.assertFalse(cc.js_spawns('text(`${"}"} tools.spawn_agent`)'))

    def test_session_gone_before_completion_then_verify_stays_exited(self):
        rc, out = self.cli("tui", "--as", "review_plan_cx", "--prompt", str(self.prompt), "--cwd", str(self.work),
                           "--out", str(self.out))
        cpath = self.only_call_json()
        call = cc.read_json(cpath)
        make_rollout(self.day, tid(), [(tid(), "gpt-6.2-sol", "high", "read-only",
                                        f"CODEX_CALL_ID={call['call_id']}\nx", [], None)])
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assert_line(out, rf"CODEX_COLLECT=FAIL reason=exited call={ID} turn=\S+", rc, 1)
        rc, out = self.cli("verify", "--call", str(cpath), "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=exited call={ID} role=review", rc, 1)

    def test_verify_unbound_with_persisted_exit(self):
        rc, out = self.cli("tui", "--as", "review_plan_cx", "--prompt", str(self.prompt), "--cwd", str(self.work),
                           "--out", str(self.out))
        cpath = self.only_call_json()
        cc.update_call(cpath, lambda c: c.update(exit_code=2))
        rc, out = self.cli("verify", "--call", str(cpath))
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=exit call={ID} role=review exit_code=2", rc, 1)


class TestTrustAuto(Base):
    CODEX_STARTUP = "› Ask Codex to do anything\n? for shortcuts"

    def check_trust(self, host, panes, expected, keys=()):
        name = f"cc-{host}-explore-1218200432-12c3"
        path = self.tmp / "call.json"
        cc.write_json(path, {})
        screens = iter(panes)
        captured, sent = [], []

        def tmux(argv, **kwargs):
            self.assertEqual(argv[0], cc.tmux_bin())
            self.assertEqual(argv[-2 if argv[1] == "send-keys" else -1], f"{name}:")
            if argv[1] == "capture-pane":
                captured.append(argv)
                pane = next(screens)
                return subprocess.CompletedProcess(argv, int(pane is None), pane or "")
            self.assertEqual(argv[1:3], ["send-keys", "-t"])
            sent.append(argv[-1])
            return subprocess.CompletedProcess(argv, 0)

        with mock.patch.object(cc.subprocess, "run", side_effect=tmux), \
                mock.patch.object(cc.time, "sleep") as sleep, mock.patch.object(cc, "emit") as emit:
            cc.auto_trust(path, name, host)
        emit.assert_called_once_with(f"TRUST_AUTO={expected}")
        self.assertEqual(sent, list(keys))
        trust = cc.read_json(path)["trust_auto"]
        self.assertEqual(trust["ok"], expected != "FAIL")
        self.assertEqual(trust["seen"], bool(keys))
        self.assertEqual(bool(trust["pressed_at"]), bool(keys))
        if "Down" in keys:
            sleep.assert_any_call(0.5)
        self.assertEqual(len(captured), len(panes))

    def test_new_claude_directory(self):
        self.check_trust("claude", ["Yes, I trust this folder", "❯"], "PASS", ["Down", "Enter"])

    def test_already_trusted(self):
        for ready in ("esc to interrupt\n  GPT-6-Luna high · /x",
                      "esc to interrupt", "  GPT-6-Luna high · /x"):
            with self.subTest(ready=ready):
                self.check_trust("codex", [self.CODEX_STARTUP, ready], "SKIP")

    def test_slow_start(self):
        self.check_trust("codex", ["", "", "Trust and continue", "• 正在读取"], "PASS", ["Enter"])

    def test_codex_startup_lines_before_trust_prompt(self):
        self.check_trust(
            "codex",
            [self.CODEX_STARTUP, self.CODEX_STARTUP, "Trust this folder?\n› 1. Trust and continue",
             "› Ask Codex to do anything"],
            "PASS",
            ["Enter"],
        )

    def test_prompt_does_not_disappear(self):
        self.check_trust("codex", ["Trust and continue"] * 6, "FAIL", ["Enter"])

    def test_session_unavailable(self):
        self.check_trust("claude", [None], "FAIL")


class TestClaude(Base):
    def args(self, role="explore", *extra):
        return ["claude-tui", "--as", role, "--prompt", str(self.prompt),
                "--cwd", str(self.work), "--out", str(self.out), *extra]

    def start(self):
        rc, out = self.cli(*self.args())
        self.assert_line(out, rf"CLAUDE_CALL=STARTED call={ID} role=explore mode=tui .*", rc, 0)
        cpath = self.only_call_json()
        call = cc.read_json(cpath)
        project = str(self.work).replace("/", "-").replace(".", "-").replace("_", "-")
        transcript = self.tmp / ".claude" / "projects" / project / f"{call['session_id']}.jsonl"
        patch = mock.patch.object(cc.Path, "home", return_value=self.tmp)
        patch.start()
        self.addCleanup(patch.stop)
        return cpath, call, transcript

    def assistant(self, model="claude-haiku-5-5", effort="high", text="首轮报告", stop="end_turn", blocks=None):
        record = {"type": "assistant", "message": {"model": model, "stop_reason": stop,
                  "content": blocks if blocks is not None else [{"type": "text", "text": text}]}}
        if effort:
            record["effort"] = effort
        return record

    def write_log(self, path, *rows):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))

    def user(self, content, **extra):
        return {"type": "user", "message": {"content": content}, **extra}

    def test_launch_collect_verify_close(self):
        cpath, call, transcript = self.start()
        name = call["tmux_session"]
        args = json.loads(self.tmux_log.read_text().splitlines()[0])
        self.assertEqual(args[:-1], ["new-session", "-d", "-s", name, "-c", str(self.work), "-e",
                                     f"AGENT_CALL_PARENT=claude:{call['call_id']}"])
        self.assertEqual(shlex.split(args[-1]), ["bash", str(cpath.parent / "claude.sh")])
        script = (cpath.parent / "claude.sh").read_text(encoding="utf-8")
        argv = shlex.split(script.splitlines()[-1])
        self.assertEqual(argv[:-1], ["exec", "claude", "--session-id", call["session_id"],
                                     "--remote-control", call["call_id"], "-n", call["call_id"],
                                     "--model", "haiku", "--effort", "high", "--permission-mode", "auto"])
        prompt = (cpath.parent / "prompt.full.md").read_text(encoding="utf-8")
        self.assertEqual(prompt.splitlines()[0], f"AGENT_CALL_ID={call['call_id']}")
        self.assertEqual(str(uuid.UUID(call["session_id"])), call["session_id"])
        self.policy.resolve.side_effect = AssertionError("核验只用钉住的策略")
        self.write_log(transcript, self.user("元数据", isMeta=True), self.user(prompt),
                       dict(self.assistant(effort=None), output_config={"effort": "high"}),
                       self.user("追问"), self.assistant(model="claude-opus-5-5", text="第二轮"))
        for command in (("collect", "--timeout", "0"), ("verify",)):
            rc, out = self.cli(*command, "--call", str(cpath))
            self.assert_line(out, rf"CLAUDE_CALL=PASS call={ID} role=explore model=claude-haiku-5-5 "
                                  rf"effort=high session={UUIDR} subagents=0 sub_bad=0 workflows=0", rc, 0)
            self.assertEqual((cpath.parent / "report.md").read_text(), "首轮报告")
        rc, out = self.cli("close", "--call", str(cpath))
        self.assertEqual(rc, 0, out)
        self.assertEqual(json.loads(self.tmux_log.read_text().splitlines()[-1]),
                         ["kill-session", "-t", f"={name}"])

    def test_long_prompt_uses_short_tmux_command(self):
        self.out = self.tmp / "out 'quoted'"
        body = "中文 \" ' $(false)\n".encode()
        body = body + b"x" * (50 * 1024 - len(body) - 2) + b"\n\n"
        self.prompt.write_bytes(body)
        cpath, call, _ = self.start()
        args = json.loads(self.tmux_log.read_text().splitlines()[0])
        script = cpath.parent / "claude.sh"
        prompt = cpath.parent / "prompt.full.md"
        self.assertLess(len(args[-1].encode()), 1024)
        self.assertEqual(shlex.split(args[-1]), ["bash", str(script)])
        self.assertIn(f"cat {shlex.quote(str(prompt))}", script.read_text(encoding="utf-8"))
        self.assertTrue(prompt.read_bytes().endswith(body))

        tmux_bin = shutil.which("tmux")
        if tmux_bin is None:
            self.skipTest("本机未安装 tmux")
        received = self.tmp / "received"
        pending = self.tmp / "received.tmp"
        stub = self.bin / "claude"
        stub.write_text(
            "#!/bin/bash\n"
            f'printf %s "${{@: -1}}" > {shlex.quote(str(pending))} && '
            f"mv {shlex.quote(str(pending))} {shlex.quote(str(received))}\n",
            encoding="utf-8",
        )
        stub.chmod(0o755)
        env = dict(os.environ, TMUX_TMPDIR=str(self.tmp), PATH=f"{self.bin}:{os.environ['PATH']}")
        tmux = [tmux_bin, "-L", f"s2bfix{os.getpid()}", "-f", "/dev/null"]
        try:
            result = subprocess.run([*tmux, *args], env=env, capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)
            deadline = time.monotonic() + 5
            while not received.exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(received.is_file(), "Claude 桩未收到提示词")
            self.assertEqual(received.read_bytes(), prompt.read_bytes())
        finally:
            subprocess.run([*tmux, "kill-session", "-t", f"={call['tmux_session']}"],
                           env=env, capture_output=True, timeout=5)

    def test_launch_refusals(self):
        self.policy_rows["plan"] = ("claude", "opus", "high")
        os.environ["AGENT_CALL_PARENT"] = "codex:outer"
        for args, reason in ((self.args("plan"), "reverse_target"),
                             (self.args("review_plan_cx"), "host_mismatch"),
                             (self.args("explore", "--effort", "medium"), "effort_policy")):
            rc, out = self.cli(*args)
            self.assert_line(out, f"CODEX_CALL=REFUSED reason={reason}", rc, 2)
        self.assertFalse(self.tmux_log.exists())

    def test_first_turn_models_efforts_and_publish_gate(self):
        cpath, call, transcript = self.start()
        begin = self.user(f"AGENT_CALL_ID={call['call_id']}\n任务")
        report = cpath.parent / "report.md"
        for model, effort, verdict in (
            ("claude-haiku-5-5", "high", "PASS"),
            ("claude-sonnet-5-5", "high", "FAIL reason=model"),
            ("claude-haiku-5-5", "xhigh", "FAIL reason=effort"),
            ("claude-haiku-5-5", None, "UNVERIFIED reason=claude_fields"),
        ):
            self.write_log(transcript, begin, self.assistant(model, effort, stop=None), self.assistant())
            rc, out = self.cli("verify", "--call", str(cpath))
            passed = verdict == "PASS"
            self.assert_line(out, rf"CLAUDE_CALL={verdict} .*", rc, int(not passed))
            self.assertEqual(report.exists(), passed)
            self.assertEqual((report if passed else cc.unverified_report(report)).read_text(), "首轮报告")

    def test_first_turn_waits_for_internal_messages_in_underscored_project(self):
        self.work = self.work / "claude_work"
        self.work.mkdir()
        cpath, call, transcript = self.start()
        self.assertTrue(transcript.parent.name.endswith("-claude-work"))
        begin = self.user(f"AGENT_CALL_ID={call['call_id']}", origin={"kind": "human"})
        provisional = self.assistant(text="阶段报告")
        notification = self.user("后台任务已结束", origin={"kind": "task-notification"})
        handback = self.user("子代理交回", origin={"kind": "peer"})
        collect = ("collect", "--call", str(cpath), "--timeout", "0")
        self.write_log(transcript, begin, provisional, notification, handback)
        rc, out = self.cli(*collect)
        self.assert_line(out, rf"CODEX_COLLECT=FAIL reason=timeout call={ID}", rc, 1)

        final = self.assistant(text="P2-DONE 最终报告")
        self.write_log(transcript, begin, provisional, notification, handback, final,
                       {"type": "system", "subtype": "turn_duration"},
                       self.user("追问", origin={"kind": "human"}), self.assistant(text="第二轮"))
        rc, out = self.cli(*collect)
        self.assert_line(out, r"CLAUDE_CALL=PASS .*", rc, 0)
        self.assertEqual((cpath.parent / "report.md").read_text(), "P2-DONE 最终报告")

    def completed_turn_with_notifications(self):
        _, call, transcript = self.start()
        begin = self.user(f"AGENT_CALL_ID={call['call_id']}\n任务", origin={"kind": "human"})
        handback = self.user("Haiku 子代理交回", origin={"kind": "peer"})
        final = self.assistant(text="最终答复")
        duration = {"type": "system", "subtype": "turn_duration"}
        reminder = self.user([
            {"type": "text", "text": "<system-reminder>\ntools-used-before-summary\n</system-reminder>"},
        ])
        notification = self.user("子代理已完成", origin={"kind": "task-notification"})
        rows = (begin, handback, final, duration, reminder, notification, {"type": "data-flow-records"})
        return call, transcript, rows

    def test_turn_result_accepts_notifications_after_turn_duration(self):
        call, transcript, rows = self.completed_turn_with_notifications()
        self.write_log(transcript, *rows)
        self.assertEqual(cc.claude_first_turn(list(rows), call["call_id"]), list(rows[1:]))
        result = cc.claude_turn_result(transcript, call)
        self.assertIsNotNone(result)
        self.assertEqual(result[:3], ("PASS", "", "最终答复"))

    def test_turn_result_waits_for_assistant_after_notification(self):
        call, transcript, rows = self.completed_turn_with_notifications()
        self.write_log(transcript, *rows, self.assistant(text="处理通知中", stop=None))
        self.assertIsNone(cc.claude_turn_result(transcript, call))

    def test_waits_for_tool_and_async_agent_then_checks_workflow(self):
        cpath, call, transcript = self.start()
        begin = self.user(f"AGENT_CALL_ID={call['call_id']}")
        tool = self.assistant(stop="tool_use", blocks=[{"type": "tool_use", "id": "tool", "name": "Agent"}])
        result = self.user([{"type": "tool_result", "tool_use_id": "tool"}],
                           toolUseResult={"status": "async_launched", "agentId": "agent1"})
        collect = ("collect", "--call", str(cpath), "--timeout", "0")
        for rows in ((begin, tool, self.assistant()), (begin, tool, result, self.assistant())):
            self.write_log(transcript, *rows)
            rc, out = self.cli(*collect)
            self.assert_line(out, rf"CODEX_COLLECT=FAIL reason=timeout call={ID}", rc, 1)
        directory = transcript.with_suffix("")
        sub = directory / "subagents" / "agent-agent1.jsonl"
        self.write_log(sub, self.assistant(effort="medium"))
        pending = sub.parent / "agent-pending.meta.json"
        for meta in ({}, {"finished": False}):
            cc.write_json(pending, meta)
            self.write_log(transcript, begin, self.assistant())
            rc, out = self.cli(*collect)
            self.assert_line(out, rf"CODEX_COLLECT=FAIL reason=timeout call={ID}", rc, 1)
        pending.unlink()
        self.write_log(transcript, begin, tool, result, self.assistant())
        cc.write_json(sub.with_suffix(".meta.json"), {"finished": True, "toolUseId": "tool"})
        workflow = directory / "workflows" / "wf_test.json"
        workflow.parent.mkdir()
        cc.write_json(workflow, {"status": "completed", "defaultModel": "claude-sonnet-5-5",
                                 "workflowProgress": [{"type": "workflow_agent", "model": "claude-haiku-5-5"}]})
        rc, out = self.cli(*collect)
        self.assert_line(out, r"CLAUDE_CALL=FAIL reason=subagent_model .* subagents=1 sub_bad=1 workflows=1", rc, 1)
        self.write_log(sub, self.assistant())
        rc, out = self.cli(*collect)
        self.assert_line(out, r"CLAUDE_CALL=PASS .* subagents=1 sub_bad=0 workflows=1", rc, 0)
        cc.write_json(workflow, {"status": "completed",
                                 "workflowProgress": [{"type": "workflow_agent", "model": "claude-sonnet-5-5"}]})
        rc, out = self.cli(*collect)
        self.assert_line(out, r"CLAUDE_CALL=FAIL reason=subagent_model .* subagents=1 sub_bad=0 workflows=1", rc, 1)


class TestClose(Base):
    """close 子命令：经 close 正常关闭的会话不把已保存的 PASS 改写成 exited。"""

    def _tui_pass(self):
        rc, out = self.cli("tui", "--as", "review_plan_cx", "--prompt", str(self.prompt), "--cwd", str(self.work),
                           "--out", str(self.out))
        cpath = self.only_call_json()
        call = cc.read_json(cpath)
        make_rollout(self.day, tid(), [(tid(), "gpt-6.2-sol", "high", "read-only",
                                        f"CODEX_CALL_ID={call['call_id']}\nx", [], "报告")], cwd=str(self.work))
        self.alive.write_text("")  # 会话仍在、退出码未写回
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0", "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_COLLECT=PASS call={ID} thread=\S+ turn=\S+ extra_turns=0", rc, 0)
        return cpath, call

    def test_collect_pass_close_then_verify_still_pass(self):
        cpath, call = self._tui_pass()
        rc, out = self.cli("close", "--call", str(cpath))
        self.assert_line(out, rf"CODEX_CLOSE=PASS call={ID} session=cc-codex-{ID}", rc, 0)
        tm = [json.loads(x) for x in self.tmux_log.read_text().splitlines()]
        self.assertIn(["kill-session", "-t", f"=cc-codex-{call['call_id']}"], tm)
        self.alive.unlink()  # 会话已被关掉
        c = cc.read_json(cpath)
        self.assertTrue(c["closed_by_caller"])
        self.assertTrue(c["closed_at"])
        rc, out = self.cli("verify", "--call", str(cpath), "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=PASS call={ID} role=review .*", rc, 0)
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0", "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_COLLECT=PASS call={ID} thread=\S+ turn=\S+ extra_turns=0", rc, 0)
        self.assertEqual(cc.read_json(cpath)["turns"][0]["verdict"], "PASS")

    def test_killed_without_close_is_exited(self):
        cpath, call = self._tui_pass()
        self.alive.unlink()  # 直接杀会话，没有 close 标记
        rc, out = self.cli("verify", "--call", str(cpath), "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=exited call={ID} role=review", rc, 1)

    def test_close_without_verdict_refused(self):
        rc, out = self.cli("tui", "--as", "review_plan_cx", "--prompt", str(self.prompt), "--cwd", str(self.work),
                           "--out", str(self.out))
        cpath = self.only_call_json()
        rc, out = self.cli("close", "--call", str(cpath))
        self.assert_line(out, r"CODEX_CALL=REFUSED reason=bad_args detail=no_saved_verdict_run_collect_first", rc, 2)
        self.assertNotIn("kill-session", self.tmux_log.read_text())

    def test_close_refused_on_aws_and_non_tui(self):
        rc, out = self.cli("run", "--as", "think", "--prompt", str(self.prompt), "--cwd", str(self.work),
                           "--out", str(self.out), "--subagent-wait", "0")
        cpath = self.only_call_json()
        rc, out = self.cli("close", "--call", str(cpath))
        self.assert_line(out, r"CODEX_CALL=REFUSED reason=role_mode detail=close_only_tui", rc, 2)
        os.environ["AGENTMETARULES_MACHINE"] = "ip-10-242-11-177"
        rc, out = self.cli("close", "--call", str(cpath))
        self.assert_line(out, r"CODEX_CALL=REFUSED reason=aws_host detail=\S+", rc, 2)


class TestBuild(Base):
    """build 角色：G1 起跑前拒绝、G2/G3/G4 快照比对、G5 Auto Mode 与 resume、push 钩子环境注入。"""

    def setUp(self):
        super().setUp()
        for k in list(os.environ):
            if k.startswith("GIT_CONFIG_"):
                del os.environ[k]
        os.environ.update({"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                           "GIT_COMMITTER_EMAIL": "t@t"})
        self.remote = self.tmp / "remote.git"
        self.main = self.tmp / "main"
        self.wt = self.tmp / "wt"
        self.git(self.tmp, "init", "-q", "--bare", str(self.remote))
        self.git(self.tmp, "init", "-q", "-b", "main", str(self.main))
        (self.main / "a.txt").write_text("a\n")
        self.git(self.main, "add", "a.txt")
        self.git(self.main, "commit", "-qm", "init")
        self.git(self.main, "remote", "add", "origin", str(self.remote))
        self.git(self.main, "push", "-q", "origin", "main")
        self.git(self.main, "remote", "set-head", "origin", "main")
        self.git(self.main, "worktree", "add", "-q", "-b", "sub/t", str(self.wt))
        self.envdump = self.tmp / "envdump.txt"

    def git(self, cwd, *a):
        p = subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.strip()

    def build(self, *extra, cwd=None):
        return self.cli("run", "--as", "code", "--prompt", str(self.prompt), "--cwd", str(cwd or self.wt),
                        "--out", str(self.out), "--subagent-wait", "0", *extra)

    def commit_sh(self, subject="sub/t: 改一处"):
        return f"echo x >> f.txt && git add f.txt && git commit -qm '{subject}'"

    def refused(self, detail, **kw):
        rc, out = self.build(**kw)
        self.assert_line(out, rf"CODEX_CALL=REFUSED reason=build_cwd detail={detail}", rc, 2)
        self.assertEqual(self.exec_calls(), [], "拒绝时不得起 codex")
        self.assertFalse(self.out.exists())

    # ---- G1
    def test_refuse_main_checkout(self):
        self.refused("main_checkout", cwd=self.main)

    def test_refuse_not_git(self):
        self.refused("not_git", cwd=self.work)

    def test_refuse_default_branches(self):
        for br in ("master", "dev"):
            wt = self.tmp / f"wt-{br}"
            self.git(self.main, "worktree", "add", "-q", "-b", br, str(wt))
            if br == "dev":
                self.git(self.main, "update-ref", "refs/remotes/origin/dev", "HEAD")
                self.git(self.main, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/dev")
            self.refused(f"default_branch={br}", cwd=wt)

    def test_refuse_detached(self):
        wt = self.tmp / "wt-det"
        self.git(self.main, "worktree", "add", "-q", "--detach", str(wt))
        self.refused("detached", cwd=wt)

    def test_refuse_dirty_unless_declared(self):
        (self.wt / "wip.txt").write_text("w\n")
        self.refused(r"dirty:wip\.txt")
        rc, out = self.build("--allow-dirty", "wip.txt")
        self.assert_line(out, rf"CODEX_CALL=PASS call=build-\d{{10}}-[0-9a-f]{{4}} role=build .*", rc, 0)
        self.assert_line(out, r"BUILD_SCOPE=PASS commits=0 outside=0 leftovers=1 reason=none")

    def test_refuse_order_after_args(self):
        rc, out = self.build("--effort", "low", cwd=self.main)
        self.assert_line(out, r"CODEX_CALL=REFUSED reason=effort_policy", rc, 2)

    # ---- 正常路径、G5 Auto Mode、环境注入
    def test_build_pass_argv_and_env(self):
        os.environ.update({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "user.note", "GIT_CONFIG_VALUE_0": "keep"})
        os.environ["FAKE_CODEX_SHELL"] = (self.commit_sh() + f" && env | grep ^GIT_CONFIG_ | sort > {self.envdump}"
                                          f" ; git push -q origin sub/t 2>/dev/null; echo push_rc=$? >> {self.envdump}")
        rc, out = self.build()
        self.assert_line(out, rf"CODEX_CALL=PASS call={ID} role=build model=gpt-6\.2-sol effort=high "
                              rf"sandbox=workspace-write thread={UUIDR} turn={UUIDR} subagents=0 depth=0 sub_bad=0 "
                              rf"sub_review=none external_tools=none sub_external_tools=none", rc, 0)
        self.assert_line(out, r"BUILD_SCOPE=PASS commits=1 outside=0 leftovers=0 reason=none")
        cpath = self.only_call_json()
        argv = self.exec_calls()[0]
        self.assertEqual(argv[:6], ["exec", "-m", "gpt-6.2-sol", "-c", 'model_reasoning_effort="high"',
                                    "--approve-for-me"])
        self.assertNotIn("-s", argv)
        self.assertFalse(any("approval_policy" in a for a in argv))
        self.assertEqual(argv[argv.index("-C") + 1], str(self.wt))
        dump = self.envdump.read_text().splitlines()
        hooks = str(cpath.parent / "git-hooks")
        self.assertIn("GIT_CONFIG_COUNT=2", dump)
        self.assertIn("GIT_CONFIG_KEY_0=user.note", dump)
        self.assertIn("GIT_CONFIG_VALUE_0=keep", dump)
        self.assertIn("GIT_CONFIG_KEY_1=core.hooksPath", dump)
        self.assertIn(f"GIT_CONFIG_VALUE_1={hooks}", dump)
        self.assertIn("push_rc=1", dump, "pre-push 钩子应拦下 push")
        call_id = cc.read_json(cpath)["call_id"]
        self.assertEqual(self.git(self.wt, "log", "-1", "--format=%ce"), f"codex-build+{call_id}@local")
        self.assertEqual(self.git(self.remote, "for-each-ref", "refs/heads"), self.git(
            self.remote, "for-each-ref", "refs/heads/main"), "远端不应出现 sub/t")
        call = cc.read_json(cpath)
        self.assertEqual(call["turns"][0]["build_scope"]["verdict"], "PASS")
        self.assertEqual(call["turns"][0]["build_scope"]["commits"][0]["subject"], "sub/t: 改一处")
        prompt = (cpath.parent / "prompt.full.md").read_text()
        self.assertIn(f"worktree {self.wt}，分支 sub/t", prompt)
        self.assertNotIn("{", prompt.split("以下是任务。")[0].replace("{SUB", ""))

    def test_push_block_env_appends(self):
        env = cc.push_block_env(Path("/h"), {"GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_1": "x.y"})
        self.assertEqual((env["GIT_CONFIG_COUNT"], env["GIT_CONFIG_KEY_2"], env["GIT_CONFIG_VALUE_2"]),
                         ("3", "core.hooksPath", "/h"))
        self.assertEqual(env["GIT_CONFIG_KEY_1"], "x.y")
        env = cc.push_block_env(Path("/h"), {})
        self.assertEqual((env["GIT_CONFIG_COUNT"], env["GIT_CONFIG_KEY_0"]), ("1", "core.hooksPath"))

    def test_auto_review_guardian_not_a_subagent(self):
        os.environ["FAKE_CODEX_GUARDIAN"] = "1"
        rc, out = self.build()
        self.assert_line(out, rf"CODEX_CALL=PASS call={ID} role=build .* subagents=0 depth=0 sub_bad=0 .*", rc, 0)
        v = cc.read_json(self.only_call_json())["turns"][0]["verify"]
        self.assertEqual(len(v["auto_review_threads"]), 1)

    def test_not_auto_mode_is_approval_fail(self):
        os.environ["FAKE_CODEX_REVIEWER"] = ""
        rc, out = self.build()
        self.assert_line(out, rf"CODEX_CALL=FAIL reason=approval call={ID} role=build .*", rc, 1)

    # ---- G2/G3/G4 快照比对
    def scope(self, sh, line):
        os.environ["FAKE_CODEX_SHELL"] = sh
        rc, out = self.build()
        self.assert_line(out, line, rc, 1)

    def test_main_checkout_changed(self):
        self.scope(f"echo bad > {self.main}/bad.txt",
                   r"BUILD_SCOPE=FAIL commits=0 outside=1 leftovers=0 reason=outside")
        report = self.only_call_json().parent / "report.md"
        self.assertFalse(report.exists())
        self.assertTrue(cc.unverified_report(report).is_file())

    def test_other_branch_changed(self):
        self.scope(self.commit_sh() + " && git branch other && git update-ref refs/heads/main HEAD",
                   r"BUILD_SCOPE=FAIL commits=1 outside=4 leftovers=0 reason=outside")  # main HEAD、主检出 status、main、other

    def test_remote_ref_changed(self):
        self.scope(self.commit_sh() + " && git update-ref refs/remotes/origin/sub/t HEAD",
                   r"BUILD_SCOPE=FAIL commits=1 outside=1 leftovers=0 reason=push")

    def test_non_fast_forward(self):
        self.git(self.wt, "commit", "-q", "--allow-empty", "-m", "sub/t: 起点")
        self.scope("git commit -q --amend --allow-empty -m 'sub/t: 改写'",
                   r"BUILD_SCOPE=FAIL commits=0 outside=0 leftovers=0 reason=history")

    def test_bad_subject(self):
        self.scope(self.commit_sh("fix: 没有前缀"), r"BUILD_SCOPE=FAIL commits=1 outside=0 leftovers=0 reason=subject")

    # ---- G2 按提交者归因（2026-12-11 协调方裁定：并行的其他 build 不算本次越界）
    def other_wt(self):
        wt2 = self.tmp / "wt2"
        self.git(self.main, "worktree", "add", "-q", "-b", "sub/o", str(wt2))
        self.git(self.main, "branch", "side")
        return wt2

    def test_other_branches_committed_by_others_pass(self):
        wt2 = self.other_wt()
        os.environ["FAKE_CODEX_SHELL"] = (
            self.commit_sh() + f" && GIT_COMMITTER_EMAIL=other@x git -C {wt2} commit -q --allow-empty -m 'sub/o: 别人'"
            " && c=$(GIT_COMMITTER_EMAIL=other@x git commit-tree HEAD^{tree} -p side -m m)"
            " && git update-ref refs/heads/side $c")
        rc, out = self.build()
        self.assert_line(out, r"BUILD_SCOPE=PASS commits=1 outside=0 leftovers=0 reason=none", rc, 0)
        d = cc.read_json(self.only_call_json())["turns"][0]["build_scope"]["ref_detail"]
        self.assertEqual(d, {"refs/heads/side": "others_commits=1", "refs/heads/sub/o": "others_commits=1"})

    def test_other_branch_committed_by_this_call_fails(self):
        wt2 = self.other_wt()
        self.scope(f"git -C {wt2} commit -q --allow-empty -m 'sub/o: 本次越界'",
                   r"BUILD_SCOPE=FAIL commits=0 outside=1 leftovers=0 reason=outside")

    def test_deleted_or_rewound_refs(self):
        wt2 = self.other_wt()
        self.git(wt2, "commit", "-q", "--allow-empty", "-m", "sub/o: 先有一个")
        # 回退其他 worktree 检出的分支不算；删除没人检出的分支算
        os.environ["FAKE_CODEX_SHELL"] = "git update-ref refs/heads/sub/o refs/heads/sub/o~1"
        rc, out = self.build()
        self.assert_line(out, r"BUILD_SCOPE=PASS commits=0 outside=0 leftovers=0 reason=none", rc, 0)
        shutil.rmtree(self.out)
        os.environ["FAKE_CODEX_SHELL"] = "git branch -q -D side"
        rc, out = self.build()
        self.assert_line(out, r"BUILD_SCOPE=FAIL commits=0 outside=1 leftovers=0 reason=outside", rc, 1)
        self.assertEqual(cc.read_json(self.only_call_json())["turns"][0]["build_scope"]["ref_detail"],
                         {"refs/heads/side": "deleted"})

    def test_foreign_commit_on_build_branch_listed(self):
        os.environ["FAKE_CODEX_SHELL"] = (self.commit_sh() + " && echo y >> f.txt && git add f.txt && "
                                          "GIT_COMMITTER_EMAIL=other@x git commit -qm 'sub/t: 别人的'")
        rc, out = self.build()
        self.assert_line(out, r"BUILD_SCOPE=PASS commits=2 outside=0 leftovers=0 reason=none", rc, 0)
        sc = cc.read_json(self.only_call_json())["turns"][0]["build_scope"]
        self.assertEqual([c["subject"] for c in sc["foreign_commits"]], ["sub/t: 别人的"])

    def test_leftovers_listed_not_failed(self):
        os.environ["FAKE_CODEX_SHELL"] = self.commit_sh() + " && echo t > tmp.txt"
        rc, out = self.build()
        self.assert_line(out, r"BUILD_SCOPE=PASS commits=1 outside=0 leftovers=1 reason=none", rc, 0)
        self.assertEqual(cc.read_json(self.only_call_json())["turns"][0]["build_scope"]["leftovers"], ["tmp.txt"])

    def test_verify_reports_stored_scope_after_merge(self):
        os.environ["FAKE_CODEX_SHELL"] = self.commit_sh()
        self.build()
        cpath = self.only_call_json()
        self.git(self.main, "merge", "-q", "--no-ff", "-m", "merge", "sub/t")  # 主会话合并后再核验
        rc, out = self.cli("verify", "--call", str(cpath), "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=PASS call={ID} role=build .*", rc, 0)
        self.assert_line(out, r"BUILD_SCOPE=PASS commits=1 outside=0 leftovers=0 reason=none")

    # ---- resume（G5）
    def test_resume_build(self):
        os.environ["FAKE_CODEX_SHELL"] = self.commit_sh()
        rc, out = self.build()
        self.assertEqual(rc, 0, out)
        cpath = self.only_call_json()
        os.environ["FAKE_CODEX_RESUME_SHELL"] = self.commit_sh("sub/t: 按审查续改")
        rc, out = self.cli("resume", "--call", str(cpath), "--prompt", str(self.prompt), "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=PASS call={ID}\.r1 role=build model=gpt-6\.2-sol effort=high "
                              rf"sandbox=workspace-write .*", rc, 0)
        self.assert_line(out, r"BUILD_SCOPE=PASS commits=1 outside=0 leftovers=0 reason=none")
        call = cc.read_json(cpath)
        argv = self.exec_calls()[-1]
        self.assertEqual(argv[:6], ["exec", "--approve-for-me", "-C", str(self.wt), "resume",
                                    call["turns"][0]["thread_id"]])
        self.assertNotIn("--output-schema", argv)
        self.assertEqual(call["turns"][1]["build_scope"]["commits"][0]["subject"], "sub/t: 按审查续改")
        rc, out = self.cli("verify", "--call", str(cpath), "--turn", "1", "--subagent-wait", "0")
        self.assert_line(out, r"BUILD_SCOPE=PASS commits=1 outside=0 leftovers=0 reason=none", rc, 0)

    def test_resume_keeps_first_round_bad_subject(self):
        os.environ["FAKE_CODEX_SHELL"] = self.commit_sh("fix: 第一轮没有前缀")
        rc, out = self.build()
        self.assert_line(out, r"BUILD_SCOPE=FAIL commits=1 outside=0 leftovers=0 reason=subject", rc, 1)
        cpath = self.only_call_json()
        os.environ["FAKE_CODEX_RESUME_SHELL"] = self.commit_sh("sub/t: 第二轮正常")
        rc, out = self.cli("resume", "--call", str(cpath), "--prompt", str(self.prompt), "--subagent-wait", "0")
        # 越界检查按本轮快照，分支历史验收从首次 build 的起点算：第一轮的坏提交仍判 subject
        self.assert_line(out, r"BUILD_SCOPE=FAIL commits=1 outside=0 leftovers=0 reason=subject", rc, 1)
        call = cc.read_json(cpath)
        self.assertEqual(call["turns"][1]["build_scope"]["origin"], call["build"]["origin"])
        self.assertNotEqual(call["turns"][1]["build_scope"]["start"], call["build"]["origin"])

    def test_resume_after_main_merge_fast_forward_passes(self):
        os.environ["FAKE_CODEX_SHELL"] = self.commit_sh()
        rc, out = self.build()
        self.assert_line(out, r"BUILD_SCOPE=PASS commits=1 outside=0 leftovers=0 reason=none", rc, 0)
        cpath = self.only_call_json()
        self.git(self.main, "merge", "-q", "--no-ff", "-m", "合并 sub/t（主会话，无 sub/ 前缀）", "sub/t")
        self.git(self.wt, "merge", "-q", "--ff-only", "main")
        os.environ["FAKE_CODEX_RESUME_SHELL"] = self.commit_sh("sub/t: 合并后续改")
        rc, out = self.cli("resume", "--call", str(cpath), "--prompt", str(self.prompt), "--subagent-wait", "0")
        self.assert_line(out, r"BUILD_SCOPE=PASS commits=1 outside=0 leftovers=0 reason=none", rc, 0)

    def test_detach_scope_stored_at_exit(self):
        os.environ["FAKE_CODEX_SHELL"] = self.commit_sh() + " && git update-ref refs/remotes/origin/sub/t HEAD"
        rc, out = self.cli("run", "--as", "code", "--prompt", str(self.prompt), "--cwd", str(self.wt),
                           "--out", str(self.out), "--detach")
        cpath = self.only_call_json()
        self.run_script(cpath.parent / "run.sh")
        scope = cc.read_json(cpath)["turns"][0].get("build_scope")
        self.assertIsNotNone(scope, "后台进程退出时就应存下判定")
        self.assertEqual(scope["line"], "BUILD_SCOPE=FAIL commits=1 outside=1 leftovers=0 reason=push")
        self.git(self.main, "update-ref", "-d", "refs/remotes/origin/sub/t")  # 模拟主会话随后 fetch --prune
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "5", "--subagent-wait", "0")
        self.assert_line(out, r"BUILD_SCOPE=FAIL commits=1 outside=1 leftovers=0 reason=push", rc, 1)

    def test_resume_build_mode_or_cwd_changed(self):
        self.build()
        cpath = self.only_call_json()
        os.environ["FAKE_CODEX_RESUME_REVIEWER"] = ""
        rc, out = self.cli("resume", "--call", str(cpath), "--prompt", str(self.prompt))
        self.assert_line(out, rf"RESUME=UNSUPPORTED reason=mode call={ID}\.r1 approval=on-request reviewer=None", rc, 1)
        del os.environ["FAKE_CODEX_RESUME_REVIEWER"]
        os.environ["FAKE_CODEX_RESUME_CWD"] = str(self.tmp)
        rc, out = self.cli("resume", "--call", str(cpath), "--prompt", str(self.prompt))
        self.assert_line(out, rf"RESUME=UNSUPPORTED reason=cwd call={ID}\.r2", rc, 1)

    def test_resume_build_rechecks_cwd(self):
        self.build()
        cpath = self.only_call_json()
        (self.wt / "wip.txt").write_text("w\n")
        n = len(self.exec_calls())
        rc, out = self.cli("resume", "--call", str(cpath), "--prompt", str(self.prompt))
        self.assert_line(out, r"CODEX_CALL=REFUSED reason=build_cwd detail=dirty:wip\.txt", rc, 2)
        self.assertEqual(len(self.exec_calls()), n)

    # ---- 交互界面（2026-12-17）
    def test_tui_build_env_and_collect(self):
        del os.environ["CODEX_CALL_ALLOW_NONINTERACTIVE"]
        os.environ["FAKE_CODEX_SHELL"] = self.commit_sh() + f" && env | grep ^GIT_CONFIG_ | sort > {self.envdump}"
        rc, out = self.cli("tui", "--as", "code", "--prompt", str(self.prompt), "--cwd", str(self.wt),
                           "--out", str(self.out))
        self.assert_line(out, rf"CODEX_CALL=STARTED call={ID} role=build mode=tui session=cc-codex-{ID} call_json=.+",
                         rc, 0)
        cpath = self.only_call_json()
        sh = (cpath.parent / "tui.sh").read_text()
        self.assertIn("--approve-for-me", sh)
        self.assertNotIn("approval_policy=", sh)
        self.assertIn("GIT_COMMITTER_EMAIL=", sh)
        self.alive.write_text("")
        self.assertEqual(self.run_script(cpath.parent / "tui.sh"), 0)
        dump = self.envdump.read_text().splitlines()
        self.assertIn("GIT_CONFIG_KEY_0=core.hooksPath", dump)
        self.assertIn(f"GIT_CONFIG_VALUE_0={cpath.parent / 'git-hooks'}", dump)
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "5", "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=PASS call={ID} role=build .*", rc, 0)
        self.assert_line(out, r"BUILD_SCOPE=PASS commits=1 outside=0 leftovers=0 reason=none")

    # ---- --detach
    def test_detach_build_env_and_collect(self):
        os.environ["FAKE_CODEX_SHELL"] = self.commit_sh() + f" && env | grep ^GIT_CONFIG_ | sort > {self.envdump}"
        rc, out = self.cli("run", "--as", "code", "--prompt", str(self.prompt), "--cwd", str(self.wt),
                           "--out", str(self.out), "--detach")
        self.assertEqual(rc, 0, out)
        cpath = self.only_call_json()
        rc, out = self.cli("verify", "--call", str(cpath), "--subagent-wait", "0")
        self.assert_line(out, r"BUILD_SCOPE=FAIL commits=0 outside=0 leftovers=0 reason=running")
        self.assertNotIn("build_scope", cc.read_json(cpath)["turns"][0])
        os.environ.update({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "user.note", "GIT_CONFIG_VALUE_0": "keep"})
        self.assertEqual(self.run_script(cpath.parent / "run.sh"), 0)
        report = cpath.parent / "report.md"
        self.assertFalse(report.exists())
        self.assertTrue(cc.unverified_report(report).exists())
        dump = self.envdump.read_text().splitlines()
        self.assertIn("GIT_CONFIG_COUNT=2", dump)
        self.assertIn("GIT_CONFIG_KEY_1=core.hooksPath", dump)
        self.assertIn(f"GIT_CONFIG_VALUE_1={cpath.parent / 'git-hooks'}", dump)
        self.assertIn("--approve-for-me", self.exec_calls()[0])
        self.assertIn("GIT_COMMITTER_EMAIL=", (cpath.parent / "run.sh").read_text())
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "5", "--subagent-wait", "0")
        self.assert_line(out, rf"CODEX_CALL=PASS call={ID} role=build .*", rc, 0)
        self.assert_line(out, r"BUILD_SCOPE=PASS commits=1 outside=0 leftovers=0 reason=none")
        self.assertTrue(report.exists())


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    n = result.testsRun
    if result.wasSuccessful():
        print(f"CODEX_CALL_TESTS=PASS n={n}")
        sys.exit(0)
    print(f"CODEX_CALL_TESTS=FAIL n={n} failures={len(result.failures)} errors={len(result.errors)}")
    sys.exit(1)
