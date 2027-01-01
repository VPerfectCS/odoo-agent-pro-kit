"""`manage_modules.sh ensure` and the `TEST RESULT:` line, which ProKit Studio and agents rely on.

Found 2027-01-01 on a customer's first setup: both lived only in one local workspace copy, so the published
kit answered `Unknown command: ensure` although ProKit and its setup prompt call it.
"""
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "odoo_local_setup" / "manage_modules.sh"

FAKE_PSYCOPG2 = '''
import os
class OperationalError(Exception):
    pass
class _Cursor:
    def execute(self, query, args=None):
        self.query = query
    def fetchone(self):
        ready = os.path.exists(os.environ["FAKE_READY"])
        return (ready,) if "to_regclass" in self.query else (0,)
class _Connection:
    def cursor(self):
        return _Cursor()
    def close(self):
        pass
def connect(**kwargs):
    return _Connection()
'''

# Like Odoo: the port opens first, a first start (-i base) fills the database later; before that, 500.
FAKE_ODOO = '''
import http.server, os, sys, threading, time
ready = os.environ["FAKE_READY"]
with open(os.environ["FAKE_ARGS"], "a") as f:
    f.write(" ".join(sys.argv[1:]) + "\\n")
if os.environ.get("FAKE_CRASH"):
    sys.exit(1)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        code = 200 if os.path.exists(ready) else 500
        if code == 500:
            open(ready + ".asked-too-early", "w").close()
        self.send_response(code); self.end_headers()
    def log_message(self, *a):
        pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", int(os.environ["FAKE_PORT"])), H)
with open(os.environ["FAKE_PID"], "w") as f:
    f.write(str(os.getpid()))
threading.Timer(3, lambda: open(ready, "w").close()).start()
srv.serve_forever()
'''


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def ws(tmp_path):
    """A workspace with a stand-in Odoo; yields (run, env, path) and stops what was started."""
    port = free_port()
    odoo = tmp_path / "19.0"
    venv = odoo / ".venv" / "bin"
    venv.mkdir(parents=True)
    (venv / "activate").write_text("")
    (venv / "python").write_text(f'#!/bin/bash\n[ "$1" = "-c" ] && exit 0\nexec "{sys.executable}" "$@"\n')
    (venv / "python").chmod(0o755)
    (tmp_path / "odoo.py").write_text(FAKE_ODOO)
    (odoo / "odoo-bin").write_text(f'#!/bin/bash\nexec "{sys.executable}" "{tmp_path}/odoo.py" "$@"\n')
    (odoo / "odoo-bin").chmod(0o755)
    (tmp_path / "extra-19").mkdir()
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "odoo.conf.19").write_text(f"[options]\nhttp_port = {port}\n")
    (tmp_path / "manage_modules.sh").write_text(SCRIPT.read_text())
    (tmp_path / "fake").mkdir()
    (tmp_path / "fake" / "psycopg2.py").write_text(FAKE_PSYCOPG2)
    # No MCP launcher here: HOME and the kit path point at nothing.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ODOO", "PG", "COMPOSE"))}
    env.update(WORKSPACE_PATH=str(tmp_path), ODOO_VERSION="19", PYTHONPATH=str(tmp_path / "fake"), HOME=str(tmp_path),
               FAKE_READY=str(tmp_path / "ready"), FAKE_ARGS=str(tmp_path / "args"), FAKE_PID=str(tmp_path / "pid"),
               FAKE_PORT=str(port), ODOO_ENSURE_TIMEOUT="40")

    def run(*args, **extra):
        return subprocess.run(["bash", "manage_modules.sh", *args], env={**env, **extra}, cwd=tmp_path,
                              capture_output=True, text=True, timeout=90)
    yield run, env, tmp_path
    if (tmp_path / "pid").exists():
        try:
            os.kill(int((tmp_path / "pid").read_text()), signal.SIGKILL)
        except ProcessLookupError:
            pass


def test_ensure_starts_odoo_and_waits_until_it_answers(ws):
    run, env, path = ws
    out = run("ensure")
    assert out.returncode == 0, out.stdout + out.stderr
    assert f"ODOO: started on {env['FAKE_PORT']}" in out.stdout
    assert (path / "ready").exists(), "reported before the database was set up"
    assert not (path / "ready.asked-too-early").exists()
    assert "-i base" in (path / "args").read_text()
    # A second call finds it up and starts nothing.
    again = run("ensure")
    assert again.returncode == 0 and f"ODOO: up on {env['FAKE_PORT']}" in again.stdout
    assert len((path / "args").read_text().splitlines()) == 1


def test_ensure_reports_a_failed_start_at_once(ws):
    run, _, _ = ws
    began = time.time()
    out = run("ensure", FAKE_CRASH="1")
    assert out.returncode != 0 and "the start failed" in out.stdout
    assert time.time() - began < 30


def test_ensure_leaves_another_program_on_the_port_alone(ws):
    run, env, path = ws
    with socket.socket() as s:
        s.bind(("127.0.0.1", int(env["FAKE_PORT"])))
        s.listen()
        out = run("ensure", ODOO_ENSURE_TIMEOUT="1")
    assert out.returncode != 0 and "in use" in out.stdout
    assert not (path / "args").exists()


def test_ensure_is_documented():
    assert "ensure  " in subprocess.run(["bash", str(SCRIPT), "help"], capture_output=True, text=True).stdout


SUMMARY = "2027-01-01 10:00:00,000 1 INFO db odoo.tests.result: {} failed, {} error(s) of {} tests when loading database 'db'"


@pytest.mark.parametrize("lines, rc, passed", [
    ([SUMMARY.format(0, 0, 4)], 0, True),
    ([SUMMARY.format(1, 0, 4)], 1, False),
    ([SUMMARY.format(0, 2, 4)], 1, False),
    ([SUMMARY.format(0, 0, 0)], 0, False),
    ([], 0, False),
    (["1 INFO db odoo.addons.x.tests.test_y: skipped test_z : no websocket", SUMMARY.format(0, 0, 4)], 0, False),
    (["1 CRITICAL db odoo.modules: Failed to load registry", SUMMARY.format(0, 0, 4)], 0, False),
])
def test_module_tests_end_with_one_result_line(ws, lines, rc, passed):
    run, _, path = ws
    (path / "out").write_text("\n".join(lines) + "\n")
    (path / "19.0" / "odoo-bin").write_text(f'#!/bin/bash\necho "$*" > "{path}/args"\ncat "{path}/out"\nexit {rc}\n')
    out = run("test", "x,y")
    last = out.stdout.strip().splitlines()[-1]
    assert last.startswith("TEST RESULT: " + ("passed" if passed else "failed")), out.stdout
    assert (out.returncode == 0) is passed
    args = (path / "args").read_text()
    assert "-i x,y -u x,y" in args and "--test-tags /x,/y" in args
