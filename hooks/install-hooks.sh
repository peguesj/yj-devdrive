#!/usr/bin/env bash
# =============================================================================
# install-hooks.sh - Patch ~/.claude/settings.json to add DTF/BTAU hooks
# =============================================================================

set -uo pipefail

DEVDRIVE_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SETTINGS_FILE="$HOME/.claude/settings.json"
HOOKS_DIR="${DEVDRIVE_ROOT}/hooks"

echo "Installing Claude Code hooks..."

# Ensure settings file exists
if [ ! -f "$SETTINGS_FILE" ]; then
    echo '{}' > "$SETTINGS_FILE"
fi

# Make hooks executable
chmod +x "${HOOKS_DIR}/dtf_disk_check.sh"
chmod +x "${HOOKS_DIR}/dtf_session_end.sh"
chmod +x "${HOOKS_DIR}/btau_session_end.sh"

# Use python to safely merge hooks into settings.json
python3 << 'PYTHON'
import json
from pathlib import Path

settings_path = Path.home() / ".claude" / "settings.json"
hooks_dir = Path(__file__).parent if "__file__" in dir() else None

# Read current settings
with open(settings_path) as f:
    settings = json.load(f)

hooks = settings.setdefault("hooks", {})

# Define new hooks
import os
devdrive_root = os.environ.get("DEVDRIVE_ROOT", str(Path.home() / "tools" / "yj-devdrive"))
hooks_path = f"{devdrive_root}/hooks"

new_hooks = {
    "PreToolUse": [
        {
            "matcher": "*",
            "hooks": [f"{hooks_path}/dtf_disk_check.sh"]
        }
    ],
    "SessionEnd": [
        {
            "matcher": "*",
            "hooks": [
                f"{hooks_path}/dtf_session_end.sh",
                f"{hooks_path}/btau_session_end.sh"
            ]
        }
    ]
}

# Merge (don't overwrite existing hooks)
for event, event_hooks in new_hooks.items():
    existing = hooks.get(event, [])
    for new_hook in event_hooks:
        # Check if already present
        already = False
        for eh in existing:
            if set(eh.get("hooks", [])) & set(new_hook.get("hooks", [])):
                already = True
                break
        if not already:
            existing.append(new_hook)
    hooks[event] = existing

settings["hooks"] = hooks

with open(settings_path, "w") as f:
    json.dump(settings, f, indent=2)

print(f"Hooks installed in {settings_path}")
PYTHON

echo "Done."
