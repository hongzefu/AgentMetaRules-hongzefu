import hashlib
import json
from pathlib import Path
import subprocess

import pytest

import policy_sync as sync


@pytest.fixture
def policy_files(tmp_path, monkeypatch):
    page = {
        "docs": {
            "policy/default": {
                "version": 9,
                "data": {"roles": {
                    "code": {"m": "codex:sol", "e": "medium"},
                    "cx_explore": {"m": "codex:luna", "e": "high"},
                }},
            },
            "policy/proj-robomme2": {
                "version": 5,
                "data": {"roles": {"code": {"m": "claude:opus", "e": "low"}}},
            },
        },
    }
    page_path = tmp_path / "page.json"
    page_path.write_text(json.dumps(page), encoding="utf-8")
    policy_path = tmp_path / "model-policy.json"
    monkeypatch.setenv("AGENT_POLICY_FILE", str(policy_path))
    monkeypatch.chdir(tmp_path)
    assert sync.main(["write", "--input", str(page_path)]) == 0
    return page_path, policy_path


@pytest.mark.parametrize(("revision", "exit_code", "status"), [(9, 0, "OK"), (10, 3, "DRIFT")])
def test_check(policy_files, capsys, revision, exit_code, status):
    capsys.readouterr()
    assert sync.main(["check", "--page-rev", f"policy/default={revision},policy/proj-robomme2=5"]) == exit_code
    assert capsys.readouterr().out == f"POLICY_SYNC={status} version=1\n"


@pytest.mark.parametrize(("contents", "reason"), [
    (None, "policy_missing"),
    ("{", "policy_corrupt"),
    ("{}", "policy_invalid:schema"),
])
def test_bad_policy(tmp_path, monkeypatch, contents, reason):
    path = tmp_path / "bad.json"
    if contents is not None:
        path.write_text(contents, encoding="utf-8")
    monkeypatch.setenv("AGENT_POLICY_FILE", str(path))
    with pytest.raises(sync.PolicyError) as error:
        sync.resolve("code")
    assert error.value.reason == reason


@pytest.mark.parametrize(("doc", "role", "model"), [
    ("policy/default", "code", "claude:haiku"),
    ("policy/proj-robomme2", "code", "codex:luna"),
    ("policy/default", "cx_explore", "codex:sol"),
])
def test_write_rejects_wrong_effort(policy_files, tmp_path, capsys, doc, role, model):
    source, destination = policy_files
    before = destination.read_bytes()
    page = json.loads(source.read_text(encoding="utf-8"))
    page["docs"][doc]["data"]["roles"][role] = {"m": model, "e": "medium"}
    source.write_text(json.dumps(page), encoding="utf-8")
    new_path = tmp_path / "new.json"
    assert sync.main(["write", "--input", str(source), "--out", str(new_path)]) == 2
    assert not new_path.exists()
    assert sync.main(["write", "--input", str(source)]) == 2
    assert destination.read_bytes() == before
    assert "e_must_be_high" in capsys.readouterr().err


def test_write_version_and_supplemental_roles(policy_files):
    source, destination = policy_files
    initial = sync.load_policy(destination)
    assert initial["source"] == sync.SOURCE
    assert initial["page_rev"] == {"policy/default": 9, "policy/proj-robomme2": 5}
    assert initial["layers"]["machines"] == {}
    for role, value in sync.SUPPLEMENTAL_ROLES.items():
        assert initial["layers"]["default"][role] == value
    initial["layers"]["default"]["chat"]["e"] = "high"
    initial["layers"]["default"]["draw_cx"]["e"] = "high"
    destination.write_text(json.dumps(initial), encoding="utf-8")
    page = json.loads(source.read_text(encoding="utf-8"))
    page["docs"]["policy/default"]["data"]["roles"]["chat"] = {"m": "codex:sol", "e": "low"}
    source.write_text(json.dumps(page), encoding="utf-8")

    assert sync.main(["write", "--input", str(source)]) == 0
    updated = sync.load_policy(destination)
    assert updated["version"] == 2
    assert updated["layers"]["default"]["chat"] == {"m": "codex:sol", "e": "low"}
    assert updated["layers"]["default"]["draw_cx"] == {"m": "codex:astra", "e": "high"}


