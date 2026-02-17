"""CCEM APM integration -- report backup and volume events.

Posts telemetry to the CCEM APM dashboard running on localhost:3031.
All calls are best-effort: failures are logged but never raised.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

APM_BASE_URL = "http://localhost:3031"
_TIMEOUT_SECONDS = 5


def _post(endpoint: str, payload: dict[str, Any]) -> bool:
    """POST JSON to the APM server.  Returns True on success."""
    url = f"{APM_BASE_URL}{endpoint}"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT_SECONDS) as resp:
            status = resp.status
            if 200 <= status < 300:
                logger.debug("APM POST %s -> %d", endpoint, status)
                return True
            logger.warning("APM POST %s -> unexpected status %d", endpoint, status)
            return False
    except urllib.error.URLError as exc:
        logger.debug("APM POST %s failed (server likely not running): %s", endpoint, exc)
        return False
    except Exception as exc:
        logger.debug("APM POST %s unexpected error: %s", endpoint, exc)
        return False


def report_backup(
    volume_name: str,
    bytes_backed_up: int,
    duration: float,
) -> bool:
    """Report a completed backup to CCEM APM.

    Parameters
    ----------
    volume_name:
        Name of the volume that was backed up.
    bytes_backed_up:
        Total bytes transferred during the backup.
    duration:
        Wall-clock seconds the backup took.

    Returns
    -------
    bool
        True if the report was accepted by the APM server.
    """
    payload = {
        "event": "btau.backup.complete",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": {
            "volume_name": volume_name,
            "bytes_backed_up": bytes_backed_up,
            "duration_seconds": round(duration, 2),
            "megabytes": round(bytes_backed_up / (1024 * 1024), 2),
            "speed_mbps": (
                round(bytes_backed_up / (1024 * 1024) / duration, 2)
                if duration > 0 else 0
            ),
        },
    }
    return _post("/api/events", payload)


def report_volume_status(volumes: list[dict[str, Any]]) -> bool:
    """Report current volume status to CCEM APM.

    Parameters
    ----------
    volumes:
        List of volume dicts as returned by
        :func:`btau.core.volumes.list_volumes`.

    Returns
    -------
    bool
        True if the report was accepted.
    """
    summary = []
    for vol in volumes:
        summary.append({
            "name": vol.get("name", ""),
            "total_gb": round(vol.get("total_bytes", 0) / (1024 ** 3), 1),
            "free_gb": round(vol.get("free_bytes", 0) / (1024 ** 3), 1),
            "has_devdrive": vol.get("has_devdrive", False),
            "project_count": len(vol.get("projects", [])),
        })

    payload = {
        "event": "btau.volumes.status",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": {
            "volume_count": len(summary),
            "volumes": summary,
        },
    }
    return _post("/api/events", payload)
