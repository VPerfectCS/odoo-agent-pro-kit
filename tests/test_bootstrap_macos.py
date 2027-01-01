"""macOS bootstrap: ./bootstrap.sh must work on a Mac.

Found 2026-12-15 while preparing the ProKit setup video on an Intel Mac: bootstrap.sh always ran the
Linux script (apt-get, `sudo useradd odoo`, `sudo -u postgres`), and setup_local_macos.sh created no
database role and left Odoo 20 (MIN_PG_VERSION 16) on an older Homebrew PostgreSQL.
"""
from __future__ import annotations

import shutil
import socket
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MAC = REPO / "odoo_local_setup" / "setup_local_macos.sh"


def _fn(name: str) -> str:
    body = MAC.read_text()
    start = body.index(f"{name}() {{")
    return body[start:body.index("\n}\n", start) + 3]


def _fake_bin(tmp: Path, name: str, script: str) -> None:
    p = tmp / "bin" / name
    p.parent.mkdir(exist_ok=True)
    p.write_text("#!/bin/bash\n" + script)
    p.chmod(0o755)


def _fake_kit(tmp: Path) -> Path:
    kit = tmp / "kit"
    (kit / "odoo_local_setup").mkdir(parents=True)
    (kit / "context-templates").mkdir()
    shutil.copy(REPO / "bootstrap.sh", kit / "bootstrap.sh")
    for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "copilot-instructions.md"):
        (kit / "context-templates" / name).write_text(name)
    for script in ("bootstrap_odoo_env.sh", "setup_local_macos.sh"):
        p = kit / "odoo_local_setup" / script
        p.write_text(f'#!/bin/bash\necho "{script} $*" >> "{tmp}/calls"\n')
        p.chmod(0o755)
    return kit


def _run_bootstrap(tmp: Path, os_name: str, *args: str) -> list[str]:
    kit = _fake_kit(tmp)
    _fake_bin(tmp, "uname", f'echo {os_name}\n')
    env = {"PATH": f"{tmp}/bin:/usr/bin:/bin", "HOME": str(tmp)}
    subprocess.run(["bash", str(kit / "bootstrap.sh"), "--base-dir", str(tmp / "ws"), *args],
                   check=True, env=env, capture_output=True, text=True)
    return (tmp / "calls").read_text().splitlines()


def test_bootstrap_runs_macos_script_on_darwin(tmp_path):
    calls = _run_bootstrap(tmp_path, "Darwin", "--versions", "20", "--skip-db")
    assert calls == [f"setup_local_macos.sh --base-dir {tmp_path}/ws --versions 20 --skip-db"]
    assert (tmp_path / "ws" / "20_workspace" / "AGENTS.md").read_text() == "AGENTS.md"


def test_bootstrap_runs_linux_script_on_linux(tmp_path):
    calls = _run_bootstrap(tmp_path, "Linux", "--versions", "19", "--skip-deps")
    assert calls == [f"bootstrap_odoo_env.sh --base-dir {tmp_path}/ws --versions 19 --skip-deps"]


def test_macos_script_accepts_bootstrap_flags_and_has_valid_syntax():
    subprocess.run(["bash", "-n", str(MAC)], check=True)
    body = MAC.read_text()
    assert "--skip-deps)" in body and "--skip-db)" in body


def test_free_port_skips_a_listening_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        busy = s.getsockname()[1]
        out = subprocess.run(["bash", "-c", _fn("free_port") + f"\nfree_port {busy}"],
                             capture_output=True, text=True, check=True)
    assert int(out.stdout.strip()) > busy


def test_pg_container_started_when_local_server_too_old(tmp_path):
    log = tmp_path / "docker.log"
    # No container yet: `docker ps -a` lists nothing, `docker run` is recorded, pg_isready succeeds.
    _fake_bin(tmp_path, "docker", f'echo "$*" >> "{log}"\n'
              'case "$1" in ps|port) exit 0;; esac\nexit 0\n')
    script = "\n".join([
        "print_step(){ :; }; print_success(){ :; }; print_warning(){ echo WARN $1; }; print_error(){ echo ERR $1; }",
        _fn("free_port"), _fn("start_pg_container"),
        'DB_HOST=localhost; DB_PORT=5432; DB_USER=me; DB_PASSWORD=x',
        "start_pg_container 16",
        'echo "$DB_HOST $DB_PORT $DB_USER $DB_PASSWORD"',
    ])
    out = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True,
                         env={"PATH": f"{tmp_path}/bin:/usr/bin:/bin"})
    host, port, user, pw = out.stdout.strip().splitlines()[-1].split()
    assert (host, user, pw) == ("127.0.0.1", "odoo", "odoo") and int(port) >= 5440
    run = [l for l in log.read_text().splitlines() if l.startswith("run ")][0]
    assert "--name odoo-kit-pg16" in run and f"127.0.0.1:{port}:5432" in run
    assert "odoo-kit-pg16-data:/var/lib/postgresql/data" in run and "postgres:16" in run


def test_existing_pg_container_is_reused(tmp_path):
    log = tmp_path / "docker.log"
    _fake_bin(tmp_path, "docker", f'echo "$*" >> "{log}"\n'
              'case "$1" in ps) echo odoo-kit-pg16;; port) echo 127.0.0.1:5441;; esac\nexit 0\n')
    script = "\n".join([
        "print_step(){ :; }; print_success(){ :; }; print_warning(){ :; }; print_error(){ :; }",
        _fn("free_port"), _fn("start_pg_container"),
        "start_pg_container 16", 'echo "$DB_PORT"',
    ])
    out = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True,
                         env={"PATH": f"{tmp_path}/bin:/usr/bin:/bin"})
    assert out.stdout.strip().splitlines()[-1] == "5441"
    assert not any(l.startswith("run ") for l in log.read_text().splitlines())