def test_layer_order(policy_files):
    _, path = policy_files
    policy = sync.load_policy(path)
    policy["layers"]["machines"]["test"] = {
        "code": {"m": "codex:astra", "e": "ultra"},
        "observe": {"m": "codex:sol", "e": "high"},
    }
    path.write_text(json.dumps(policy), encoding="utf-8")
    assert sync.resolve("code", machine_key="other", project="other")["family"] == "sol"
    assert sync.resolve("code", machine_key="test", project="other")["family"] == "astra"
    assert sync.resolve("code", machine_key="test", project="robomme2")["family"] == "opus"
    assert sync.resolve("observe", machine_key="test", project="robomme2")["effort"] == "high"
    with pytest.raises(sync.PolicyError, match="^unknown_role$"):
        sync.resolve("observe", machine_key="other", project="robomme2")


@pytest.mark.parametrize(("directory", "is_repo", "expected"), [
    ("RoboMME-2-v3", True, "robomme2"),
    ("other", True, None),
    ("RoboMME-2-v3", False, None),
])
def test_project_for(tmp_path, monkeypatch, directory, is_repo, expected):
    target = tmp_path / directory
    target.mkdir()
    if is_repo:
        subprocess.run(["git", "init", "-q", str(target)], check=True)
    monkeypatch.chdir(tmp_path)
    assert sync.project_for(target) == expected


def test_project_mapping(policy_files, tmp_path, monkeypatch):
    repo = tmp_path / "RoboMME-2-v3"
    nested = repo / "nested"
    nested.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    monkeypatch.chdir(nested)
    assert sync.resolve("code")["family"] == "opus"
    other = tmp_path / "other"
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    monkeypatch.chdir(other)
    assert sync.resolve("code")["family"] == "sol"


def test_machine_selection(tmp_path, monkeypatch):
    monkeypatch.setattr(sync, "RULES_ROOT", tmp_path)
    monkeypatch.setattr(sync.socket, "gethostname", lambda: "host-123")
    monkeypatch.delenv("AGENTMETARULES_MACHINE", raising=False)
    (tmp_path / "sync-targets.json").write_text(
        json.dumps({"machines": {"host": {}, "host-12": {}, "host-123": "说明"}}),
        encoding="utf-8",
    )
    assert sync.detect_machine() == "host-12"
    monkeypatch.setenv("AGENTMETARULES_MACHINE", "host")
    assert sync.detect_machine() == "host"


def test_digest_and_json_table(policy_files, capsys):
    _, path = policy_files
    policy = sync.load_policy(path)
    canonical = json.dumps(policy, sort_keys=True, separators=(",", ":"))
    expected = "sha256:" + hashlib.sha256(canonical.encode()).hexdigest()
    assert sync.resolve("code")["digest"] == expected
    path.write_text(canonical, encoding="utf-8")
    capsys.readouterr()
    assert sync.main(["show", "--project", "robomme2", "--json"]) == 0
    table = json.loads(capsys.readouterr().out)
    assert table["code"] == sync.resolve("code", project="robomme2")
    assert all(row["digest"] == expected for row in table.values())
    assert set(table) == set(policy["layers"]["default"])


def test_render(policy_files, tmp_path):
    output = tmp_path / "agents"
    assert sync.main(["render-codex-agents", "--out", str(output)]) == 0
    checked_in = Path(sync.__file__).resolve().parents[1] / "codex/aspen/agents"
    assert sorted(path.name for path in output.iterdir()) == ["default.toml", "explorer.toml"]
    for name in ("default.toml", "explorer.toml"):
        assert (output / name).read_bytes() == (checked_in / name).read_bytes()
