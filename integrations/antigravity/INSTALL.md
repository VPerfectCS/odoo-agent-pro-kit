# Antigravity Integration

## Antigravity CLI (`agy`)

The CLI installs the kit's Claude Code plugin directly. `./bootstrap.sh` does this for you when
`agy` is on your PATH (skip it with `--skip-agent-plugins`). By hand, from your kit checkout:

```bash
agy plugin install ~/odoo-agent-pro-kit/plugin
agy plugin list            # odoo-agent-pro-kit (enabled) · 36 skills, 1 hook
```

This converts the plugin into `~/.gemini/config/plugins/odoo-agent-pro-kit`: the skills, the five
lifecycle commands (as skills: `/plan-analysis 19`, `/start-coding 19`, `/testing 19`, `/fleet 19`,
`/rules-check-drift`) and the hooks. Run it again after `git pull` to update; it replaces the old copy.

- If it stops with "symlink ... points outside", the checkout has a local `plugin/.venv`: install
  from a clean clone, or let `./bootstrap.sh` do it (it copies the plugin without caches first).
- Non-interactive runs (ProKit Studio, `sandbox/scripts/migration-runner.sh --agent agy`) call
  `agy --dangerously-skip-permissions -p "<prompt>"`.
- The kit MCP server is not part of the conversion; add it with `agy mcp add` if you want the
  live Odoo tools.

## Antigravity IDE

1. Copy the five command files in this directory into your project's Antigravity
   commands location per Antigravity's own docs.
2. Copy `context-templates/AGENTS.md` (from the kit root) into your project root.
3. Copy `plugin/skills/` (from the kit root) into `AgentSkills/` in your project
   root, preserving the directory structure, so the command files' relative
   references resolve.
4. Invoke `/plan-analysis 19`, `/start-coding 19`, `/testing 19`, `/fleet 19`, or
   `/rules-check-drift` (no version argument).
