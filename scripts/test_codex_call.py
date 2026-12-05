#!/usr/bin/env python3
"""codex_call.py 的单测（只用 unittest，不起真实 codex 与 tmux）。

运行：``uv run --no-project python scripts/test_codex_call.py``，末行打印
``CODEX_CALL_TESTS=PASS n=<用例数>`` 或 ``CODEX_CALL_TESTS=FAIL ...``。

真实 codex 与 tmux 分别由临时目录里的假可执行文件替代（环境变量 CODEX_CALL_CODEX_BIN、CODEX_CALL_TMUX_BIN）：
假 codex 按参数写出与真实格式相同的会话记录（session_meta／turn_context／task_started／task_complete），
假 tmux 的 new-session 同步执行传入的命令，has-session 按环境变量回答存活与否。
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import codex_call as cc  # noqa: E402

SAMPLES = HERE / "testdata" / "codex_rollouts"

# 样本里的 thread / turn
SOL2_THREAD = "01a24837-f8d8-7081-81bc-289f27808330"
SOL2_TURN1 = "01a24837-fc51-7ea2-8374-7ae1749a7e02"
SOL2_TURN2 = "01a24839-867c-78e2-9da4-15c018e0a1af"
PARENT_THREAD = "01a24837-f8d8-70b1-a74d-20864c5e960d"
PARENT_TURN = "01a24837-fc9f-7060-a3a7-666274a94437"
LUNA_THREAD = "01a24837-f8d7-7040-993c-65e67796853d"
LUNA_TURN = "01a24837-fbce-7651-976b-346fdaf05dc1"
TUI_THREAD = "01a24855-56f9-74e1-b012-b0650b984e09"
TUI_TURN = "01a24855-572d-7e10-9dd9-3620d6e8de07"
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
import json, os, sys, time, uuid
args = sys.argv[1:]
log = os.environ.get("FAKE_CODEX_LOG")
if log:
    with open(log, "a") as f:
        f.write(json.dumps(args) + "\n")
if args[:1] == ["--version"]:
    print("codex-cli 9.9.9-fake"); sys.exit(0)
if args[:2] == ["debug", "models"]:
    sys.stdout.write(open(os.environ["FAKE_CODEX_CATALOG"]).read()); sys.exit(0)

def opt(name, default=None):
    if name in args:
        return args[args.index(name) + 1]
    return default

cfg = {}
for i, a in enumerate(args):
    if a == "-c":
        k, v = args[i + 1].split("=", 1)
        cfg[k] = v.strip('"')
model = opt("-m")
interactive = "exec" not in args
resume = (not interactive) and len(args) > 1 and args[1] == "resume"
unavail = [x for x in os.environ.get("FAKE_CODEX_UNAVAILABLE", "").split(",") if x]
if model in unavail:
    sys.stderr.write("Error: model %s not found\n" % model); sys.exit(1)
if interactive:
    prompt = args[-1]
else:
    prompt = sys.stdin.read()
root = os.environ["FAKE_CODEX_SESSIONS"]
day = os.path.join(root, "2026", "12", "05")
os.makedirs(day, exist_ok=True)
ts = "2026-12-05T22:00:00.000Z"
if resume:
    tid = args[2]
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
report = os.environ.get("FAKE_CODEX_REPORT", json.dumps({"verdict": "PASS", "findings": []}))

def turn(text, msg):
    t = str(uuid.uuid4())
    meta = {"turn_id": t}
    return [
        {"timestamp": ts, "type": "event_msg", "payload": {"type": "task_started", "turn_id": t}},
        {"timestamp": ts, "type": "response_item", "payload": {"type": "message", "role": "user",
         "content": [{"type": "input_text", "text": text}], "internal_chat_message_metadata_passthrough": meta}},
        {"timestamp": ts, "type": "turn_context", "payload": {"turn_id": t, "model": os.environ.get("FAKE_CODEX_ACTUAL_MODEL") or model,
         "effort": effort, "sandbox_policy": {"type": sandbox}, "approval_policy": cfg.get("approval_policy", "on-request"), "cwd": cwd}},
        {"timestamp": ts, "type": "event_msg", "payload": {"type": "task_complete", "turn_id": t, "last_agent_message": msg}},
    ]
recs += turn(prompt, report)
for i in range(int(os.environ.get("FAKE_CODEX_EXTRA_TURNS", "0"))):
    recs += turn("追加一句 %d" % i, "追加回答 %d" % i)
with open(path, "a") as f:
    for r in recs:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
if not interactive:
    print(json.dumps({"type": "thread.started", "thread_id": tid}))
    print(json.dumps({"type": "turn.completed"}))
    out = opt("-o")
    if out:
        open(out, "w").write(report)
sys.exit(int(os.environ.get("FAKE_CODEX_EXIT", "0")))
'''

FAKE_TMUX = r'''
import json, os, subprocess, sys
args = sys.argv[1:]
log = os.environ.get("FAKE_TMUX_LOG")
if log:
    with open(log, "a") as f:
        f.write(json.dumps(args) + "\n")
if args[:1] == ["new-session"]:
    if os.environ.get("FAKE_TMUX_RUN", "1") == "1":
        subprocess.run(args[-1], shell=True)
    sys.exit(0)
if args[:1] == ["has-session"]:
    sys.exit(0 if os.environ.get("FAKE_TMUX_ALIVE") == "1" else 1)
sys.exit(0)
'''


def ev(t, payload, ts="2026-12-05T21:00:00.000Z"):
    return {"timestamp": ts, "type": t, "payload": payload}


def make_rollout(dirpath: Path, thread: str, turns, parent=None, agent=None, cwd="/w",
                 ts="2026-12-05T21:00:00.000Z", name_ts="2026-12-05T21-00-00"):
    """造一份会话记录。turns: [(turn_id, model, effort, sandbox, user_text, tool_calls, final)]"""
    meta = {"id": thread, "timestamp": ts, "cwd": cwd, "source": "exec"}
    if parent:
        meta["parent_thread_id"] = parent
        meta["source"] = {"subagent": {"thread_spawn": {"parent_thread_id": parent, "depth": 1,
                                                        "agent_path": f"/root/{agent}"}}}
    recs = [ev("session_meta", meta, ts)]
    for (tid, model, effort, sandbox, text, tools, final) in turns:
        m = {"turn_id": tid}
        recs.append(ev("event_msg", {"type": "task_started", "turn_id": tid}, ts))
        recs.append(ev("response_item", {"type": "message", "role": "user",
                                         "content": [{"type": "input_text", "text": text}],
                                         "internal_chat_message_metadata_passthrough": m}, ts))
        recs.append(ev("turn_context", {"turn_id": tid, "model": model, "effort": effort,
                                        "sandbox_policy": {"type": sandbox}, "approval_policy": "never", "cwd": cwd}, ts))
        for tc in tools:
            tc = dict(tc)
            tc["internal_chat_message_metadata_passthrough"] = m
            recs.append(ev("response_item", tc, ts))
        if final is not None:
            recs.append(ev("event_msg", {"type": "task_complete", "turn_id": tid, "last_agent_message": final}, ts))
    dirpath.mkdir(parents=True, exist_ok=True)
    p = dirpath / f"rollout-{name_ts}-{thread}.jsonl"
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
    return p


def spawn(task, model="gpt-6-luna", effort="high", fork="none"):
    a = {"task_name": task, "model": model, "reasoning_effort": effort, "message": "x"}
    if fork is not None:
        a["fork_turns"] = fork
    return {"type": "function_call", "name": "spawn_agent", "namespace": "collaboration", "arguments": json.dumps(a)}


def tid():
    return str(uuid.uuid4())


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cct-"))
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
        (self.tmp / "sync-targets.json").write_text(json.dumps({"machines": {
            "_comment": "x", "ip-10-242-11-177": {"env": "aws"}, "Some-Other-Host": {}}}))
        self.codex_log = self.tmp / "codex.log"
        self.tmux_log = self.tmp / "tmux.log"
        self.env_backup = dict(os.environ)
        for k in list(os.environ):
            if k.startswith("FAKE_") or k == "AGENTMETARULES_MACHINE":
                del os.environ[k]
        os.environ.update({
            "CODEX_CALL_CODEX_BIN": str(self.bin / "codex"),
            "CODEX_CALL_TMUX_BIN": str(self.bin / "tmux"),
            "CODEX_CALL_SYNC_TARGETS": str(self.tmp / "sync-targets.json"),
            "CODEX_CALL_SESSIONS_ROOT": str(self.root),
            "CODEX_CALL_POLL": "0.01",
            "FAKE_CODEX_LOG": str(self.codex_log),
            "FAKE_TMUX_LOG": str(self.tmux_log),
            "FAKE_CODEX_CATALOG": str(self.tmp / "catalog.json"),
            "FAKE_CODEX_SESSIONS": str(self.root),
        })
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.out = self.tmp / "out"
        self.prompt = self.tmp / "prompt.md"
        self.prompt.write_text("请审查。\n", encoding="utf-8")

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env_backup)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def stage(self, sample, thread, name_ts="2026-12-05T21-59-18"):
        dst = self.day / f"rollout-{name_ts}-{thread}.jsonl"
        shutil.copy(SAMPLES / sample, dst)
        return dst

    def cli(self, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cc.main(list(argv))
        return rc, buf.getvalue()

    def codex_calls(self):
        if not self.codex_log.exists():
            return []
        return [json.loads(x) for x in self.codex_log.read_text().splitlines() if x.strip()]

    def exec_calls(self):
        return [a for a in self.codex_calls() if a[:2] != ["debug", "models"] and a[:1] != ["--version"]]

    def only_call_json(self):
        hits = list(self.out.glob("*/call.json"))
        self.assertEqual(len(hits), 1, hits)
        return hits[0]


class TestSelection(Base):
    def test_family_selection(self):
        self.assertEqual(cc.select_family(CATALOG, "sol"), ["gpt-6.2-sol", "gpt-6.1-sol", "gpt-6-sol"])
        self.assertEqual(cc.select_family(CATALOG, "astra"), ["gpt-6.2-astra", "gpt-6-astra"])
        self.assertEqual(cc.select_family(CATALOG, "luna"), ["gpt-6-luna"])  # gpt-5.6-luna 与隐藏的 gpt-7-luna 不选

    def test_top_level_list_catalog(self):
        self.assertEqual(cc.select_family(CATALOG["models"], "astra")[0], "gpt-6.2-astra")

    def test_models_command(self):
        rc, out = self.cli("models")
        self.assertEqual(rc, 0)
        self.assertIn("CODEX_MODELS=PASS sol=gpt-6.2-sol astra=gpt-6.2-astra luna=gpt-6-luna cli=9.9.9-fake", out)

    def test_models_catalog_unreadable(self):
        (self.tmp / "catalog.json").write_text("not json")
        rc, out = self.cli("models")
        self.assertNotEqual(rc, 0)
        self.assertIn("CODEX_MODELS=FAIL", out)


class TestRefused(Base):
    def refused(self, reason, *argv):
        rc, out = self.cli(*argv)
        self.assertIn(f"CODEX_CALL=REFUSED reason={reason}", out)
        self.assertEqual(rc, 2)
        self.assertEqual(self.codex_calls(), [], "拒绝时不得起任何 codex 进程")
        self.assertFalse(self.tmux_log.exists(), "拒绝时不得起 tmux")
        self.assertFalse(self.out.exists())

    def base(self, sub="run", role="review"):
        return [sub, "--role", role, "--prompt", str(self.prompt), "--cwd", str(self.work), "--out", str(self.out)]

    def test_effort_below_medium(self):
        self.refused("effort_below_medium", *self.base(), "--effort", "low")

    def test_luna_effort(self):
        self.refused("luna_effort", *self.base(role="explore"), "--effort", "medium")

    def test_model_not_in_family(self):
        self.refused("model_not_in_family", *self.base(), "--model", "gpt-6.2-astra")
        self.refused("model_not_in_family", *self.base(), "--model", "gpt-5.6-sol")

    def test_role_mode(self):
        self.refused("role_mode", *self.base(role="chat"))
        self.refused("role_mode", *self.base(sub="tui", role="explore"))
        self.refused("role_mode", *self.base(role="nosuch"))

    def test_aws_host(self):
        os.environ["AGENTMETARULES_MACHINE"] = "ip-10-242-11-177"
        self.refused("aws_host", *self.base(), "--effort", "low")  # aws 判定排在最前

    def test_order_role_before_effort(self):
        self.refused("role_mode", *self.base(role="chat"), "--effort", "low")


class TestBinding(Base):
    def test_bind_thread_and_turn_from_sample(self):
        p = self.stage("tui_nonce_review.jsonl", TUI_THREAD)
        self.assertEqual(cc.find_rollout(self.root, TUI_THREAD), p)
        hits = cc.find_by_call_id(self.root, TUI_CALL_ID, None)
        self.assertEqual(hits, [(p, TUI_TURN)])
        self.assertEqual(cc.Rollout(p).thread_id, TUI_THREAD)
        # 前缀不同的编号不得误配
        self.assertEqual(cc.find_by_call_id(self.root, TUI_CALL_ID[:-1], None), [])

    def test_call_id_prefix_not_matching_resume_round(self):
        t1, t2 = tid(), tid()
        make_rollout(self.day, tid(), [
            (t1, "gpt-6.2-sol", "high", "read-only", "CODEX_CALL_ID=review-1-abcd\n正文", [], "a"),
            (t2, "gpt-6.2-sol", "high", "read-only", "CODEX_CALL_ID=review-1-abcd.r1\n正文", [], "b"),
        ])
        hits = cc.find_by_call_id(self.root, "review-1-abcd", None)
        self.assertEqual([h[1] for h in hits], [t1])

    def test_same_dir_same_second_unique_binding(self):
        # 同一目录、同一启动秒的三份记录，只能靠调用编号区分
        ids = ["explore-1205180000-0001", "explore-1205180000-0002", "explore-1205180000-0003"]
        turns = {}
        for i in ids:
            t = tid()
            turns[i] = t
            make_rollout(self.day, tid(), [(t, "gpt-6-luna", "high", "read-only", f"CODEX_CALL_ID={i}\nx", [], "ok")],
                         cwd="/same")
        for i in ids:
            hits = cc.find_by_call_id(self.root, i, None)
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0][1], turns[i])

    def test_collect_missing_and_ambiguous(self):
        cid = "review-1205180000-beef"
        cpath = self._fake_tui_call(cid)
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assertIn("CODEX_COLLECT=UNVERIFIED reason=no_match", out)
        for _ in range(2):
            make_rollout(self.day, tid(), [(tid(), "gpt-6.2-sol", "high", "read-only", f"CODEX_CALL_ID={cid}\nx", [], "r")])
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assertIn("CODEX_COLLECT=UNVERIFIED reason=ambiguous", out)
        self.assertNotEqual(rc, 0)

    def test_collect_ignores_subagent_records(self):
        cid = "review-1205180000-cafe"
        cpath = self._fake_tui_call(cid)
        parent, t = tid(), tid()
        make_rollout(self.day, parent, [(t, "gpt-6.2-sol", "high", "read-only", f"CODEX_CALL_ID={cid}\nx", [], "r")])
        # 子会话里转述了同一编号，不算
        make_rollout(self.day, tid(), [(tid(), "gpt-6-luna", "high", "read-only", f"CODEX_CALL_ID={cid}\n转述", [], "s")],
                     parent=parent, agent="a")
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assertIn(f"CODEX_COLLECT=PASS call={cid} thread={parent} turn={t} extra_turns=0", out)

    def _fake_tui_call(self, cid):
        d = self.out / cid
        d.mkdir(parents=True)
        call = {"call_id": cid, "role": "review", "mode": "tui", "model": "gpt-6.2-sol", "effort": "high",
                "sandbox": "read-only", "approval": "never", "sessions_root": str(self.root),
                "started_at": 0, "tmux_session": f"cc-codex-{cid}", "schema": None,
                "turns": [{"call_id": cid, "model": "gpt-6.2-sol", "effort": "high", "sandbox": "read-only",
                           "approval": "never", "report": "report.md", "exit_code": None}]}
        cc.write_json(d / "call.json", call)
        return d / "call.json"


class TestVerify(Base):
    def test_per_turn_effort(self):
        self.stage("two_turn_sol.jsonl", SOL2_THREAD)
        r1 = cc.verify_turn(self.root, SOL2_THREAD, SOL2_TURN1, "gpt-6.2-sol", "medium", "read-only")
        self.assertEqual(r1["verdict"], "PASS", r1)
        self.assertEqual(r1["fields"]["effort"], "medium")
        r2 = cc.verify_turn(self.root, SOL2_THREAD, SOL2_TURN2, "gpt-6.2-sol", "high", "read-only")
        self.assertEqual(r2["verdict"], "PASS", r2)
        self.assertEqual(r2["fields"]["effort"], "high")
        # 首轮只有 medium：请求 high 即 FAIL reason=effort
        r3 = cc.verify_turn(self.root, SOL2_THREAD, SOL2_TURN1, "gpt-6.2-sol", "high")
        self.assertEqual((r3["verdict"], r3["reason"]), ("FAIL", "effort"))
        # 审批不符（样本是 on-request）
        r4 = cc.verify_turn(self.root, SOL2_THREAD, SOL2_TURN1, "gpt-6.2-sol", "medium", "read-only", "never")
        self.assertEqual((r4["verdict"], r4["reason"]), ("FAIL", "approval"))

    def test_verify_cli_second_form(self):
        self.stage("two_turn_sol.jsonl", SOL2_THREAD)
        rc, out = self.cli("verify", "--rollout-dir", str(self.root), "--thread", SOL2_THREAD, "--turn", SOL2_TURN2,
                           "--expect-model", "gpt-6.2-sol", "--expect-effort", "high", "--expect-sandbox", "read-only")
        self.assertEqual(rc, 0)
        self.assertIn(f"CODEX_CALL=PASS call=- role=- model=gpt-6.2-sol effort=high sandbox=read-only "
                      f"thread={SOL2_THREAD} turn={SOL2_TURN2} subagents=0 depth=0 sub_bad=0", out)

    def test_model_mismatch(self):
        self.stage("luna_single.jsonl", LUNA_THREAD)
        r = cc.verify_turn(self.root, LUNA_THREAD, LUNA_TURN, "gpt-6.2-sol", "high")
        self.assertEqual((r["verdict"], r["reason"]), ("FAIL", "model"))
        r = cc.verify_turn(self.root, LUNA_THREAD, LUNA_TURN, "gpt-6-luna", "high", "read-only")
        self.assertEqual(r["verdict"], "PASS")

    def test_missing_rollout_or_turn(self):
        self.assertEqual(cc.verify_turn(self.root, tid(), tid(), "m", "high")["reason"], "no_rollout")
        self.stage("luna_single.jsonl", LUNA_THREAD)
        self.assertEqual(cc.verify_turn(self.root, LUNA_THREAD, tid(), "m", "high")["verdict"], "UNVERIFIED")

    def test_sample_two_luna_children(self):
        self.stage("parent_two_luna.jsonl", PARENT_THREAD)
        self.stage("parent_two_luna.child_a.jsonl", "01a24838-164b-79b2-9aa0-312df1fa4d12", "2026-12-05T21-59-25")
        self.stage("parent_two_luna.child_b.jsonl", "01a24838-2501-76d0-b57e-bd44e3ef2564", "2026-12-05T21-59-28")
        r = cc.verify_turn(self.root, PARENT_THREAD, PARENT_TURN, "gpt-6.2-sol", "medium", "read-only")
        self.assertEqual(r["verdict"], "PASS", r)
        self.assertEqual((r["fields"]["subagents"], r["fields"]["depth"], r["fields"]["sub_bad"]), (2, 1, 0))
        self.assertEqual(r["fields"]["sub_review"], "none")

    def test_sample_child_missing_is_unverified(self):
        self.stage("parent_two_luna.jsonl", PARENT_THREAD)
        r = cc.verify_turn(self.root, PARENT_THREAD, PARENT_TURN, "gpt-6.2-sol", "medium")
        self.assertEqual((r["verdict"], r["reason"]), ("UNVERIFIED", "subagent_missing"))

    def _tree(self, child_model="gpt-6-luna", child_effort="high", grand=True, child_tools=(), fork="none",
              parent_sandbox="read-only"):
        p, pt, c, ct, g, gt = tid(), tid(), tid(), tid(), tid(), tid()
        make_rollout(self.day, p, [(pt, "gpt-6.2-sol", "high", parent_sandbox, "CODEX_CALL_ID=x\n任务",
                                    [spawn("lvl1", fork=fork)], "done")])
        tools = list(child_tools) + ([spawn("lvl2")] if grand else [])
        make_rollout(self.day, c, [(ct, child_model, child_effort, parent_sandbox, "子任务", tools, "c")],
                     parent=p, agent="lvl1")
        if grand:
            make_rollout(self.day, g, [(gt, "gpt-6-luna", "high", parent_sandbox, "孙任务",
                                        [{"type": "custom_tool_call", "name": "exec", "namespace": None,
                                          "input": "tools.exec_command({cmd:'ls'})"}], "g")],
                         parent=c, agent="lvl2")
        return p, pt

    def test_two_level_luna_pass(self):
        p, pt = self._tree()
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high", "read-only", "never")
        self.assertEqual(r["verdict"], "PASS", r)
        self.assertEqual((r["fields"]["subagents"], r["fields"]["depth"], r["fields"]["sub_bad"]), (2, 2, 0))

    def test_non_luna_child_is_subagent_model(self):
        p, pt = self._tree(child_model="gpt-6.2-sol", grand=False)
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high")
        self.assertEqual((r["verdict"], r["reason"]), ("FAIL", "subagent_model"))
        self.assertEqual(r["fields"]["sub_bad"], 1)

    def test_luna_medium_child_is_subagent_model(self):
        p, pt = self._tree(child_effort="medium", grand=False)
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high")
        self.assertEqual((r["verdict"], r["reason"]), ("FAIL", "subagent_model"))

    def test_fork_turns_not_none_is_subagent_model(self):
        p, pt = self._tree(fork="all", grand=False)
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high")
        self.assertEqual((r["verdict"], r["reason"]), ("FAIL", "subagent_model"))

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

    def test_external_tools_and_sub_review(self):
        p, pt = self._tree(grand=False, parent_sandbox="workspace-write", child_tools=[
            {"type": "function_call", "name": "mcp__browser__screenshot", "namespace": None, "arguments": "{}"}])
        r = cc.verify_turn(self.root, p, pt, "gpt-6.2-sol", "high", "workspace-write")
        self.assertEqual(r["verdict"], "PASS", r)
        self.assertEqual(r["fields"]["sub_external_tools"], "mcp__browser__screenshot")
        self.assertEqual(r["fields"]["sub_review"], "needed")
        self.assertEqual(r["fields"]["external_tools"], "none")

    def test_schema_validator(self):
        schema = json.loads((HERE.parent / "templates" / "codex_review_schema.json").read_text())
        ok = {"verdict": "FAIL", "findings": [{"file": "a", "anchor": "b", "quote": "c", "reason": "d",
                                              "severity": "major", "suggestion": "e"}]}
        self.assertEqual(cc.validate_schema(ok, schema), [])
        bad = {"verdict": "MAYBE", "findings": [{"file": "a"}], "extra": 1}
        errs = cc.validate_schema(bad, schema)
        self.assertTrue(any("extra" in e for e in errs))
        self.assertTrue(any("severity" in e for e in errs))
        self.assertTrue(any("取值" in e for e in errs))


class TestRunEndToEnd(Base):
    def run_args(self, role="review", *extra):
        return ["run", "--role", role, "--prompt", str(self.prompt), "--cwd", str(self.work), "--out", str(self.out),
                *extra]

    def test_run_review_pass(self):
        rc, out = self.cli(*self.run_args("review", "--effort", "medium"))
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, r"CODEX_CALL=PASS call=review-\d{10}-[0-9a-f]{4} role=review model=gpt-6\.2-sol "
                              r"effort=medium sandbox=read-only thread=\S+ turn=\S+ subagents=0 depth=0 sub_bad=0 "
                              r"sub_review=none external_tools=none sub_external_tools=none")
        argv = self.exec_calls()[0]
        self.assertIn('model_reasoning_effort="medium"', argv)
        self.assertIn('approval_policy="never"', argv)
        self.assertIn("--output-schema", argv)
        self.assertNotIn("--disable", argv)
        call = cc.read_json(self.only_call_json())
        self.assertEqual(call["turns"][0]["verdict"], "PASS")
        prompt = (self.only_call_json().parent / "prompt.full.md").read_text()
        self.assertTrue(prompt.startswith(f"CODEX_CALL_ID={call['call_id']}\n"))
        self.assertIn('model="gpt-6-luna"', prompt)
        self.assertNotIn("{SUBAGENT_LINE}", prompt)

    def test_run_schema_fail(self):
        os.environ["FAKE_CODEX_REPORT"] = json.dumps({"verdict": "PASS"})
        rc, out = self.cli(*self.run_args("review"))
        self.assertNotEqual(rc, 0)
        self.assertIn("CODEX_CALL=FAIL reason=schema", out)

    def test_run_exit_nonzero(self):
        os.environ["FAKE_CODEX_EXIT"] = "3"
        rc, out = self.cli(*self.run_args("think"))
        self.assertIn("CODEX_CALL=FAIL reason=exit", out)

    def test_run_actual_effort_lower(self):
        os.environ["FAKE_CODEX_ACTUAL_EFFORT"] = "medium"
        rc, out = self.cli(*self.run_args("think"))
        self.assertIn("CODEX_CALL=FAIL reason=effort", out)

    def test_run_model_fallback_within_family(self):
        os.environ["FAKE_CODEX_UNAVAILABLE"] = "gpt-6.2-astra"
        rc, out = self.cli(*self.run_args("think"))
        self.assertEqual(rc, 0, out)
        self.assertIn("model=gpt-6-astra", out)
        models = [a[a.index("-m") + 1] for a in self.exec_calls()]
        self.assertEqual(models, ["gpt-6.2-astra", "gpt-6-astra"])

    def test_run_family_exhausted(self):
        os.environ["FAKE_CODEX_UNAVAILABLE"] = "gpt-6.2-astra,gpt-6-astra"
        rc, out = self.cli(*self.run_args("think"))
        self.assertIn("CODEX_CALL=FAIL reason=model_unavailable", out)

    def test_explicit_model_no_fallback(self):
        os.environ["FAKE_CODEX_UNAVAILABLE"] = "gpt-6.1-sol"
        rc, out = self.cli(*self.run_args("review", "--model", "gpt-6.1-sol"))
        self.assertIn("CODEX_CALL=FAIL reason=exit", out)
        self.assertEqual(len(self.exec_calls()), 1)

    def test_draw_workdir_is_out_dir(self):
        rc, out = self.cli(*self.run_args("draw"))
        self.assertEqual(rc, 0, out)
        cpath = self.only_call_json()
        argv = self.exec_calls()[0]
        self.assertEqual(argv[argv.index("-C") + 1], str(cpath.parent.resolve()))
        self.assertEqual(argv[argv.index("-s") + 1], "workspace-write")
        prompt = (cpath.parent / "prompt.full.md").read_text()
        self.assertIn(f"调用方目录（只读上下文）：{self.work.resolve()}", prompt)

    def test_explore_sandbox_readonly(self):
        rc, out = self.cli(*self.run_args("explore"))
        self.assertEqual(rc, 0, out)
        self.assertIn("role=explore model=gpt-6-luna effort=high sandbox=read-only", out)

    def test_resume_per_turn(self):
        rc, out = self.cli(*self.run_args("review", "--effort", "medium"))
        self.assertEqual(rc, 0, out)
        cpath = self.only_call_json()
        p2 = self.tmp / "p2.md"
        p2.write_text("旧 sha 1111111 新 sha 2222222\n")
        rc, out = self.cli("resume", "--call", str(cpath), "--prompt", str(p2), "--effort", "high")
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, r"CODEX_CALL=PASS call=review-\S+\.r1 role=review model=gpt-6\.2-sol effort=high "
                              r"sandbox=read-only")
        argv = self.exec_calls()[-1]
        self.assertEqual(argv[:3], ["exec", "resume", cc.read_json(cpath)["turns"][0]["thread_id"]])
        self.assertIn('sandbox_mode="read-only"', argv)
        call = cc.read_json(cpath)
        self.assertEqual([t["effort"] for t in call["turns"]], ["medium", "high"])
        rc, out = self.cli("verify", "--call", str(cpath), "--turn", "0")
        self.assertIn("effort=medium", out)

    def test_resume_sandbox_unsupported(self):
        self.cli(*self.run_args("review"))
        cpath = self.only_call_json()
        os.environ["FAKE_CODEX_RESUME_SANDBOX"] = "workspace-write"
        rc, out = self.cli("resume", "--call", str(cpath), "--prompt", str(self.prompt))
        self.assertIn("RESUME=UNSUPPORTED reason=sandbox", out)

    def test_resume_refuses_non_review(self):
        self.cli(*self.run_args("think"))
        cpath = self.only_call_json()
        n = len(self.exec_calls())
        rc, out = self.cli("resume", "--call", str(cpath), "--prompt", str(self.prompt))
        self.assertIn("CODEX_CALL=REFUSED reason=role_mode", out)
        self.assertEqual(len(self.exec_calls()), n)

    def test_detach_then_collect(self):
        rc, out = self.cli(*self.run_args("explore", "--detach"))
        self.assertEqual(rc, 0, out)
        self.assertIn("CODEX_CALL=STARTED", out)
        cpath = self.only_call_json()
        log = (cpath.parent / "run.log").read_text()
        self.assertTrue(log.rstrip().endswith("EXIT_CODE=0"), log)
        self.assertEqual(cc.read_json(cpath)["exit_code"], 0)
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "5")
        self.assertEqual(rc, 0, out)
        self.assertIn("CODEX_COLLECT=PASS", out)
        self.assertIn("CODEX_CALL=PASS", out)

    def test_detach_bad_model_exit(self):
        os.environ["FAKE_CODEX_UNAVAILABLE"] = "gpt-6.1-sol"
        rc, out = self.cli(*self.run_args("review", "--detach", "--model", "gpt-6.1-sol"))
        cpath = self.only_call_json()
        log = (cpath.parent / "run.log").read_text()
        self.assertTrue(log.rstrip().endswith("EXIT_CODE=1"), log)
        self.assertEqual(cc.read_json(cpath)["exit_code"], 1)


class TestTui(Base):
    def tui_args(self, role="review", *extra):
        return ["tui", "--role", role, "--prompt", str(self.prompt), "--cwd", str(self.work), "--out", str(self.out),
                *extra]

    def test_tui_start_and_collect_extra_turns(self):
        os.environ["FAKE_CODEX_EXTRA_TURNS"] = "1"
        os.environ["FAKE_CODEX_REPORT"] = "首轮报告"
        rc, out = self.cli(*self.tui_args("review"))
        self.assertEqual(rc, 0, out)
        self.assertIn("mode=tui session=cc-codex-review-", out)
        tm = [json.loads(x) for x in self.tmux_log.read_text().splitlines()]
        self.assertEqual(tm[0][:6], ["new-session", "-d", "-x", "120", "-y", "40"])
        cpath = self.only_call_json()
        sh = (cpath.parent / "tui.sh").read_text()
        self.assertIn("approval_policy=", sh)
        self.assertIn("read-only", sh)
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, r"CODEX_COLLECT=PASS call=\S+ thread=\S+ turn=\S+ extra_turns=1")
        self.assertEqual((cpath.parent / "report.md").read_text(), "首轮报告")
        self.assertIn("CODEX_CALL=PASS", out)

    def test_collect_extra_turns_zero_then_one(self):
        os.environ["FAKE_CODEX_REPORT"] = "首轮报告"
        self.cli(*self.tui_args("think"))
        cpath = self.only_call_json()
        rc, out1 = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assertIn("extra_turns=0", out1)
        # 模拟用户在界面里追加一轮
        ro_path = next(self.day.glob("rollout-*.jsonl"))
        t = tid()
        with open(ro_path, "a") as f:
            for r in [ev("event_msg", {"type": "task_started", "turn_id": t}),
                      ev("event_msg", {"type": "task_complete", "turn_id": t, "last_agent_message": "第二轮"})]:
                f.write(json.dumps(r) + "\n")
        rc, out2 = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assertIn("extra_turns=1", out2)
        turn1 = [x for x in out1.split() if x.startswith("turn=")][0]
        self.assertIn(turn1, out2)
        self.assertEqual((cpath.parent / "report.md").read_text(), "首轮报告")

    def test_chat_does_not_pass_sandbox(self):
        rc, out = self.cli(*self.tui_args("chat"))
        self.assertEqual(rc, 0, out)
        cpath = self.only_call_json()
        sh = (cpath.parent / "tui.sh").read_text()
        self.assertNotIn("approval_policy", sh)
        self.assertNotIn(" -s ", sh)
        prompt = (cpath.parent / "prompt.full.md").read_text()
        self.assertIn("用户会直接在这里与你对话", prompt)

    def test_operate_send_line(self):
        rc, out = self.cli(*self.tui_args("operate", "--send-task"))
        self.assertEqual(rc, 0, out)
        prompt = (self.only_call_json().parent / "prompt.full.md").read_text()
        self.assertIn(cc.OPERATE_SEND_LINE, prompt)
        self.assertIn(cc.OPERATE_EXTRA, prompt)

    def test_collect_exited_without_completion(self):
        os.environ["FAKE_TMUX_RUN"] = "0"
        self.cli(*self.tui_args("review"))
        cpath = self.only_call_json()
        call = cc.read_json(cpath)
        t = tid()
        make_rollout(self.day, tid(), [(t, "gpt-6.2-sol", "high", "read-only",
                                        f"CODEX_CALL_ID={call['call_id']}\nx", [], None)])
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assertIn("CODEX_COLLECT=FAIL reason=exited", out)

    def test_collect_timeout_when_alive(self):
        os.environ["FAKE_TMUX_RUN"] = "0"
        os.environ["FAKE_TMUX_ALIVE"] = "1"
        self.cli(*self.tui_args("review"))
        cpath = self.only_call_json()
        call = cc.read_json(cpath)
        make_rollout(self.day, tid(), [(tid(), "gpt-6.2-sol", "high", "read-only",
                                        f"CODEX_CALL_ID={call['call_id']}\nx", [], None)])
        rc, out = self.cli("collect", "--call", str(cpath), "--timeout", "0")
        self.assertIn("CODEX_COLLECT=FAIL reason=timeout", out)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    n = result.testsRun
    if result.wasSuccessful():
        print(f"CODEX_CALL_TESTS=PASS n={n}")
        sys.exit(0)
    print(f"CODEX_CALL_TESTS=FAIL n={n} failures={len(result.failures)} errors={len(result.errors)}")
    sys.exit(1)
