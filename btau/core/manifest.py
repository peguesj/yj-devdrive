"""JSON manifest tracking for BTAU backup state.

Maintains a persistent record of which volumes have been backed up,
when, and where their backups live.  Default path:
``~/.config/btau/manifest.json``.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from btau.core.safety import atomic_write

logger = logging.getLogger(__name__)

DEFAULT_MANIFEST_PATH = Path.home() / ".config" / "btau" / "manifest.json"


@dataclass
class ManifestEntry:
    """A single volume's backup tracking record."""

    volume_name: str
    mount_point: str = ""
    projects: list[str] = field(default_factory=list)
    last_backup: str | None = None  # ISO-8601 timestamp
    last_scan: str | None = None
    backup_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ManifestEntry:
        return cls(
            volume_name=data.get("volume_name", ""),
            mount_point=data.get("mount_point", ""),
            projects=data.get("projects", []),
            last_backup=data.get("last_backup"),
            last_scan=data.get("last_scan"),
            backup_path=data.get("backup_path"),
        )


def load_manifest(path: Path | None = None) -> dict[str, Any]:
    """Load the manifest from disk.

    Returns a dict with at least a ``"volumes"`` key mapping volume names
    to their :class:`ManifestEntry` dicts.  If the file doesn't exist yet,
    returns a fresh empty manifest.
    """
    path = Path(path) if path else DEFAULT_MANIFEST_PATH
    if not path.exists():
        logger.info("No manifest at %s -- returning empty manifest", path)
        return _empty_manifest()

    try:
        with open(path, "r") as f:
            data = json.load(f)
        logger.info("Loaded manifest from %s (%d volumes)", path, len(data.get("volumes", {})))
        return data
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Failed to load manifest from %s: %s -- returning empty", path, exc)
        return _empty_manifest()


def save_manifest(manifest: dict[str, Any], path: Path | None = None) -> None:
    """Persist the manifest to disk using an atomic write."""
    path = Path(path) if path else DEFAULT_MANIFEST_PATH
    content = json.dumps(manifest, indent=2, sort_keys=True, default=str)
    atomic_write(path, content)
    logger.info("Saved manifest to %s", path)


def update_backup_record(
    manifest: dict[str, Any],
    volume_name: str,
    backup_info: dict[str, Any],
) -> dict[str, Any]:
    """Record a completed backup for *volume_name*.

    Parameters
    ----------
    manifest:
        The full manifest dict (modified in-place and returned).
    volume_name:
        The volume that was backed up.
    backup_info:
        Dict with optional keys: ``backup_path``, ``projects``,
        ``mount_point``, ``bytes_transferred``, ``files_transferred``.

    Returns
    -------
    dict
        The updated manifest.
    """
    volumes = manifest.setdefault("volumes", {})
    entry = volumes.get(volume_name, {})

    now = datetime.now(timezone.utc).isoformat()
    entry["volume_name"] = volume_name
    entry["last_backup"] = now
    entry["last_scan"] = now

    if "backup_path" in backup_info:
        entry["backup_path"] = str(backup_info["backup_path"])
    if "projects" in backup_info:
        entry["projects"] = backup_info["projects"]
    if "mount_point" in backup_info:
        entry["mount_point"] = str(backup_info["mount_point"])

    # Append to history.
    history = entry.setdefault("history", [])
    history.append({
        "timestamp": now,
        "bytes_transferred": backup_info.get("bytes_transferred", 0),
        "files_transferred": backup_info.get("files_transferred", 0),
    })
    # Keep last 50 history entries.
    if len(history) > 50:
        entry["history"] = history[-50:]

    volumes[volume_name] = entry
    manifest["volumes"] = volumes

    logger.info("Updated backup record for %s", volume_name)
    return manifest


def get_backup_age(manifest: dict[str, Any], volume_name: str) -> float | None:
    """Return hours since the last backup of *volume_name*, or None if never backed up."""
    volumes = manifest.get("volumes", {})
    entry = volumes.get(volume_name)
    if not entry or not entry.get("last_backup"):
        return None

    try:
        last = datetime.fromisoformat(entry["last_backup"])
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        delta = now - last
        return delta.total_seconds() / 3600.0
    except (ValueError, TypeError) as exc:
        logger.warning("Cannot parse last_backup for %s: %s", volume_name, exc)
        return None


def _empty_manifest() -> dict[str, Any]:
    """Return a fresh, empty manifest structure."""
    return {
        "version": 1,
        "created": datetime.now(timezone.utc).isoformat(),
        "volumes": {},
    }
