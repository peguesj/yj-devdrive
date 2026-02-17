#!/usr/bin/env bash
# =============================================================================
# btau_session_end.sh - SessionEnd hook: auto-backup if on devdrive project
# =============================================================================

set -uo pipefail

DEVDRIVE_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PYTHONPATH="${DEVDRIVE_ROOT}:${PYTHONPATH:-}"

# Check if current working directory is inside a 900DEVELOPER path
cwd="${PWD:-$(pwd)}"
if echo "$cwd" | grep -q "900DEVELOPER"; then
    echo "BTAU: Working in devdrive project, checking backup status..." >&2

    python3 -c "
from btau.core.manifest import load_manifest, get_backup_age
from pathlib import Path
import sys

manifest_path = Path.home() / '.config' / 'btau' / 'manifest.json'
if manifest_path.exists():
    manifest = load_manifest(manifest_path)
    # Check if any volume needs backup (>24h old)
    for vol_name, vol_data in manifest.get('volumes', {}).items():
        age = get_backup_age(manifest, vol_name)
        if age is not None and age > 24:
            print(f'BTAU: Volume {vol_name} backup is {age:.0f}h old', file=sys.stderr)
" 2>&1 || true
fi
