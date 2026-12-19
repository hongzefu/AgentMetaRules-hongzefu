"""在独立套接字上短测终端墙的启停和只读 HTTP 接口。"""

import errno
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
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
        TMUX_TMPDIR=str(tmp_path),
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


def request(port, path):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def test_wall_start_and_restart(wall_env):
    env, tmux, port, token = wall_env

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

    children = Path(f"/proc/{pid}/task/{pid}/children").read_text().split()
    cmdlines = [Path(f"/proc/{child}/cmdline").read_bytes() for child in [pid, *children]]
    assert any(b"python3\0-I\0" in line and os.fsencode(WALL) in line for line in cmdlines)
    assert all(token.encode() not in line for line in cmdlines)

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
    while subprocess.check_output(
        ["ss", "-H", "-ltn", f"sport = :{port}"], text=True, timeout=3
    ).strip():
        assert time.monotonic() < deadline, "测试墙退出后端口仍在监听"
        time.sleep(0.05)
    run_tmux("new-session", "-d", "-s", SESSION, "sleep", "60")
    assert ensure() != pid
    assert request(port, f"/{token}/")[0] == 200


def test_wall_does_not_send_keys():
    assert "send-keys" not in WALL.read_text()