def test_never_reuses_a_foreign_postgres_container():
    # Only the kit's own odoo-kit-pg<N> container is started or reused; other containers (client data) are never touched.
    fn = _fn("start_pg_container")
    assert 'name="odoo-kit-pg${min_pg}"' in fn
    assert "docker rm" not in fn and "docker stop" not in fn


def _kit_with_plugin(tmp: Path) -> Path:
    kit = _fake_kit(tmp)
    (kit / "plugin" / ".claude-plugin").mkdir(parents=True)
    (kit / "plugin" / ".claude-plugin" / "plugin.json").write_text("{}")
    (kit / "plugin" / ".venv").mkdir()
    (kit / "plugin" / ".venv" / "python").symlink_to("/usr/bin/python3")  # agy refuses links out of the plugin
    _fake_bin(tmp, "uname", "echo Darwin\n")
    _fake_bin(tmp, "agy", f'echo "agy $*" >> "{tmp}/agy_calls"\n'
                          f'[ -e "$3/.claude-plugin/plugin.json" ] && [ ! -e "$3/.venv" ] && echo clean >> "{tmp}/agy_calls"\n')
    return kit


def test_bootstrap_installs_kit_plugin_into_agy_from_a_clean_copy(tmp_path):
    kit = _kit_with_plugin(tmp_path)
    out = subprocess.run(["bash", str(kit / "bootstrap.sh"), "--base-dir", str(tmp_path / "ws"), "--versions", "19"],
                         check=True, env={"PATH": f"{tmp_path}/bin:/usr/bin:/bin", "HOME": str(tmp_path)},
                         capture_output=True, text=True).stdout
    calls = (tmp_path / "agy_calls").read_text().splitlines()
    assert calls[0].startswith("agy plugin install ") and calls[0].endswith("/plugin") and calls[1] == "clean"
    assert "Antigravity CLI (agy): installed above" in out


def test_skip_agent_plugins_leaves_agy_alone(tmp_path):
    kit = _kit_with_plugin(tmp_path)
    subprocess.run(["bash", str(kit / "bootstrap.sh"), "--base-dir", str(tmp_path / "ws"), "--skip-agent-plugins"],
                   check=True, env={"PATH": f"{tmp_path}/bin:/usr/bin:/bin", "HOME": str(tmp_path)},
                   capture_output=True, text=True)
    assert not (tmp_path / "agy_calls").exists()


def _ensure_db(tmp: Path, *, min_pg: str, port: int, port_set: int = 0, docker: bool = True) -> str:
    """Run ensure_db_server with the script's own psql timeout; returns what it did."""
    timeout = next(line for line in MAC.read_text().splitlines() if line.startswith("export PGCONNECT_TIMEOUT="))
    repo = tmp / "odoo-src"
    (repo / "odoo").mkdir(parents=True)
    (repo / "odoo" / "release.py").write_text(f"MIN_PG_VERSION = {min_pg}\n" if min_pg else "version = 1\n")
    _fake_bin(tmp, "docker", f"exit {0 if docker else 1}\n")
    script = "\n".join([
        "print_step(){ :; }; print_success(){ :; }; print_warning(){ echo WARN $1; }; print_error(){ echo ERR $1; }",
        "start_pg_container(){ echo container $1; }; check_postgres_version(){ :; }",
        timeout, _fn("ensure_db_server"),
        f"SKIP_DB=0; DB_HOST=127.0.0.1; DB_PORT={port}; DB_PORT_SET={port_set}; DB_USER=odoo; DB_PASSWORD=odoo",
        f'ensure_db_server "{repo}"',
    ])
    return subprocess.run(["/bin/bash", "-c", script], capture_output=True, text=True, check=True, timeout=60,
                          env={"PATH": f"{tmp}/bin:/usr/bin:/bin"}).stdout


def _closed_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_odoo_17_to_19_get_the_container_when_no_server_runs(tmp_path):
    assert _ensure_db(tmp_path, min_pg="", port=_closed_port()).strip() == "container 16"


def test_odoo_17_to_19_keep_a_running_server(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        assert "container" not in _ensure_db(tmp_path, min_pg="", port=s.getsockname()[1])


def test_chosen_port_never_starts_a_container(tmp_path):
    assert "container" not in _ensure_db(tmp_path, min_pg="", port=_closed_port(), port_set=1)


def test_without_docker_the_missing_server_is_named(tmp_path):
    assert "start Docker" in _ensure_db(tmp_path, min_pg="", port=_closed_port(), docker=False)


def test_uv_installed_by_the_script_is_found_in_the_same_run(tmp_path):
    for name in ("brew", "python3.12", "git", "psql", "wkhtmltopdf"):
        _fake_bin(tmp_path, name, "exit 0\n")
    # The uv installer: writes ~/.local/bin/uv and changes no PATH of the running shell.
    _fake_bin(tmp_path, "curl", "echo 'mkdir -p \"$HOME/.local/bin\"; printf \"#!/bin/sh\\necho uv-ok\\n\" > \"$HOME/.local/bin/uv\"; "
                                "chmod +x \"$HOME/.local/bin/uv\"'\n")
    script = "\n".join([
        "set -e", "print_step(){ :; }; print_success(){ :; }; print_warning(){ :; }; print_error(){ echo ERR $1; }",
        "SKIP_DEPS=0", _fn("check_prerequisites"), "check_prerequisites", "uv",
    ])
    out = subprocess.run(["/bin/bash", "-c", script], capture_output=True, text=True,
                         env={"PATH": f"{tmp_path}/bin:/usr/bin:/bin", "HOME": str(tmp_path)})
    assert out.returncode == 0 and out.stdout.strip() == "uv-ok", out.stdout + out.stderr
