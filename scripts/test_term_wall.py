"""在独立套接字上短测终端墙的启停和只读 HTTP 接口。"""

import errno
import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time

import pytest


ROOT = Path(__file__).resolve().parents[1]
WALL = ROOT / "tools" / "term_wall" / "wall.py"
ENSURE = ROOT / "scripts" / "term_wall_ensure.sh"
SESSION = "cc-apl-wall"


@pytest.fixture
def wall_env(tmp_path):
    with socket.socket() as probe:
        try:
            probe.bind(("0.0.0.0", 18218))
        except OSError as error:
            if error.errno != errno.EADDRINUSE:
                raise
            probe.bind(("0.0.0.0", 0))
        port = probe.getsockname()[1]

    token = "apl-s4-test-token"
    token_file = tmp_path / "token file.txt"
    token_file.write_text(f"  {token}\n")
    env = dict(
        os.environ,
        TERM_WALL_PORT=str(port),
        TERM_WALL_TOKEN_FILE=str(token_file),
        TERM_WALL_SESSION=SESSION,
        TERM_WALL_LOG=str(tmp_path / "wall.log"),
        TERM_WALL_TMUX_SOCKET="apl-s4-test",
        # macOS 的 Unix 套接字路径限 104 字节，tmux 套接字放进 /tmp 下的短目录。
        TMUX_TMPDIR=tempfile.mkdtemp(prefix="tw", dir="/tmp"),
    )
    tmux = ["tmux", "-L", env["TERM_WALL_TMUX_SOCKET"]]
    try:
        yield env, tmux, port, token
    finally:
        for session in (SESSION, "cc-claude-color"):
            subprocess.run(
                [*tmux, "kill-session", "-t", f"={session}"],
                env=env, capture_output=True, timeout=5,
            )
        shutil.rmtree(env["TMUX_TMPDIR"], ignore_errors=True)


def request(port, path):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def process_tree_commands(pid):
    """用 ps 列出 pid 及其全部子孙进程的命令行（Linux 与 macOS 通用）。"""
    rows = subprocess.check_output(
        ["ps", "-ax", "-o", "pid=,ppid=,command="], text=True, timeout=5
    ).splitlines()
    table = {}
    for row in rows:
        child, parent, command = (row.split(None, 2) + [""])[:3]
        table[child] = (parent, command)
    wanted, frontier = {str(pid)}, [str(pid)]
    while frontier:
        current = frontier.pop()
        for child, (parent, _) in table.items():
            if parent == current and child not in wanted:
                wanted.add(child)
                frontier.append(child)
    return [table[p][1] for p in wanted if p in table]


def listening(port):
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def without_ss_path(tmp_path):
    """造一个不含 ss 的 PATH：把原 PATH 里除 ss 外要用到的命令软链进来。"""
    bin_dir = tmp_path / "bin_no_ss"
    bin_dir.mkdir()
    for name in ("bash", "tmux", "python3", "lsof", "hostname", "uname",
                 "dirname", "sleep", "mktemp", "mkdir", "mv", "tee"):
        found = shutil.which(name)
        if found:
            (bin_dir / name).symlink_to(found)
    return str(bin_dir)


@pytest.fixture(params=["default", "lsof"])
def wall_env_variant(request, wall_env, tmp_path):
    env, tmux, port, token = wall_env
    if request.param == "lsof":
        if not shutil.which("lsof"):
            pytest.skip("本机没有 lsof")
        env = dict(env, PATH=without_ss_path(tmp_path))
    return env, tmux, port, token


def test_wall_start_and_restart(wall_env_variant):
    env, tmux, port, token = wall_env_variant

    def run_tmux(*args):
        return subprocess.check_output([*tmux, *args], env=env, text=True, timeout=5)

    def ensure():
        result = subprocess.run(
            [ENSURE, "--print-url"], env=env, capture_output=True, text=True, timeout=12
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert result.stdout.splitlines() == [
            f"TERM_WALL=OK url=http://{hostname}:{port}/{token}/?pat=cc-"
        ]
        return run_tmux("display-message", "-p", "-t", f"{SESSION}:", "#{pane_pid}").strip()

    hostname = subprocess.check_output(["hostname", "-f"], text=True).strip()
    run_tmux(
        "new-session", "-d", "-s", "cc-claude-color",
        "bash", "-c", r"printf '\033[31m彩色终端\033[0m\n'; exec sleep 60",
    )
    pid = ensure()
    assert ensure() == pid

    cmdlines = process_tree_commands(pid)
    assert any(
        line.split()[:2] == ["python3", "-I"] and str(WALL) in line for line in cmdlines
    )
    assert all(token not in line for line in cmdlines)

    status, page = request(port, f"/{token}/")
    assert status == 200
    assert b"height:70vh;background:#fff" in page
    assert b'id="f" value="cc-"' in page
    status, body = request(port, f"/{token}/api")
    assert status == 200
    panes = {pane["name"]: pane["text"] for pane in json.loads(body)}
    assert "\x1b[31m彩色终端" in panes["cc-claude-color"]
    assert request(port, "/wrong-token/")[0] in (403, 404)

    run_tmux("kill-session", "-t", f"={SESSION}")
    deadline = time.monotonic() + 3
    while listening(port):
        assert time.monotonic() < deadline, "测试墙退出后端口仍在监听"
        time.sleep(0.05)
    run_tmux("new-session", "-d", "-s", SESSION, "sleep", "60")
    assert ensure() != pid
    assert request(port, f"/{token}/")[0] == 200


def test_wall_does_not_send_keys():
    assert "send-keys" not in WALL.read_text()
