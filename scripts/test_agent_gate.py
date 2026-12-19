import json
from pathlib import Path
import shlex
import subprocess
import sys

import pytest

import agent_gate
import policy_sync


@pytest.fixture
def policy_file(tmp_path, monkeypatch):
    path = tmp_path / "model-policy.json"
    policy = {
        "schema": 1,
        "version": 1,
        "page_rev": dict.fromkeys(policy_sync.SOURCE["docs"], 1),
        "source": policy_sync.SOURCE,
        "synced_at": "2026-12-18T18:40:00-05:00",
        "layers": {
            "default": {
                "explore": {"m": "claude:haiku", "e": "high"},
                "review_a": {"m": "claude:sonnet", "e": "medium"},
                "judge": {"m": "claude:opus", "e": "low"},
                "code": {"m": "codex:sol", "e": "medium"},
                "think": {"m": "codex:sol", "e": "medium"},
                "cx_explore": {"m": "codex:luna", "e": "high"},
            },
            "projects": {"robomme2": {"review_a": {"m": "claude:fable", "e": "high"}}},
        },
    }
    path.write_text(json.dumps(policy), encoding="utf-8")
    monkeypatch.setenv("AGENT_POLICY_FILE", str(path))
    return path


@pytest.mark.parametrize(("request_fields", "child", "expected"), [
    ({"effort": "high"}, False, "D1"),
    ({"model": "haiku"}, False, "D2"),
    ({"model": "haiku", "effort": "medium"}, False, "D2"),
    ({"model": "haiku", "effort": "high"}, False, None),
    ({"model": "haiku", "effort": "high"}, True, None),
    ({"model": "sonnet", "effort": "medium"}, True, "D3"),
    ({"model": "opus"}, False, None),
    ({"model": "fable"}, False, "D4"),
    ({"model": "sol"}, False, "D4"),
    ({"model": "opus", "effort": "medium", "description": "审查 [role=review_a]"}, False, "D4"),
    ({"model": "sonnet", "effort": "high", "description": "[role=review_a]"}, False, "D4"),
    ({"model": "sonnet", "description": "[role=review_a]"}, False, "D4"),
    ({"model": "sonnet", "effort": "medium", "description": "[role=review_a]"}, False, None),
    ({"model": "sonnet", "effort": "medium", "description": "[role=unknown]"}, False, "D4"),
])
def test_agent(policy_file, tmp_path, request_fields, child, expected):
    event = {"tool_name": "Agent", "tool_input": request_fields, "cwd": str(tmp_path)}
    if child:
        event.update(agent_id="fixture-agent", agent_type="explore")
    reason = agent_gate.denial(event)
    assert (reason.split("：", 1)[0] if reason else None) == expected


def test_agent_uses_project_from_hook_cwd(policy_file, tmp_path):
    repo = tmp_path / "RoboMME-2-v3"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    cwd = repo / "subdir"
    cwd.mkdir()
    event = {
        "tool_name": "Agent", "cwd": str(cwd),
        "tool_input": {"model": "fable", "effort": "high", "description": "[role=review_a]"},
    }
    assert agent_gate.denial(event) is None
    event["tool_input"]["model"] = "sonnet"
    assert agent_gate.denial(event).startswith("D4")


@pytest.mark.parametrize(("command", "denied"), [
    ('python3 "旧 规则/codex_call.py" models', True),
    ('uv run --no-project python "旧 规则/codex_call.py" models', True),
    ('pwd && ./current/codex_call.py models', False),
    ('python3 /missing/codex_call.py models', False),
    ('echo "旧 规则/codex_call.py"', False),
    ('pwd && python3 "旧 规则/codex_call.py" models', True),
])
def test_bash(policy_file, tmp_path, command, denied):
    for directory, contents in [("旧 规则", "# 旧版\n"), ("current", "POLICY_TO_MECH = {}\n")]:
        path = tmp_path / directory
        path.mkdir()
        (path / "codex_call.py").write_text(contents, encoding="utf-8")
    event = {"tool_name": "Bash", "cwd": str(tmp_path), "tool_input": {"command": command}}
    reason = agent_gate.denial(event)
    if denied:
        assert reason.startswith("D5")
        assert "旧 规则/codex_call.py" in reason
    else:
        assert reason is None


@pytest.mark.parametrize(("command", "child", "denied"), [
    ("python3 {script} tui --as think --prompt x", True, True),
    ("pwd && uv run --no-project python3 -I {script} tui --as=code", True, True),
    ("{script} claude-tui --as review_a", True, True),
    ("python3 {script} tui --as cx_explore", True, False),
    ("python3 {script} claude-tui --as=explore", True, False),
    ("python3 {script} tui --as think", False, False),
    ("python3 {script} collect --call x", True, False),
    ("python3 {script} tui --prompt x", True, False),
    ("python3 {script} models", True, False),
    ("python3 {script} verify --call x", True, False),
    ("python3 {script} close --call x", True, False),
])
def test_bash_launcher_hook(policy_file, tmp_path, command, child, denied):
    hook = Path(agent_gate.__file__).resolve()
    script = shlex.quote(str(hook.with_name("codex_call.py")))
    event = {
        "hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(tmp_path),
        "tool_input": {"command": command.format(script=script)},
    }
    if child:
        event.update(agent_id="a1", agent_type="general-purpose")
    result = subprocess.run(
        [sys.executable, "-I", str(hook)],
        input=json.dumps(event), text=True, capture_output=True, check=True,
    )
    assert result.stderr == ""
    if denied:
        output = json.loads(result.stdout)["hookSpecificOutput"]
        assert output["permissionDecision"] == "deny"
        assert output["permissionDecisionReason"].startswith("D3：子代理只能调用探索角色（Luna 或 Haiku）")
    else:
        assert result.stdout == ""


