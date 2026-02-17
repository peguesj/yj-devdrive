#!/usr/bin/env bash
# =============================================================================
# dtf_disk_check.sh - PreToolUse hook: auto-cleanup on low disk
# Replaces ~/.claude/hooks/disk_space_check.sh
# Triggers safe cleanup when Macintosh HD has <750MB free, with 5min cooldown.
# =============================================================================

set -uo pipefail

COOLDOWN_FILE="/tmp/dtf_disk_check_cooldown"
COOLDOWN_SECONDS=300  # 5 minutes
MIN_FREE_MB=750
DEVDRIVE_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

# Check cooldown
if [ -f "$COOLDOWN_FILE" ]; then
    last_run=$(cat "$COOLDOWN_FILE" 2>/dev/null || echo 0)
    now=$(date +%s)
    elapsed=$((now - last_run))
    if [ "$elapsed" -lt "$COOLDOWN_SECONDS" ]; then
        exit 0
    fi
fi

# Check disk space
free_kb=$(df -k / | tail -1 | awk '{print $4}')
free_mb=$((free_kb / 1024))

if [ "$free_mb" -lt "$MIN_FREE_MB" ]; then
    echo "DTF: Low disk space (${free_mb}MB free). Running safe cleanup..." >&2

    # Set cooldown
    date +%s > "$COOLDOWN_FILE"

    # Run safe cleanup
    export PYTHONPATH="${DEVDRIVE_ROOT}:${PYTHONPATH:-}"
    python3 -m dtf.cli clean --force --severity safe --json 2>/dev/null | {
        # Parse JSON output for APM reporting
        if command -v jq >/dev/null 2>&1; then
            freed=$(jq -r '.total_bytes_freed // 0')
            echo "DTF: Freed approximately ${freed} bytes" >&2
        else
            cat >&2
        fi
    }

    # Report to CCEM APM
    if curl -sf http://localhost:3031/health >/dev/null 2>&1; then
        curl -sf -X POST http://localhost:3031/api/events \
            -H "Content-Type: application/json" \
            -d "{\"type\":\"dtf_auto_cleanup\",\"free_mb_before\":${free_mb},\"severity\":\"safe\"}" \
            >/dev/null 2>&1 || true
    fi
fi
