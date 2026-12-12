#!/usr/bin/env python3
"""repo_guard.py ``start`` 钩子 JSON 模式（AMR_HOOK_JSON=1）的单测（只用 unittest 与本机 git）。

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


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    n = result.testsRun
    if result.wasSuccessful():
        print(f"REPO_GUARD_TESTS=PASS n={n}")
        sys.exit(0)
    print(f"REPO_GUARD_TESTS=FAIL n={n} failures={len(result.failures)} errors={len(result.errors)}")
    sys.exit(1)