@pytest.mark.parametrize("command", [
    "cd {repo} && python3 scripts/codex_call.py tui --as think",
    "cd {scripts} && python3 codex_call.py tui --as code",
])
def test_bash_launcher_d3_after_cd(policy_file, command):
    scripts = Path(agent_gate.__file__).resolve().parent
    event = {
        "tool_name": "Bash", "cwd": "/tmp", "agent_id": "a1",
        "tool_input": {"command": command.format(
            repo=shlex.quote(str(scripts.parent)), scripts=shlex.quote(str(scripts)),
        )},
    }
    assert agent_gate.denial(event).startswith("D3：")


def test_bash_launcher_uses_project_from_hook_cwd(policy_file, tmp_path):
    policy = json.loads(policy_file.read_text(encoding="utf-8"))
    policy["layers"]["projects"]["robomme2"]["think"] = {"m": "codex:luna", "e": "high"}
    policy_file.write_text(json.dumps(policy), encoding="utf-8")
    repo = tmp_path / "RoboMME-2-v3"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    script = shlex.quote(str(Path(agent_gate.__file__).resolve().with_name("codex_call.py")))
    event = {
        "tool_name": "Bash", "cwd": str(repo), "agent_id": "a1",
        "tool_input": {"command": f"python3 {script} tui --as think"},
    }
    assert agent_gate.denial(event) is None
    event["cwd"] = str(tmp_path)
    assert agent_gate.denial(event).startswith("D3：")


@pytest.mark.parametrize("contents", [None, "{", "{}"])
def test_unreadable_policy_is_silent(tmp_path, monkeypatch, contents):
    path = tmp_path / "policy.json"
    monkeypatch.setenv("AGENT_POLICY_FILE", str(path))
    if contents is not None:
        path.write_text(contents, encoding="utf-8")
    script = tmp_path / "codex_call.py"
    script.touch()
    assert agent_gate.denial({"tool_name": "Agent", "tool_input": {}}) is None
    assert agent_gate.denial({
        "tool_name": "Bash", "cwd": str(tmp_path),
        "tool_input": {"command": "python3 codex_call.py models"},
    }) is None


@pytest.mark.parametrize(("tool", "request_fields", "expected"), [
    ("Agent", {}, "D1"),
    ("Agent", {"model": "haiku", "effort": "high"}, None),
    ("Workflow", {"script": "agent(...)"}, None),
    ("Read", {}, None),
])
def test_hook_protocol(policy_file, tmp_path, tool, request_fields, expected):
    event = {"tool_name": tool, "cwd": str(tmp_path), "tool_input": request_fields}
    result = subprocess.run(
        [sys.executable, str(Path(agent_gate.__file__).resolve())],
        input=json.dumps(event), text=True, capture_output=True, check=True,
    )
    assert result.stderr == ""
    if expected is None:
        assert result.stdout == ""
    else:
        output = json.loads(result.stdout)["hookSpecificOutput"]
        assert output["hookEventName"] == "PreToolUse"
        assert output["permissionDecision"] == "deny"
        assert output["permissionDecisionReason"].startswith(expected)


def assert_isolated_hook_denies(command, cwd, *, shell=False):
    event = {
        "tool_name": "Agent",
        "cwd": str(cwd),
        "tool_input": {"model": "haiku", "effort": "medium"},
    }
    result = subprocess.run(
        command, cwd=cwd, shell=shell, input=json.dumps(event),
        text=True, capture_output=True, check=True,
    )
    assert result.stderr == ""
    output = json.loads(result.stdout)["hookSpecificOutput"]
    assert output["hookEventName"] == "PreToolUse"
    assert output["permissionDecision"] == "deny"
    assert output["permissionDecisionReason"].startswith("D2")


def test_isolated_hook(policy_file, tmp_path):
    script = Path(agent_gate.__file__).resolve()
    assert_isolated_hook_denies(["python3", "-I", str(script)], tmp_path)


def test_hook_settings_template(policy_file, tmp_path):
    root = Path(agent_gate.__file__).resolve().parents[1]
    template = root / "templates" / "agent_gate.settings.json"
    settings = json.loads(template.read_text(encoding="utf-8"))
    (entry,) = settings["hooks"]["PreToolUse"]
    assert entry["matcher"] == "Agent|Task|Bash"
    (hook,) = entry["hooks"]
    assert hook["type"] == "command"
    assert hook["command"] == 'python3 -I "$AGENTMETARULES_ROOT/scripts/agent_gate.py"'
    command = hook["command"].replace("$AGENTMETARULES_ROOT", str(root))
    assert_isolated_hook_denies(command, tmp_path, shell=True)
