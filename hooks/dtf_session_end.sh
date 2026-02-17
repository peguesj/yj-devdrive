#!/usr/bin/env bash
# =============================================================================
# dtf_session_end.sh - SessionEnd hook: scan report to CCEM APM
# =============================================================================

set -uo pipefail

DEVDRIVE_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PYTHONPATH="${DEVDRIVE_ROOT}:${PYTHONPATH:-}"

# Quick scan and report to APM
scan_json=$(python3 -m dtf.cli scan --json 2>/dev/null || echo '{}')

if curl -sf http://localhost:3031/health >/dev/null 2>&1; then
    curl -sf -X POST http://localhost:3031/api/events \
        -H "Content-Type: application/json" \
        -d "{\"type\":\"dtf_session_end_scan\",\"scan\":${scan_json}}" \
        >/dev/null 2>&1 || true
fi
