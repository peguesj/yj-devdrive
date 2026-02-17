# =============================================================================
# devdrive-shell.zsh -- DevDrive-aware shell integration
#
# Sourced (not executed) inside a zsh subshell started by `btau shell`.
# Provides:
#   - Custom prompt prefix: [devdrive]
#   - mkdir() wrapper that intercepts ~/Developer/<new> and delegates
#     to `devdrive new <name>`
#   - devdrive-target helper showing which volume would be selected
# =============================================================================

# ── Prompt ──────────────────────────────────────────────────────────────────

PROMPT="[devdrive] ${PROMPT}"

# ── Resolve the btau entry point ────────────────────────────────────────────

_DEVDRIVE_SCRIPT_DIR="${0:A:h}"
_DEVDRIVE_ROOT="${_DEVDRIVE_SCRIPT_DIR:h}"
export PYTHONPATH="${_DEVDRIVE_ROOT}:${PYTHONPATH:-}"

# ── mkdir wrapper ───────────────────────────────────────────────────────────

mkdir() {
    local target
    local developer_dir="${HOME}/Developer"

    for target in "$@"; do
        # Skip flags (e.g. -p, -m 755)
        [[ "$target" == -* ]] && continue

        # Normalise: expand ~ and resolve to absolute
        local expanded="${target/#\~/$HOME}"

        # Check if the target is directly inside ~/Developer (one level deep)
        if [[ "$expanded" == "${developer_dir}/"* ]]; then
            # Strip the developer_dir prefix to get the project name
            local remainder="${expanded#${developer_dir}/}"

            # Only intercept single-level names (no nested subdirectories)
            if [[ "$remainder" != */* ]]; then
                echo "devdrive: intercepting mkdir for ~/Developer/${remainder}"
                python3 -m btau.cli new "$remainder"
                return $?
            fi
        fi
    done

    # Fall through to real mkdir for everything else
    command mkdir "$@"
}

# ── devdrive-target helper ──────────────────────────────────────────────────

devdrive-target() {
    python3 -c "
from btau.core.devdrive import pick_volume
try:
    vol = pick_volume()
    free_gb = vol.get('free_bytes', 0) / (1024 ** 3)
    print(f\"Target volume: {vol['name']}\")
    print(f\"  Mount:  {vol['mount_point']}\")
    print(f\"  Free:   {free_gb:.1f} GB\")
    projects = vol.get('projects', [])
    print(f\"  Projects: {len(projects)}\")
except ValueError as e:
    print(f\"No target: {e}\")
"
}

echo "DevDrive shell active. mkdir in ~/Developer/ auto-routes to devdrive."
echo "  devdrive-target  -- show which volume would be selected"
echo "  exit             -- leave devdrive shell"
