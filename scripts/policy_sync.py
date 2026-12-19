#!/usr/bin/env python3
"""同步页面策略，并为启动器、钩子和 Workflow 解析角色。"""

import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from zoneinfo import ZoneInfo


RULES_ROOT = Path(__file__).resolve().parents[1]
SOURCE = {
    "artifact": "b666e2cb-661d-4dab-86e5-d809f78b5066",
    "docs": ["policy/default", "policy/proj-robomme2"],
}
PROJECT_NAMES = {"RoboMME-2-v3": "robomme2"}
FAMILIES = {
    "claude": {"opus", "sonnet", "haiku", "fable"},
    "codex": {"sol", "astra", "luna"},
}
EFFORTS = {"low", "medium", "high", "xhigh", "ultra"}
HIGH_ROLES = {"explore", "research", "research_web", "cx_explore", "cx_web"}
HIGH_MODELS = {"claude:haiku", "codex:luna"}
SUPPLEMENTAL_ROLES = {
    "chat": {"m": "codex:astra", "e": "medium"},
    "draw_cx": {"m": "codex:astra", "e": "medium"},
    "review_plan_cx": {"m": "codex:sol", "e": "medium"},
}


class PolicyError(Exception):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def policy_path() -> Path:
    override = os.environ.get("AGENT_POLICY_FILE")
    return Path(override) if override else RULES_ROOT / "policy/model-policy.json"


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise PolicyError("policy_missing") from exc
    except (OSError, ValueError) as exc:
        raise PolicyError("policy_corrupt") from exc


def required(mapping, key, expected_type, prefix=""):
    if not isinstance(mapping, dict) or type(mapping.get(key)) is not expected_type:
        raise PolicyError(f"policy_invalid:{prefix}{key}")
    return mapping[key]


def validate(policy: dict) -> None:
    if required(policy, "schema", int) != 1:
        raise PolicyError("policy_invalid:schema")
    if required(policy, "version", int) < 1:
        raise PolicyError("policy_invalid:version")
    page_rev = required(policy, "page_rev", dict)
    source = required(policy, "source", dict)
    required(policy, "synced_at", str)
    required(source, "artifact", str, "source.")
    required(source, "docs", list, "source.")
    for doc in SOURCE["docs"]:
        required(page_rev, doc, int, "page_rev.")

    layers = required(policy, "layers", dict)
    role_tables = {"default": required(layers, "default", dict, "layers.")}
    for layer in ("machines", "projects"):
        if layer in layers:
            entries = required(layers, layer, dict, "layers.")
            for key in entries:
                prefix = f"layers.{layer}."
                role_tables[f"{layer}.{key}"] = required(entries, key, dict, prefix)
    for layer, roles in role_tables.items():
        for role, entry in roles.items():
            prefix = f"layers.{layer}.{role}."
            model = required(entry, "m", str, prefix)
            effort = required(entry, "e", str, prefix)
            host, _, family = model.partition(":")
            if host not in FAMILIES or family not in FAMILIES[host]:
                raise PolicyError(f"policy_invalid:{prefix}m")
            if effort not in EFFORTS:
                raise PolicyError(f"policy_invalid:{prefix}e")
            if (role in HIGH_ROLES or model in HIGH_MODELS) and effort != "high":
                raise PolicyError(f"policy_invalid:{prefix}e_must_be_high")


def load_policy(path: Path | None = None) -> dict:
    policy = read_json(path if path is not None else policy_path())
    validate(policy)
    return policy


def detect_machine() -> str | None:
    forced = os.environ.get("AGENTMETARULES_MACHINE")
    if forced:
        return forced
    machines = read_json(RULES_ROOT / "sync-targets.json")["machines"]
    hostname = socket.gethostname()
    keys = [
        key for key, entry in machines.items()
        if not key.startswith("_") and isinstance(entry, dict) and hostname.startswith(key)
    ]
    return max(keys, key=len, default=None)


def project_for(cwd: str | os.PathLike[str]) -> str | None:
    result = subprocess.run(
        ["git", "-C", cwd, "rev-parse", "--show-toplevel"],
        capture_output=True, text=True, check=False,
    )
    if result.returncode:
        return None
    return PROJECT_NAMES.get(Path(result.stdout.strip()).name)


def detect_project() -> str | None:
    return project_for(os.getcwd())


def _resolve_table(policy: dict, machine_key: str | None, project: str | None) -> dict:
    layers = policy["layers"]
    roles = dict(layers["default"])
    machines = layers.get("machines", {})
    if machines:
        key = detect_machine() if machine_key is None else machine_key
        roles.update(machines.get(key, {}))
    projects = layers.get("projects", {})
    if projects:
        name = detect_project() if project is None else project
        roles.update(projects.get(name, {}))

    canonical = json.dumps(policy, sort_keys=True, separators=(",", ":"))
    digest = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    resolved = {}
    for role, entry in roles.items():
        host, family = entry["m"].split(":")
        resolved[role] = {
            "role": role, "host": host, "family": family, "effort": entry["e"],
            "version": policy["version"], "digest": digest,
        }
    return resolved


