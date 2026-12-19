#!/usr/bin/env bash
# bootstrap.sh — one-command entrypoint for Odoo Agent Pro Kit
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE_DIR="$HOME/odoo-workspaces"
VERSIONS="19"
SKIP_DEPS=0
SKIP_DB=0
SKIP_AGENT_PLUGINS=0

usage() {
  cat <<'EOF'
Usage: ./bootstrap.sh [--versions LIST] [--base-dir DIR] [--skip-deps] [--skip-db] [--skip-agent-plugins]

One-command entrypoint: bootstraps local Odoo workspace(s) via
odoo_local_setup/bootstrap_odoo_env.sh (Linux) or setup_local_macos.sh (macOS:
Homebrew PostgreSQL, or a postgres:<min> Docker container when the local server
is older than the Odoo version needs), copies context-templates/ into each
new workspace, installs the kit plugin into the Antigravity CLI (agy) when it is
on PATH, and prints next steps for the other agents.

Options:
  --versions LIST     Comma list of Odoo versions to bootstrap: 17,18,19,20 (default: 19)
  --base-dir DIR      Base directory for workspaces (default: ~/odoo-workspaces)
  --skip-deps         Do not install operating-system dependencies
  --skip-db           Do not create the PostgreSQL role or databases
  --skip-agent-plugins  Do not install the kit plugin into the Antigravity CLI (agy)
  -h, --help          Show this help
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --versions) VERSIONS="$2"; shift 2 ;;
    --base-dir) BASE_DIR="$2"; shift 2 ;;
    --skip-deps) SKIP_DEPS=1; shift ;;
    --skip-db) SKIP_DB=1; shift ;;
    --skip-agent-plugins) SKIP_AGENT_PLUGINS=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage; exit 1 ;;
  esac
done

echo "==> Bootstrapping Odoo workspace(s) [$VERSIONS] under $BASE_DIR"
bootstrap_args=(--base-dir "$BASE_DIR" --versions "$VERSIONS")
[ "$SKIP_DEPS" -eq 1 ] && bootstrap_args+=(--skip-deps)
[ "$SKIP_DB" -eq 1 ] && bootstrap_args+=(--skip-db)
if [ "$(uname -s)" = "Darwin" ]; then
  # macOS: Homebrew/uv setup; no apt, no `odoo` system user, no `sudo -u postgres`.
  "$REPO_ROOT/odoo_local_setup/setup_local_macos.sh" "${bootstrap_args[@]}"
else
  "$REPO_ROOT/odoo_local_setup/bootstrap_odoo_env.sh" "${bootstrap_args[@]}"
fi

IFS=',' read -ra VERSION_LIST <<< "$VERSIONS"
for v in "${VERSION_LIST[@]}"; do
  ws="$BASE_DIR/${v}_workspace"
  echo "==> Copying context templates into $ws"
  mkdir -p "$ws/.github"
  cp "$REPO_ROOT/context-templates/AGENTS.md" "$ws/AGENTS.md"
  cp "$REPO_ROOT/context-templates/CLAUDE.md" "$ws/CLAUDE.md"
  cp "$REPO_ROOT/context-templates/GEMINI.md" "$ws/GEMINI.md"
  cp "$REPO_ROOT/context-templates/copilot-instructions.md" "$ws/.github/copilot-instructions.md"
  touch "$ws/.env"
  # bootstrap_odoo_env.sh may already have written the unexported form; keep one line.
  if grep -qE '^(export )?ODOO_AGENT_PRO_KIT_HOME=' "$ws/.env"; then
    sed -i.bak -E "s|^(export )?ODOO_AGENT_PRO_KIT_HOME=.*|export ODOO_AGENT_PRO_KIT_HOME=\"$REPO_ROOT\"|" "$ws/.env"
    rm -f "$ws/.env.bak"
  else
    printf 'export ODOO_AGENT_PRO_KIT_HOME="%s"\n' "$REPO_ROOT" >> "$ws/.env"
  fi
done

# Antigravity CLI: `agy plugin install` converts the kit's Claude Code plugin (skills, commands as skills,
# hooks) into ~/.gemini/config/plugins/odoo-agent-pro-kit; a re-run replaces it. It refuses symlinks that
# point outside the plugin (a local plugin/.venv), so it installs from a clean copy without caches.
if [ "$SKIP_AGENT_PLUGINS" -eq 0 ] && command -v agy >/dev/null 2>&1; then
  echo "==> Installing the kit plugin into the Antigravity CLI (agy)"
  stage="$(mktemp -d)"
  tar -C "$REPO_ROOT" --exclude='.venv' --exclude='__pycache__' --exclude='*.pyc' -cf - plugin | tar -C "$stage" -xf -
  if agy plugin install "$stage/plugin"; then AGY_DONE=1; else echo "WARN: agy plugin install failed; see integrations/antigravity/INSTALL.md" >&2; fi
  rm -rf "$stage"
fi

cat <<EOF

Workspace(s) ready under: $BASE_DIR

Next steps:
  1. Install the Claude Code plugin (one time):
       /plugin marketplace add VPerfectCS/odoo-agent-pro-kit
       /plugin install odoo-agent-pro-kit
  2. Antigravity CLI (agy): ${AGY_DONE:+installed above; }agy plugin install $REPO_ROOT/plugin
  3. For Codex, Cursor, Antigravity IDE, VS Code, or GitHub Copilot: see integrations/<tool>/INSTALL.md
  4. From your agent, run /plan-analysis <version> to begin.
EOF
