#!/usr/bin/env bash
# Install or verify RocketRide skills for Claude Code and agent-compatible hosts.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ "${1:-}" = "--check" ]; then
  shift
  exec python3 "$REPO_DIR/tools/check-install.py" --repo "$REPO_DIR" "$@"
fi
if [ "$#" -ne 0 ]; then
  echo "Usage: $0 [--check [--skip-mcp-config]]" >&2
  exit 2
fi

installed=0
conflicts=0

for target in "$HOME/.claude/skills" "$HOME/.agents/skills"; do
  mkdir -p "$target"
  for skill in "$REPO_DIR"/skills/*/; do
    name="$(basename "$skill")"
    existing="$target/$name"
    if [ -e "$existing" ] && [ ! -L "$existing" ]; then
      echo "CONFLICT $existing exists and is not a symlink — remove it manually" >&2
      conflicts=$((conflicts + 1))
      continue
    fi
    ln -sfn "${skill%/}" "$existing"
    installed=$((installed + 1))
  done
  echo "Linked skills into $target"
done

if [ "$conflicts" -ne 0 ]; then
  echo "Installation stopped with $conflicts conflict(s)." >&2
  exit 1
fi

echo "Done ($installed links). Update later with: git -C $REPO_DIR pull"
echo "Run '$0 --check' after rocketride-mcp is configured."