def resolve(role: str, *, machine_key: str | None = None, project: str | None = None) -> dict:
    roles = _resolve_table(load_policy(), machine_key, project)
    if role not in roles:
        raise PolicyError("unknown_role")
    return roles[role]


def cmd_check(args) -> int:
    policy = load_policy()
    try:
        revisions = {}
        for pair in args.page_rev.split(","):
            doc, value = pair.split("=", 1)
            revisions[doc] = int(value)
    except ValueError as exc:
        raise PolicyError("policy_invalid:page_rev_argument") from exc
    matches = revisions == policy["page_rev"]
    status = "OK" if matches else "DRIFT"
    print(f"POLICY_SYNC={status} version={policy['version']}")
    return 0 if matches else 3


def cmd_write(args) -> int:
    page = read_json(args.input)
    docs = required(page, "docs", dict)
    revisions = {}
    tables = {}
    for doc in SOURCE["docs"]:
        item = required(docs, doc, dict, "docs.")
        revisions[doc] = required(item, "version", int, f"docs.{doc}.")
        data = required(item, "data", dict, f"docs.{doc}.")
        tables[doc] = required(data, "roles", dict, f"docs.{doc}.data.")

    destination = args.out if args.out is not None else policy_path()
    baseline = destination if destination.exists() else policy_path()
    previous = load_policy(baseline) if baseline.exists() else None
    old_defaults = previous["layers"]["default"] if previous else {}
    defaults = {
        role: old_defaults.get(role, value) for role, value in SUPPLEMENTAL_ROLES.items()
    }
    defaults.update(tables["policy/default"])
    projects = {
        doc.removeprefix("policy/proj-"): roles
        for doc, roles in tables.items() if doc.startswith("policy/proj-")
    }
    policy = {
        "schema": 1,
        "version": previous["version"] + 1 if previous else 1,
        "page_rev": revisions,
        "synced_at": datetime.now(ZoneInfo("America/New_York")).isoformat(timespec="seconds"),
        "source": SOURCE,
        "layers": {"default": defaults, "machines": {}, "projects": projects},
    }
    validate(policy)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(policy, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"POLICY_WRITE=OK version={policy['version']}")
    return 0


def cmd_show(args) -> int:
    if args.json:
        roles = _resolve_table(load_policy(), args.machine, args.project)
        print(json.dumps(roles, ensure_ascii=False, sort_keys=True))
    else:
        if args.role is None:
            raise PolicyError("unknown_role")
        entry = resolve(args.role, machine_key=args.machine, project=args.project)
        print(f"{entry['role']} {entry['host']}:{entry['family']} {entry['effort']}")
    return 0


def cmd_validate(args) -> int:
    policy = load_policy(args.file)
    print(f"POLICY_VALIDATE=OK version={policy['version']}")
    return 0


def cmd_render_codex_agents(args) -> int:
    effort = resolve("cx_explore", machine_key="", project="")["effort"]
    model_lines = f'model = "gpt-6-luna"\nmodel_reasoning_effort = "{effort}"\n'
    explorer = (
        'name = "explorer"\n'
        'description = "只读快速探索代理，负责定位文件、调用链、配置来源、依赖和可复核事实。"\n'
        + model_lines
        + 'sandbox_mode = "read-only"\n'
        'developer_instructions = """\n'
        '保持只读。优先使用 rg 与定向读取，追踪真实执行路径与值的来源，给出文件和稳定符号锚点。'
        '不得修改文件、提出无证据结论、提交或推送；用简体中文交回精炼证据。\n"""\n'
    )
    default = (
        'name = "default"\n'
        'description = "Aspen 上未写 agent_type 时的兜底子代理，固定 Luna 做只读探索；'
        '要 Sol 必须显式写 planner、reviewer、tester 或 worker（2026-12-17）。"\n'
        + model_lines
        + 'developer_instructions = """\n'
        '遵守父会话、项目 AGENTS.md 和用户当前指令。承担无法归入专门角色的复杂任务，保持范围明确，'
        '交回结论、证据、验证结果和未解决事项。不得静默切换模型。\n"""\n'
    )
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "explorer.toml").write_text(explorer, encoding="utf-8")
    (args.out / "default.toml").write_text(default, encoding="utf-8")
    print("POLICY_RENDER=OK files=2")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    check = commands.add_parser("check")
    check.add_argument("--page-rev", required=True)
    check.set_defaults(handler=cmd_check)
    write = commands.add_parser("write")
    write.add_argument("--input", required=True, type=Path)
    write.add_argument("--out", type=Path)
    write.set_defaults(handler=cmd_write)
    show = commands.add_parser("show")
    show.add_argument("--as", dest="role")
    show.add_argument("--project")
    show.add_argument("--machine")
    show.add_argument("--json", action="store_true")
    show.set_defaults(handler=cmd_show)
    validator = commands.add_parser("validate")
    validator.add_argument("--file", type=Path)
    validator.set_defaults(handler=cmd_validate)
    render = commands.add_parser("render-codex-agents")
    render.add_argument("--out", required=True, type=Path)
    render.set_defaults(handler=cmd_render_codex_agents)
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except PolicyError as exc:
        print(exc.reason, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
