#!/usr/bin/env python3
"""repo_guard.py ``start`` 钩子 JSON 模式（AMR_HOOK_JSON=1）与 ``baseline``／``stale-check``（规则更新后开新会话，
T1–T15）的单测（只用 unittest 与本机 git）。

运行：``uv run --no-project python scripts/test_repo_guard.py``，末行打印
``REPO_GUARD_TESTS=PASS n=<用例数>`` 或 ``REPO_GUARD_TESTS=FAIL ...``。

临时仓库建在 /tmp 下每次新建的目录里，结束即删；都没有 upstream，start 不做网络 fetch
（已接入用例的子模块 origin 指向本地裸仓库）。
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import repo_guard as rg  # noqa: E402

SCRIPT = HERE / "repo_guard.py"
CANON_ROOT = HERE.parent


def _git(cwd, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@e", LC_ALL="C", GIT_CONFIG_GLOBAL=os.devnull)
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, env=env)


def _init_repo(path: Path) -> Path:
    path.mkdir(parents=True)
    _git(path, "init", "-q", "-b", "main")
    (path / "README.md").write_text("x\n", encoding="utf-8")
    _git(path, "add", "README.md")
    _git(path, "commit", "-q", "-m", "init")
    return path


def _run_start(cwd: Path, json_mode: bool, script: Path = SCRIPT, extra_env=None) -> str:
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull)  # 不继承本机全局 git 配置（签名等）
    env.pop(rg.HOOK_JSON_ENV, None)
    env.pop(rg.HOOK_BUDGET_ENV, None)
    if json_mode:
        env[rg.HOOK_JSON_ENV] = "1"
    env.update(extra_env or {})
    r = subprocess.run([sys.executable, str(script), "start"], cwd=cwd, capture_output=True, env=env, timeout=60)
    assert r.returncode == 0, r
    return r.stdout.decode("utf-8")


class StartHookJsonTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="repo_guard_test_", dir="/tmp"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _onboarded_repo(self) -> Path:
        canon = _init_repo(self.tmp / "canon")
        bare = self.tmp / "canon.git"
        _git(self.tmp, "clone", "-q", "--bare", str(canon), str(bare))
        repo = _init_repo(self.tmp / "onboarded")
        _git(repo, "clone", "-q", str(bare), rg.SUBMODULE_PATH)
        return repo

    # 无变量时输出不变 -------------------------------------------------------

    def test_plain_mode_byte_identical_to_baseline(self):
        """无 AMR_HOOK_JSON 时与改动前版本（main 上的 repo_guard.py）逐字节相同。"""
        base = subprocess.run(["git", "show", "HEAD:scripts/repo_guard.py"], cwd=CANON_ROOT, capture_output=True)
        if base.returncode != 0 or rg.HOOK_JSON_ENV.encode() in base.stdout:
            # HEAD 已含本改动（提交之后再跑）：退回 HEAD 之前首个不含 JSON 模式的版本
            log = subprocess.run(["git", "log", "--format=%H", "--", "scripts/repo_guard.py"], cwd=CANON_ROOT,
                                 capture_output=True, text=True).stdout.split()
            base = None
            for sha in log:
                b = subprocess.run(["git", "show", f"{sha}:scripts/repo_guard.py"], cwd=CANON_ROOT, capture_output=True)
                if b.returncode == 0 and rg.HOOK_JSON_ENV.encode() not in b.stdout:
                    base = b
                    break
            self.assertIsNotNone(base, "找不到改动前的 repo_guard.py")
        old = self.tmp / "old_repo_guard.py"
        old.write_bytes(base.stdout)
        plain = _init_repo(self.tmp / "plain")
        notgit = self.tmp / "notgit"
        notgit.mkdir()
        for cwd in (plain, notgit, self._onboarded_repo()):
            self.assertEqual(_run_start(cwd, False), _run_start(cwd, False, old), cwd)

    def test_plain_mode_lines(self):
        out = _run_start(_init_repo(self.tmp / "plain"), False)
        self.assertEqual(out.splitlines(), ["REPO_SYNC=NO_UPSTREAM branch=main dirty=0",
                                            "PUSH_STATE=EXEMPT reason=no_upstream", "RULES_SYNC=NO_SUBMODULE"])

    # JSON 模式 ------------------------------------------------------------

    def test_no_submodule_has_system_message(self):
        repo = _init_repo(self.tmp / "plain")
        data = json.loads(_run_start(repo, True))
        self.assertEqual(data["hookSpecificOutput"]["hookEventName"], "SessionStart")
        self.assertEqual(data["hookSpecificOutput"]["additionalContext"], _run_start(repo, False).rstrip("\n"))
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=repo, capture_output=True,
                             text=True).stdout.strip()
        self.assertEqual(data["systemMessage"],
                         f"⚠ 本仓库 {top} 未接入 AgentMetaRules（RULES_SYNC=NO_SUBMODULE）。"
                         f"按正本 README「接入新项目（三步）」接入：{CANON_ROOT / 'README.md'}。")

    def test_not_onboarded_has_system_message(self):
        repo = _init_repo(self.tmp / "marked")
        (repo / "AGENTS.md").write_text(
            "<!-- AGENTMETARULES:BEGIN common-agents src=" + "0" * 40 + " -->\nx\n", encoding="utf-8")
        data = json.loads(_run_start(repo, True))
        self.assertIn("RULES_SYNC=NOT_ONBOARDED", data["hookSpecificOutput"]["additionalContext"])
        self.assertIn("（RULES_SYNC=NOT_ONBOARDED）", data["systemMessage"])

    def test_ok_has_no_system_message(self):
        repo = self._onboarded_repo()
        data = json.loads(_run_start(repo, True))
        self.assertNotIn("systemMessage", data)
        self.assertIn("RULES_SYNC=OK", data["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(data["hookSpecificOutput"]["additionalContext"], _run_start(repo, False).rstrip("\n"))

    def test_canon_itself_not_warned(self):
        repo = _init_repo(self.tmp / "canon_copy")
        (repo / "CLAUDE.global.md").write_text("x\n", encoding="utf-8")
        (repo / "scripts").mkdir()
        (repo / "scripts" / "sync_rules.py").write_text("\n", encoding="utf-8")
        data = json.loads(_run_start(repo, True))
        self.assertIn("RULES_SYNC=NO_SUBMODULE", data["hookSpecificOutput"]["additionalContext"])
        self.assertNotIn("systemMessage", data)

    def test_not_git_no_warning(self):
        d = self.tmp / "notgit"
        d.mkdir()
        data = json.loads(_run_start(d, True))
        self.assertEqual(data, {"hookSpecificOutput": {"hookEventName": "SessionStart",
                                                       "additionalContext": "REPO_SYNC=NOT_GIT"}})

    # 不是仓库、下一层正好一个已接入规则的仓库 → next=（2026-12-18） -------------------

    def _wrapper_with(self, *kinds: str) -> Path:
        """建一个非仓库目录，下一层按 kinds 放仓库：onboarded（有子模块）、marked（有标记块）、canon、plain。"""
        wrap = self.tmp / "wrap"
        wrap.mkdir()
        for i, kind in enumerate(kinds):
            repo = _init_repo(wrap / f"r{i}-{kind}")
            if kind == "onboarded":
                (repo / rg.SUBMODULE_PATH).mkdir()
                _git(repo / rg.SUBMODULE_PATH, "init", "-q")
            elif kind == "marked":
                (repo / "AGENTS.md").write_text(
                    "<!-- AGENTMETARULES:BEGIN common-agents src=" + "0" * 40 + " -->\nx\n", encoding="utf-8")
            elif kind == "canon":
                (repo / "CLAUDE.global.md").write_text("x\n", encoding="utf-8")
                (repo / "scripts").mkdir()
                (repo / "scripts" / "sync_rules.py").write_text("\n", encoding="utf-8")
        (wrap / "data").mkdir()  # 普通数据目录不影响判断
        return wrap

    def test_not_git_next_single_onboarded(self):
        wrap = self._wrapper_with("onboarded", "plain")
        self.assertEqual(_run_start(wrap, False).splitlines(),
                         [f"REPO_SYNC=NOT_GIT next={wrap / 'r0-onboarded'}"])
        data = json.loads(_run_start(wrap, True))
        self.assertEqual(data["hookSpecificOutput"]["additionalContext"],
                         f"REPO_SYNC=NOT_GIT next={wrap / 'r0-onboarded'}")
        self.assertNotIn("systemMessage", data)

    def test_not_git_next_marked_or_canon(self):
        for kind in ("marked", "canon"):
            with self.subTest(kind=kind):
                wrap = self._wrapper_with(kind)
                self.assertEqual(_run_start(wrap, False).splitlines(),
                                 [f"REPO_SYNC=NOT_GIT next={wrap / ('r0-' + kind)}"])
                shutil.rmtree(wrap)

    def test_not_git_no_next_when_none_or_several(self):
        for kinds in (("plain",), ("onboarded", "marked"), ()):
            with self.subTest(kinds=kinds):
                wrap = self._wrapper_with(*kinds)
                self.assertEqual(_run_start(wrap, False).splitlines(), ["REPO_SYNC=NOT_GIT"])
                shutil.rmtree(wrap)

    def test_exception_still_valid_json(self):
        for exc in (RuntimeError("boom"), subprocess.TimeoutExpired(["git", "fetch"], 20)):
            buf = io.StringIO()
            with mock.patch.dict(os.environ, {rg.HOOK_JSON_ENV: "1"}), \
                    mock.patch.object(rg, "collect", side_effect=exc), contextlib.redirect_stdout(buf):
                self.assertEqual(rg.main(["start"]), 0)
            data = json.loads(buf.getvalue())
            self.assertNotIn("systemMessage", data)
            self.assertTrue(data["hookSpecificOutput"]["additionalContext"].startswith("GUARD_ERROR="))

    # 总超时预算 -------------------------------------------------------------

    def _slow_git_env(self, slow_all: bool) -> dict:
        """PATH 前置假 git：fetch 一律 sleep 30（slow_all 时所有命令都先 sleep 30），其余转给真 git。"""
        real = shutil.which("git")
        bindir = self.tmp / "fakebin"
        bindir.mkdir()
        fake = bindir / "git"
        fake.write_text("#!/bin/sh\n"
                        + ("sleep 30\n" if slow_all else "")
                        + 'for a in "$@"; do [ "$a" = fetch ] && { sleep 30; exit 1; }; done\n'
                        + f'exec "{real}" "$@"\n', encoding="utf-8")
        fake.chmod(0o755)
        return {"PATH": f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}", rg.HOOK_BUDGET_ENV: "4"}

    def _upstream_onboarded_repo(self) -> Path:
        """有 upstream、且 .agentmetarules 已初始化的仓库：start 会做两次 fetch。"""
        canon = _init_repo(self.tmp / "canon")
        bare = self.tmp / "canon.git"
        _git(self.tmp, "clone", "-q", "--bare", str(canon), str(bare))
        repo = self.tmp / "work"
        _git(self.tmp, "clone", "-q", str(bare), str(repo))
        _git(repo, "clone", "-q", str(bare), rg.SUBMODULE_PATH)
        return repo

    def test_budget_fetches_exhausted_still_valid_json(self):
        repo = self._upstream_onboarded_repo()
        t0 = time.monotonic()
        out = _run_start(repo, True, extra_env=self._slow_git_env(False))
        elapsed = time.monotonic() - t0
        self.assertLess(elapsed, 4 + 3, out)
        ctx = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("REPO_SYNC=FETCH_FAIL", ctx)
        self.assertIn("fetch=fail", ctx)

    def test_budget_local_checks_exhausted_guard_error_json(self):
        repo = self._upstream_onboarded_repo()
        t0 = time.monotonic()
        out = _run_start(repo, True, extra_env=self._slow_git_env(True))
        elapsed = time.monotonic() - t0
        self.assertLess(elapsed, 4 + 3, out)
        data = json.loads(out)
        self.assertNotIn("systemMessage", data)
        self.assertTrue(data["hookSpecificOutput"]["additionalContext"].startswith("GUARD_ERROR=timeout"), out)

    def test_exception_plain_mode_unchanged(self):
        buf = io.StringIO()
        env = {k: v for k, v in os.environ.items() if k != rg.HOOK_JSON_ENV}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(rg, "collect", side_effect=RuntimeError("boom")), contextlib.redirect_stdout(buf):
            rg.main(["start"])
        self.assertEqual(buf.getvalue(), "GUARD_ERROR=RuntimeError: boom\n")


# ---------------------------------------------------------------------------
# baseline / stale-check（第 29 条「规则更新后开新会话」）：T1–T15
# ---------------------------------------------------------------------------


def _iso(t: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".123Z"


def _ancestor_rule_files(d: Path):
    """d 的各级上级目录里夹具之外的 CLAUDE.md／CLAUDE.local.md／AGENTS.md（会混进 K2 ② 的指纹与时间回推）。"""
    hits = []
    for anc in [d, *d.parents]:
        hits += [str(anc / n) for n in rg.PROJECT_RULE_NAMES if (anc / n).exists()]
    return hits


def _clean_tmp_root() -> str:
    """选一个上级目录链里没有规则文件的临时根，保证用例只用夹具内的规则文件；都不干净就让用例失败而不是静默受干扰。"""
    seen = []
    for c in (tempfile.gettempdir(), "/tmp", "/var/tmp", "/dev/shm"):
        p = Path(c)
        if p.is_dir() and os.access(p, os.W_OK):
            hits = _ancestor_rule_files(p.resolve())
            if not hits:
                return str(p)
            seen += hits
    raise AssertionError(f"找不到上级无规则文件的临时根：{seen}")


class StaleGuardTests(unittest.TestCase):
    """每条用例独立临时目录：临时正本副本（复制本脚本，CANON_ROOT 即副本根）、临时 CLAUDE_CONFIG_DIR、临时项目。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="repo_guard_stale_", dir=_clean_tmp_root()))
        self.canon = self.tmp / "canon"
        (self.canon / "scripts").mkdir(parents=True)
        shutil.copy2(SCRIPT, self.canon / "scripts" / "repo_guard.py")
        (self.canon / "AGENTS.md").write_text("canon agents\n", encoding="utf-8")
        (self.canon / "CLAUDE.md").write_text("canon claude\n", encoding="utf-8")
        (self.canon / "rules" / "claude").mkdir(parents=True)
        (self.canon / "rules" / "01.md").write_text("rule 1\n", encoding="utf-8")
        (self.canon / "rules" / "claude" / "startup.md").write_text("startup\n", encoding="utf-8")
        self.cfg = self.tmp / "cfg"
        (self.cfg / "skills" / "s1").mkdir(parents=True)
        (self.cfg / "CLAUDE.md").write_text("global\n", encoding="utf-8")
        (self.cfg / "settings.json").write_text('{"a": 1}\n', encoding="utf-8")
        self.skill = self.cfg / "skills" / "s1" / "SKILL.md"
        self.skill.write_text("---\nname: s1\ndescription: old\n---\nbody v1\n", encoding="utf-8")
        self.proj = self.tmp / "proj"
        self.script = self.canon / "scripts" / "repo_guard.py"

        self.assertEqual(_ancestor_rule_files(self.tmp.resolve()), [])

    def tearDown(self):
        for dp, dn, fn in os.walk(self.tmp):  # 读失败用例改过权限，先恢复再删
            for n in dn + fn:
                try:
                    os.chmod(os.path.join(dp, n), 0o755, follow_symlinks=False)
                except (OSError, NotImplementedError):
                    pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    # 工具 ------------------------------------------------------------------

    def _plain_proj(self) -> Path:
        self.proj.mkdir()
        (self.proj / "CLAUDE.md").write_text("proj v1\n", encoding="utf-8")
        return self.proj

    def _run(self, args, payload, extra_env=None, raw=None):
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, CLAUDE_CONFIG_DIR=str(self.cfg))
        env.pop(rg.STALE_BUDGET_ENV, None)
        env.update(extra_env or {})
        data = raw if raw is not None else json.dumps(payload)
        r = subprocess.run([sys.executable, str(self.script), *args], input=data.encode("utf-8"),
                           capture_output=True, env=env, timeout=60, cwd=str(self.tmp))
        self.assertEqual(r.returncode, 0, r)
        out = r.stdout.decode("utf-8")
        self.assertEqual(len(out.strip().splitlines()), 1, out)
        return json.loads(out)

    def _baseline(self, sid, cwd, source="startup", transcript=None):
        p = {"session_id": sid, "cwd": str(cwd), "source": source, "hook_event_name": "SessionStart"}
        if transcript is not None:
            p["transcript_path"] = str(transcript)
        return self._run(["baseline"], p)

    def _prompt(self, sid, cwd, transcript=None, **kw):
        p = {"session_id": sid, "cwd": str(cwd), "hook_event_name": "UserPromptSubmit", "prompt": "hi"}
        if transcript is not None:
            p["transcript_path"] = str(transcript)
        return self._run(["stale-check", "--event", "prompt"], p, **kw)

    def _tool(self, sid, cwd, target, tool="Edit", transcript=None, **kw):
        key = "notebook_path" if tool == "NotebookEdit" else "file_path"
        p = {"session_id": sid, "cwd": str(cwd), "hook_event_name": "PreToolUse", "tool_name": tool,
             "tool_input": {key: str(target)}}
        if transcript is not None:
            p["transcript_path"] = str(transcript)
        return self._run(["stale-check", "--event", "tool"], p, **kw)

    def _bfile(self, sid) -> Path:
        return self.cfg / "state" / "amr-sessions" / f"{sid}.json"

    def assertStale(self, out, needle=None):
        self.assertIn("systemMessage", out, out)
        ctx = out["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
        self.assertIn("规则已于", ctx)
        self.assertIn("handoff/", ctx)
        if needle:
            self.assertIn(needle, ctx)

    def assertDeny(self, out):
        hs = out.get("hookSpecificOutput", {})
        self.assertEqual(hs.get("hookEventName"), "PreToolUse", out)
        self.assertEqual(hs.get("permissionDecision"), "deny", out)
        self.assertIn("规则已于", hs.get("permissionDecisionReason", ""))

    def _age_all(self, seconds=3600):
        t = time.time() - seconds
        for root in (self.canon, self.cfg, self.proj):
            for dp, _dn, fn in os.walk(root):
                for f in fn:
                    os.utime(os.path.join(dp, f), (t, t))

    def _transcript(self, t0: float, name="t.jsonl") -> Path:
        p = self.tmp / name
        p.write_text(json.dumps({"type": "summary"}) + "\n"
                     + json.dumps({"type": "user", "timestamp": _iso(t0)}) + "\n", encoding="utf-8")
        return p

    def _gitlink_repo(self, sha: str) -> Path:
        repo = _init_repo(self.proj)
        (repo / "CLAUDE.md").write_text("proj v1\n", encoding="utf-8")
        _git(repo, "update-index", "--add", "--cacheinfo", f"160000,{sha},{rg.SUBMODULE_PATH}")
        _git(repo, "commit", "-q", "-m", "gitlink")
        return repo

    # 用例 ------------------------------------------------------------------

    def test_t01_startup_writes_baseline_not_overwritten(self):
        proj = self._plain_proj()
        self.assertEqual(self._baseline("s1", proj), {})
        before = self._bfile("s1").read_bytes()
        rec = json.loads(before)
        self.assertEqual(rec["cwd"], str(proj))
        self.assertIn(os.path.realpath(proj / "CLAUDE.md"), rec["fp"])
        self.assertEqual(self._prompt("s1", proj), {})
        (proj / "CLAUDE.md").write_text("proj v2\n", encoding="utf-8")
        self.assertEqual(self._baseline("s1", proj), {})
        self.assertEqual(self._bfile("s1").read_bytes(), before)
        self.assertStale(self._prompt("s1", proj))

    def test_t02_cwd_claude_md_change_prompt_and_deny(self):
        repo = _init_repo(self.proj)
        (repo / "CLAUDE.md").write_text("proj v1\n", encoding="utf-8")
        self._baseline("s2", repo)
        self.assertEqual(self._tool("s2", repo, repo / "f.txt"), {})
        (repo / "CLAUDE.md").write_text("proj v2\n", encoding="utf-8")
        self.assertStale(self._prompt("s2", repo), "CLAUDE.md")
        for tool in ("Edit", "Write", "NotebookEdit"):
            self.assertDeny(self._tool("s2", repo, repo / "f.txt", tool=tool))
        # 相对路径按 cwd 解析
        self.assertDeny(self._tool("s2", repo, "f.txt"))

    def test_t03_nested_import_change(self):
        proj = self._plain_proj()
        (proj / "CLAUDE.md").write_text("x\n@docs/a.md\n```\n@docs/fenced.md\n```\n", encoding="utf-8")
        (proj / "docs").mkdir()
        (proj / "docs" / "a.md").write_text("@b.md\n", encoding="utf-8")
        (proj / "docs" / "b.md").write_text("b v1\n", encoding="utf-8")
        (proj / "docs" / "fenced.md").write_text("f v1\n", encoding="utf-8")
        self._baseline("s3", proj)
        (proj / "docs" / "fenced.md").write_text("f v2\n", encoding="utf-8")
        self.assertEqual(self._prompt("s3", proj), {})
        (proj / "docs" / "b.md").write_text("b v2\n", encoding="utf-8")
        self.assertStale(self._prompt("s3", proj), "b.md")

    def test_t04_settings_change(self):
        proj = self._plain_proj()
        self._baseline("s4", proj)
        (self.cfg / "settings.json").write_text('{"a": 2}\n', encoding="utf-8")
        self.assertStale(self._prompt("s4", proj), "settings.json")

    def test_t05_skill_body_vs_head(self):
        proj = self._plain_proj()
        self._baseline("s5", proj)
        self.skill.write_text("---\nname: s1\ndescription: old\n---\nbody v2 changed\n", encoding="utf-8")
        self.assertEqual(self._prompt("s5", proj), {})
        self.skill.write_text("---\nname: s1\ndescription: new\n---\nbody v2 changed\n", encoding="utf-8")
        self.assertStale(self._prompt("s5", proj), "技能头部")

    def test_t06_gitlink_change_from_subdir(self):
        repo = self._gitlink_repo("1" * 40)
        sub = repo / "pkg" / "deep"
        sub.mkdir(parents=True)
        self._baseline("s6", sub)
        rec = json.loads(self._bfile("s6").read_text(encoding="utf-8"))
        self.assertEqual(rec["fp"].get(rg.GITLINK_KEY), "1" * 40)  # 子模块目录不存在（未初始化）也按 gitlink 取
        self.assertFalse((repo / rg.SUBMODULE_PATH / ".git").exists())
        self.assertEqual(self._prompt("s6", sub), {})
        _git(repo, "update-index", "--cacheinfo", f"160000,{'2' * 40},{rg.SUBMODULE_PATH}")
        _git(repo, "commit", "-q", "-m", "bump")
        self.assertStale(self._prompt("s6", sub), "gitlink")

    def test_t07_canon_rule_detail_change(self):
        proj = self._plain_proj()
        self._baseline("s7", proj)
        (self.canon / "rules" / "claude" / "startup.md").write_text("startup v2\n", encoding="utf-8")
        self.assertStale(self._prompt("s7", proj), "startup.md")

    def test_t08_deny_exemptions(self):
        proj = self._plain_proj()
        self._baseline("s8", proj)
        (proj / "CLAUDE.md").write_text("proj v2\n", encoding="utf-8")
        (self.cfg / "handoff").mkdir()
        os.symlink(proj, self.cfg / "handoff" / "escape")
        for ok in (self.canon / "rules" / "01.md", self.canon / ".claude" / "worktrees" / "w1" / "x.py",
                   self.cfg / "handoff" / "0101-0000-t.md"):
            self.assertEqual(self._tool("s8", proj, ok), {}, ok)
        for bad in (proj / "f.txt", str(self.cfg / "handoff") + "/../evil.md",
                    self.cfg / "handoff" / "escape" / "f.txt", str(self.canon) + "-other/x.md"):
            self.assertDeny(self._tool("s8", proj, bad))

    def test_t09_no_baseline_backfill(self):
        proj = self._plain_proj()
        self._age_all(3600)
        later = self._transcript(time.time() - 1800, "later.jsonl")
        self.assertEqual(self._prompt("s9a", proj, transcript=later), {})
        rec = json.loads(self._bfile("s9a").read_text(encoding="utf-8"))
        self.assertNotIn("stale_at_start", rec)
        (proj / "CLAUDE.md").write_text("proj v2\n", encoding="utf-8")  # 补写基线后再改 → 判旧
        self.assertStale(self._prompt("s9a", proj, transcript=later))
        earlier = self._transcript(time.time() - 7200, "earlier.jsonl")
        self.assertDeny(self._tool("s9b", proj, proj / "f.txt", transcript=earlier))
        rec = json.loads(self._bfile("s9b").read_text(encoding="utf-8"))
        self.assertTrue(rec["stale_at_start"])
        self.assertStale(self._prompt("s9b", proj, transcript=earlier))
        # 读不到 transcript：放行，仅 prompt 报 NO_BASELINE，不写基线
        self.assertEqual(self._prompt("s9c", proj),
                         {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                                 "additionalContext": "STALE_CHECK=NO_BASELINE"}})
        self.assertEqual(self._tool("s9c", proj, proj / "f.txt", transcript=self.tmp / "missing.jsonl"), {})
        self.assertFalse(self._bfile("s9c").exists())

    def test_t10_resume_and_compact_clear(self):
        proj = self._plain_proj()
        self._baseline("s10", proj)
        before = self._bfile("s10").read_bytes()
        (proj / "CLAUDE.md").write_text("proj v2\n", encoding="utf-8")
        self._baseline("s10", proj, source="resume", transcript=self._transcript(time.time() + 3600))
        self.assertEqual(self._bfile("s10").read_bytes(), before)
        self.assertStale(self._prompt("s10", proj))
        # compact / clear 无基线：时间回推
        self._age_all(3600)
        t_mid = self._transcript(time.time() - 1800, "mid.jsonl")
        self._baseline("s10c", proj, source="compact", transcript=t_mid)
        self.assertNotIn("stale_at_start", json.loads(self._bfile("s10c").read_text(encoding="utf-8")))
        self.assertEqual(self._prompt("s10c", proj), {})
        (self.canon / "rules" / "01.md").write_text("rule 1 v2\n", encoding="utf-8")
        self._baseline("s10d", proj, source="clear", transcript=t_mid)
        self.assertTrue(json.loads(self._bfile("s10d").read_text(encoding="utf-8"))["stale_at_start"])
        self.assertStale(self._prompt("s10d", proj), "01.md")
        # resume 无基线且读不到 transcript：不写基线
        self._baseline("s10e", proj, source="resume")
        self.assertFalse(self._bfile("s10e").exists())

    def test_t11_bad_stdin_and_args(self):
        for args, ev in ((["baseline"], "SessionStart"), (["stale-check", "--event", "prompt"], "UserPromptSubmit"),
                         (["stale-check", "--event", "tool"], "PreToolUse")):
            out = self._run(args, None, raw="{not json")
            self.assertNotIn("systemMessage", out)
            hs = out["hookSpecificOutput"]
            self.assertEqual(hs["hookEventName"], ev)
            self.assertNotIn("permissionDecision", hs)
            self.assertTrue(hs["additionalContext"].startswith("GUARD_ERROR="), out)
            self.assertEqual(len(hs["additionalContext"].splitlines()), 1)
        out = self._run(["stale-check", "--event", "tool", "--bogus"], None, raw="{}")
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], "GUARD_ERROR=bad_arguments")
        out = self._run(["stale-check", "--bogus"], None, raw='{"hook_event_name": "UserPromptSubmit"}')
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
        self.assertEqual(self._run(["stale-check", "--event", "nope"], None, raw=""), {})

    def test_t12_budget_timeout(self):
        proj = self._plain_proj()
        real = shutil.which("git")
        bindir = self.tmp / "fakebin"
        bindir.mkdir()
        (bindir / "git").write_text(f'#!/bin/sh\nsleep 30\nexec "{real}" "$@"\n', encoding="utf-8")
        (bindir / "git").chmod(0o755)
        env = {"PATH": f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}"}
        for args in (["stale-check", "--event", "prompt"], ["stale-check", "--event", "tool"], ["baseline"]):
            t0 = time.monotonic()
            out = self._run(args, {"session_id": "s12", "cwd": str(proj), "tool_input": {"file_path": "/x"}},
                            extra_env=env)
            self.assertLess(time.monotonic() - t0, 3 + 2.5, out)
            hs = out["hookSpecificOutput"]
            self.assertTrue(hs["additionalContext"].startswith("GUARD_ERROR=timeout"), out)
            self.assertNotIn("permissionDecision", hs)
            self.assertNotIn("systemMessage", out)

    def test_t13_non_git_dir(self):
        proj = self._plain_proj()
        self._baseline("s13", proj)
        self.assertNotIn(rg.GITLINK_KEY, json.loads(self._bfile("s13").read_text(encoding="utf-8"))["fp"])
        (proj / "CLAUDE.local.md").write_text("new local\n", encoding="utf-8")
        self.assertStale(self._prompt("s13", proj), "CLAUDE.local.md")
        self.assertDeny(self._tool("s13", proj, proj / "f.txt"))

    def test_t14_missing_session_id(self):
        proj = self._plain_proj()
        self.assertEqual(self._baseline("", proj), {})
        p = {"cwd": str(proj), "tool_input": {"file_path": str(proj / "f.txt")}}
        self.assertEqual(self._run(["baseline"], p), {})
        self.assertEqual(self._run(["stale-check", "--event", "prompt"], p), {})
        self.assertEqual(self._run(["stale-check", "--event", "tool"], p), {})
        self.assertEqual(self._run(["stale-check", "--event", "tool"], {}), {})
        self.assertEqual(self._run(["stale-check", "--event", "tool"], {"session_id": "../../x", "cwd": str(proj)}),
                         {})
        self.assertFalse((self.cfg / "state").exists())

    def test_t15_old_baselines_cleaned(self):
        proj = self._plain_proj()
        d = self.cfg / "state" / "amr-sessions"
        d.mkdir(parents=True)
        old, recent = d / "old.json", d / "recent.json"
        for p, days in ((old, 91), (recent, 10)):
            p.write_text("{}", encoding="utf-8")
            t = time.time() - days * 86400
            os.utime(p, (t, t))
        self._baseline("s15", proj)
        self.assertFalse(old.exists())
        self.assertTrue(recent.exists())
        self.assertTrue(self._bfile("s15").exists())


    # 合并前审查第一轮续改 ----------------------------------------------------

    def _hook_commands(self):
        """从 rules/claude/startup.md 取三个钩子的完整命令（<CANON> 换成临时正本副本）。"""
        text = (CANON_ROOT / "rules" / "claude" / "startup.md").read_text(encoding="utf-8")
        cmds = re.findall(r'"command": "(python3 <CANON>/scripts/repo_guard\.py [^"]+)"', text)
        self.assertEqual(len(cmds), 3, cmds)
        return [c.replace("<CANON>", str(self.canon)) for c in cmds]

    def _sh(self, cmd, payload, path_prefix=None):
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, CLAUDE_CONFIG_DIR=str(self.cfg))
        if path_prefix:
            env["PATH"] = f"{path_prefix}{os.pathsep}{env.get('PATH', '')}"
        return subprocess.run(["sh", "-c", cmd], input=json.dumps(payload).encode("utf-8"), capture_output=True,
                              env=env, timeout=60, cwd=str(self.tmp))

    def test_hook_command_launcher_failure_exits_zero(self):
        proj = self._plain_proj()
        cmds = self._hook_commands()
        self.assertTrue(all(c.endswith(" || true") for c in cmds), cmds)
        payload = {"session_id": "sh1", "cwd": str(proj), "source": "startup",
                   "tool_input": {"file_path": str(proj / "f.txt")}}
        bindir = self.tmp / "badlauncher"
        bindir.mkdir()
        (bindir / "python3").write_text("#!/bin/sh\nexit 2\n", encoding="utf-8")
        (bindir / "python3").chmod(0o755)
        for c in cmds:
            r = self._sh(c, payload, path_prefix=str(bindir))
            self.assertEqual(r.returncode, 0, (c, r))
            r = self._sh(c, payload)  # 真 python3 也能跑（只用标准库）
            self.assertEqual(r.returncode, 0, (c, r))
            self.assertEqual(json.loads(r.stdout.decode("utf-8")), {}, (c, r))

    def test_unreadable_rule_file_is_guard_error_not_stale(self):
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("root 读得了 000 文件")
        proj = self._plain_proj()
        self._baseline("r1", proj)
        (proj / "CLAUDE.md").chmod(0o000)
        for out in (self._prompt("r1", proj), self._tool("r1", proj, proj / "f.txt")):
            hs = out["hookSpecificOutput"]
            self.assertTrue(hs["additionalContext"].startswith("GUARD_ERROR="), out)
            self.assertNotIn("permissionDecision", hs)
            self.assertNotIn("systemMessage", out)
        (proj / "CLAUDE.md").chmod(0o644)
        self.assertEqual(self._prompt("r1", proj), {})

    def test_git_read_error_is_guard_error_not_stale(self):
        repo = self._gitlink_repo("1" * 40)
        self._baseline("g1", repo)
        real = shutil.which("git")
        bindir = self.tmp / "brokengit"
        bindir.mkdir()
        (bindir / "git").write_text('#!/bin/sh\nfor a in "$@"; do [ "$a" = ls-tree ] && '
                                    '{ echo "fatal: index file corrupt" >&2; exit 128; }; done\n'
                                    f'exec "{real}" "$@"\n', encoding="utf-8")
        (bindir / "git").chmod(0o755)
        env = {"PATH": f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}"}
        for out in (self._prompt("g1", repo, extra_env=env), self._tool("g1", repo, repo / "f.txt", extra_env=env)):
            hs = out["hookSpecificOutput"]
            self.assertTrue(hs["additionalContext"].startswith("GUARD_ERROR=RuntimeError: git ls-tree"), out)
            self.assertNotIn("permissionDecision", hs)
        self.assertEqual(self._prompt("g1", repo), {})

    def test_repo_without_first_commit_is_normal(self):
        self.proj.mkdir()
        _git(self.proj, "init", "-q", "-b", "main")
        (self.proj / "CLAUDE.md").write_text("x\n", encoding="utf-8")
        self.assertEqual(self._baseline("nc", self.proj), {})
        self.assertEqual(self._prompt("nc", self.proj), {})
        self.assertNotIn(rg.GITLINK_KEY, json.loads(self._bfile("nc").read_text(encoding="utf-8"))["fp"])

    def test_budget_applies_outside_git(self):
        proj = self._plain_proj()
        out = self._prompt("b1", proj, extra_env={rg.STALE_BUDGET_ENV: "0.000001"})
        ctx = out["hookSpecificOutput"]["additionalContext"]
        self.assertTrue(ctx.startswith("GUARD_ERROR=timeout cmd=stale-check budget"), out)
        self.assertFalse(self._bfile("b1").exists())

    def test_huge_transcript_read_is_capped(self):
        proj = self._plain_proj()
        big = self.tmp / "big.jsonl"
        with open(big, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "x", "pad": "a" * (8 << 20)}) + "\n")  # 单行 8 MB、无 timestamp
            fh.write(json.dumps({"type": "user", "timestamp": _iso(time.time() - 7200)}) + "\n")
        t0 = time.monotonic()
        out = self._prompt("b2", proj, transcript=big)
        self.assertLess(time.monotonic() - t0, 2.5)
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], "STALE_CHECK=NO_BASELINE")


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    n = result.testsRun
    if result.wasSuccessful():
        print(f"REPO_GUARD_TESTS=PASS n={n}")
        sys.exit(0)
    print(f"REPO_GUARD_TESTS=FAIL n={n} failures={len(result.failures)} errors={len(result.errors)}")
    sys.exit(1)
