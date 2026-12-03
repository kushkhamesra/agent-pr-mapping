#!/bin/sh
# Install agent-prs and herdr-to-rex into ~/.local/bin (or $PREFIX/bin).
#   ./install.sh          install the commands
#   ./install.sh --rex    also add the Alt+Cmd+P shortcut to ~/.config/rex/init.lua
set -eu

HERE="$(cd "$(dirname "$0")" && pwd)"
BIN="${PREFIX:-$HOME/.local}/bin"
CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}/agent-prs"

command -v python3 >/dev/null || { echo "agent-prs needs python3."; exit 1; }
command -v gh >/dev/null || echo "Note: install the GitHub CLI (gh) and run 'gh auth login' so PR status can load."

mkdir -p "$BIN" "$CONFIG"
for f in agent-prs herdr-to-rex; do
  cp "$HERE/bin/$f" "$BIN/$f"
  chmod +x "$BIN/$f"
done
[ -f "$CONFIG/config.json" ] || cp "$HERE/config.example.json" "$CONFIG/config.json"
echo "Installed agent-prs and herdr-to-rex to $BIN"

case ":$PATH:" in
  *":$BIN:"*) ;;
  *) echo "Add $BIN to your PATH to run them by name." ;;
esac

if [ "${1:-}" = "--rex" ]; then
  INIT="$HOME/.config/rex/init.lua"
  mkdir -p "$(dirname "$INIT")"
  if [ -f "$INIT" ] && grep -q 'name  = "agent_prs"' "$INIT"; then
    echo "Rex shortcut already in $INIT"
  else
    if [ "$BIN" != "$HOME/.local/bin" ]; then
      sed "s#os.getenv(\"HOME\") .. \"/.local/bin/agent-prs\"#\"$BIN/agent-prs\"#" "$HERE/rex/init.lua" >> "$INIT"
    else
      printf '\n' >> "$INIT"; cat "$HERE/rex/init.lua" >> "$INIT"
    fi
    echo "Added the Alt+Cmd+P shortcut to $INIT. Run: rex config reload"
  fi
fi
