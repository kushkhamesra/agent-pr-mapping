#!/bin/sh
# Install agent-prs, its Claude Code hook and herdr-to-rex into ~/.local/bin
# (or $PREFIX/bin).
#   ./install.sh                 install the commands
#   ./install.sh --rex           also add the Alt+Cmd+P shortcut to ~/.config/rex/init.lua
#   ./install.sh --hook          also add the hook that links Rex tabs to Claude conversations
#   ./install.sh --rex --hook    both (recommended)
set -eu

HERE="$(cd "$(dirname "$0")" && pwd)"
BIN="${PREFIX:-$HOME/.local}/bin"
CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}/agent-prs"
WANT_REX=0
WANT_HOOK=0
for arg in "$@"; do
  case "$arg" in
    --rex) WANT_REX=1 ;;
    --hook) WANT_HOOK=1 ;;
    *) echo "Unknown option: $arg"; exit 1 ;;
  esac
done

command -v python3 >/dev/null || { echo "agent-prs needs python3."; exit 1; }
command -v gh >/dev/null || echo "Note: install the GitHub CLI (gh) and run 'gh auth login' so PR status can load."

mkdir -p "$BIN" "$CONFIG"
for f in agent-prs agent-prs-hook herdr-to-rex; do
  cp "$HERE/bin/$f" "$BIN/$f"
  chmod +x "$BIN/$f"
done
[ -f "$CONFIG/config.json" ] || cp "$HERE/config.example.json" "$CONFIG/config.json"
echo "Installed agent-prs, agent-prs-hook and herdr-to-rex to $BIN"

case ":$PATH:" in
  *":$BIN:"*) ;;
  *) echo "Add $BIN to your PATH to run them by name." ;;
esac

if [ "$WANT_REX" = 1 ]; then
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

if [ "$WANT_HOOK" = 1 ]; then
  SETTINGS="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.json"
  python3 - "$SETTINGS" "$BIN/agent-prs-hook" <<'PY'
import json, os, shutil, sys
path, command = sys.argv[1], sys.argv[2]
settings = {}
if os.path.exists(path):
    try:
        with open(path) as f:
            settings = json.load(f)
    except ValueError:
        sys.exit(f"{path} isn't valid JSON, so the hook wasn't added. Fix it and run again.")
hooks = settings.setdefault("hooks", {})
starts = hooks.setdefault("SessionStart", [])
present = any(isinstance(g, dict) and any(isinstance(h, dict) and h.get("command") == command
                                          for h in g.get("hooks", [])) for g in starts)
if present:
    print("Claude Code hook already in " + path)
    sys.exit(0)
if os.path.exists(path):
    shutil.copy(path, path + ".bak-agent-prs")
starts.append({"hooks": [{"type": "command", "command": command}]})
os.makedirs(os.path.dirname(path), exist_ok=True)
with open(path, "w") as f:
    json.dump(settings, f, indent=2)
    f.write("\n")
print("Added the Claude Code hook to " + path + " (backup: settings.json.bak-agent-prs).")
print("Claude conversations started or resumed in Rex from now on are linked automatically.")
PY
fi
