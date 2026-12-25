"""`manage_modules.sh start` on a database that Odoo has not set up yet.

The Linux bootstrap creates an empty `odoo<v>` database. Odoo sets up only a database it creates itself, so a
plain start answered every page with 500 (`relation "ir_module_module" does not exist`).
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# Stands in for the PostgreSQL server: FAKE_DB is ready, empty, other, missing or down.
FAKE_PSYCOPG2 = '''
import os
class OperationalError(Exception):
    pass
class _Cursor:
    def execute(self, query, args=None):
        self.query = query
    def fetchone(self):
        db = os.environ["FAKE_DB"]
        if "to_regclass" in self.query:
            return (db == "ready",)
        return (0 if db == "empty" else 7,)
class _Connection:
    def cursor(self):
        return _Cursor()
    def close(self):
        pass
def connect(**kwargs):
    with open(os.environ["FAKE_CONNECT_LOG"], "w") as f:
        f.write(repr(sorted(kwargs.items())))
    if os.environ["FAKE_DB"] == "missing":
        raise OperationalError('FATAL:  database "odoo19" does not exist')
    if os.environ["FAKE_DB"] == "down":
        raise OperationalError("connection refused")
    return _Connection()
'''


def start(tmp_path, db):
    odoo = tmp_path / "19.0"
    venv_bin = odoo / ".venv" / "bin"
    venv_bin.mkdir(parents=True)
    (venv_bin / "activate").write_text("")
    python = venv_bin / "python"
    # `-c` is the setuptools check, which is not what this test is about.
    python.write_text(f'#!/bin/bash\n[ "$1" = "-c" ] && exit 0\nexec "{sys.executable}" "$@"\n')
    python.chmod(0o755)
    odoo_bin = odoo / "odoo-bin"
    odoo_bin.write_text('#!/bin/bash\nprintf "%s\\n" "$*" > "$ODOO_ARGS_LOG"\n')
    odoo_bin.chmod(0o755)
    (tmp_path / "extra-19").mkdir()
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "odoo.conf.19").write_text(
        "[options]\ndb_host = 127.0.0.1\ndb_port = 5440\ndb_user = odoo\ndb_password = p%w=x\nhttp_port = 58119\n")
    script = tmp_path / "manage_modules.sh"
    script.write_text((ROOT / "odoo_local_setup" / "manage_modules.sh").read_text())
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / "psycopg2.py").write_text(FAKE_PSYCOPG2)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ODOO", "PG", "COMPOSE"))}
    env.update({"WORKSPACE_PATH": str(tmp_path), "ODOO_VERSION": "19", "PYTHONPATH": str(fake), "FAKE_DB": db,
                "FAKE_CONNECT_LOG": str(tmp_path / "connect.log"), "ODOO_ARGS_LOG": str(tmp_path / "args.log")})
    proc = subprocess.run(["bash", str(script), "start"], env=env, cwd=tmp_path, capture_output=True, text=True)
    args = tmp_path / "args.log"
    return proc, args.read_text().split() if args.exists() else None


def test_start_sets_up_an_empty_database(tmp_path):
    proc, args = start(tmp_path, "empty")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert args[args.index("-i") + 1] == "base"
    assert "first start" in proc.stdout.lower()


@pytest.mark.parametrize("db", ["ready", "missing", "down"])
def test_start_is_unchanged_otherwise(tmp_path, db):
    """Ready needs nothing, Odoo creates and sets up a missing one, and reports an unreachable server itself."""
    proc, args = start(tmp_path, db)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "-i" not in args and "-d" in args


def test_start_never_installs_odoo_into_another_programs_database(tmp_path):
    proc, args = start(tmp_path, "other")
    assert proc.returncode != 0
    assert args is None
    assert "odoo19" in proc.stdout and "not an Odoo database" in proc.stdout


def test_the_check_uses_the_workspace_config_and_never_prints_the_password(tmp_path):
    proc, _ = start(tmp_path, "empty")
    seen = (tmp_path / "connect.log").read_text()
    for value in ("'127.0.0.1'", "5440", "'odoo19'", "'p%w=x'"):
        assert value in seen
    assert "p%w=x" not in proc.stdout + proc.stderr
