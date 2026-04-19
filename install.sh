#!/usr/bin/env bash
# ask-local installer.
#   ./install.sh           # copy scripts + slash command into ~/.claude
#   ./install.sh --link    # symlink instead of copy (so `git pull` updates your install)
set -euo pipefail

MODE="copy"
if [[ "${1:-}" == "--link" ]]; then
  MODE="link"
fi

REPO_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SCRIPTS_DST="$HOME/.claude/scripts"
COMMANDS_DST="$HOME/.claude/commands"

echo "==> ask-local installer (mode: $MODE)"
echo "    repo:     $REPO_ROOT"
echo "    scripts:  $SCRIPTS_DST"
echo "    commands: $COMMANDS_DST"

# Python check
if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 is not on PATH. Install Python 3.9+ and re-run." >&2
  exit 1
fi
PY_VER="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
PY_OK="$(python3 -c 'import sys; print(1 if sys.version_info >= (3, 9) else 0)')"
if [[ "$PY_OK" != "1" ]]; then
  echo "Error: Python $PY_VER detected; 3.9+ required." >&2
  exit 1
fi
echo "==> Python $PY_VER OK"

# LM Studio reachability (non-fatal — user may start it later)
if curl -sSf --max-time 2 http://localhost:1234/v1/models >/dev/null 2>&1; then
  echo "==> LM Studio reachable on :1234"
  MODELS="$(curl -sS http://localhost:1234/v1/models | python3 -c 'import sys,json; print(", ".join(m["id"] for m in json.load(sys.stdin).get("data", [])))' 2>/dev/null || echo "")"
  if [[ -n "$MODELS" ]]; then
    echo "    loaded models: $MODELS"
  else
    echo "    note: no models currently loaded — load one in LM Studio before running /ask-local"
  fi
else
  echo "==> LM Studio NOT reachable on :1234 (that's fine — start it before using /ask-local)"
fi

mkdir -p "$SCRIPTS_DST" "$COMMANDS_DST"

install_one() {
  local src="$1"
  local dst="$2"
  if [[ -e "$dst" || -L "$dst" ]]; then
    local backup="${dst}.bak.$(date +%Y%m%d-%H%M%S)"
    echo "    existing file at $dst — backing up to $backup"
    mv "$dst" "$backup"
  fi
  if [[ "$MODE" == "link" ]]; then
    ln -s "$src" "$dst"
    echo "    symlinked $dst -> $src"
  else
    cp "$src" "$dst"
    echo "    copied $src -> $dst"
  fi
}

install_one "$REPO_ROOT/scripts/agent_lm.py"  "$SCRIPTS_DST/agent_lm.py"
install_one "$REPO_ROOT/scripts/query_lm.py"  "$SCRIPTS_DST/query_lm.py"
install_one "$REPO_ROOT/commands/ask-local.md" "$COMMANDS_DST/ask-local.md"

echo
echo "==> Install complete."
echo
echo "One-time manual step for Qwen3 models:"
echo "  In LM Studio, edit your Qwen3 model's Jinja prompt template and add this line at the top:"
echo "    {%- set enable_thinking = false %}"
echo "  Without this, the API flag to disable reasoning is silently ignored and you'll"
echo "  burn tokens on unwanted chain-of-thought. See README for details."
echo
echo "Try it:"
echo "  /ask-local summarize what this repo does"
