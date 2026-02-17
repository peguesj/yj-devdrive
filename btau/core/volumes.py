"""Volume discovery and inspection for macOS external drives.

Uses diskutil (via plistlib) to enumerate mounted volumes,
detect 900DEVELOPER directories, and gather size/free-space metadata.
"""

from __future__ import annotations

import logging
import plistlib
import subprocess
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Volumes known to the BTAU ecosystem with approximate capacities.
KNOWN_VOLUMES: dict[str, dict[str, Any]] = {
    "LNDA": {
        "expected_total_gb": 292,
        "expected_free_gb": 10,
        "expected_projects": 9,
    },
    "HAOS": {
        "expected_total_gb": 127,
        "expected_free_gb": 105,
        "expected_projects": 1,
    },
    "PORTABLE OPS": {
        "expected_total_gb": 70,
        "expected_free_gb": 24,
        "expected_projects": 2,
    },
}

# System / recovery volumes that should never be treated as devdrive targets.
_SYSTEM_VOLUME_NAMES = frozenset({
    "Macintosh HD",
    "Macintosh HD - Data",
    "Recovery",
    "Preboot",
    "VM",
    "Update",
})

_SYSTEM_MOUNT_PREFIXES = (
    "/System",
    "/private",
    "/Users",  # data volume, not external
)


def _run_diskutil(args: list[str]) -> bytes:
    """Run a diskutil sub-command and return raw stdout bytes."""
    cmd = ["diskutil"] + args
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            check=True,
            timeout=30,
        )
        return result.stdout
    except subprocess.CalledProcessError as exc:
        logger.error("diskutil %s failed: %s", " ".join(args), exc.stderr.decode(errors="replace"))
        raise
    except FileNotFoundError:
        logger.error("diskutil not found -- this tool requires macOS")
        raise


def list_volumes() -> list[dict[str, Any]]:
    """Return metadata dicts for every mounted volume visible to diskutil.

    Each dict contains at minimum:
        name, mount_point, total_bytes, free_bytes, fs_type,
        has_devdrive, devdrive_path, projects
    """
    raw = _run_diskutil(["list", "-plist"])
    plist = plistlib.loads(raw)

    all_disks: list[str] = plist.get("AllDisksAndPartitions", [])
    volume_ids: list[str] = []

    # Walk the nested structure to collect partition identifiers.
    for entry in all_disks:
        for part in entry.get("Partitions", []):
            did = part.get("DeviceIdentifier")
            if did:
                volume_ids.append(did)
        # APFS containers list their volumes separately.
        for container in entry.get("APFSVolumes", []):
            did = container.get("DeviceIdentifier")
            if did:
                volume_ids.append(did)

    volumes: list[dict[str, Any]] = []
    seen_mounts: set[str] = set()

    for vid in volume_ids:
        try:
            info = _volume_info_from_id(vid)
        except Exception:
            logger.debug("Skipping volume id %s (no info)", vid)
            continue
        mp = info.get("mount_point", "")
        if not mp or mp in seen_mounts:
            continue
        seen_mounts.add(mp)
        volumes.append(info)

    return volumes


def _volume_info_from_id(device_id: str) -> dict[str, Any]:
    """Fetch detailed info for a single device identifier."""
    raw = _run_diskutil(["info", "-plist", device_id])
    plist = plistlib.loads(raw)
    return _parse_volume_plist(plist)


def get_volume_info(volume_name: str) -> dict[str, Any]:
    """Get detailed info for a volume by its human-readable name.

    Raises ``ValueError`` if the volume is not currently mounted.
    """
    for vol in list_volumes():
        if vol["name"] == volume_name:
            return vol
    raise ValueError(f"Volume '{volume_name}' not found among mounted volumes")


def _parse_volume_plist(plist: dict[str, Any]) -> dict[str, Any]:
    """Normalise a diskutil info plist into a BTAU volume dict."""
    name: str = plist.get("VolumeName", plist.get("MediaName", ""))
    mount_point: str = plist.get("MountPoint", "")
    total_bytes: int = plist.get("TotalSize", plist.get("Size", 0))
    free_bytes: int = plist.get("FreeSpace", plist.get("APFSContainerFree", 0))
    fs_type: str = plist.get("FilesystemType", plist.get("Type", ""))

    devdrive_path: str | None = None
    has_devdrive = False
    projects: list[str] = []

    if mount_point:
        candidate = Path(mount_point) / "900DEVELOPER"
        if candidate.is_dir():
            has_devdrive = True
            devdrive_path = str(candidate)
            projects = _scan_projects(candidate)

    return {
        "name": name,
        "mount_point": mount_point,
        "total_bytes": total_bytes,
        "free_bytes": free_bytes,
        "fs_type": fs_type,
        "has_devdrive": has_devdrive,
        "devdrive_path": devdrive_path,
        "projects": projects,
    }


def _scan_projects(devdrive_dir: Path) -> list[str]:
    """List immediate subdirectories inside a 900DEVELOPER folder."""
    try:
        return sorted(
            entry.name
            for entry in devdrive_dir.iterdir()
            if entry.is_dir() and not entry.name.startswith(".")
        )
    except PermissionError:
        logger.warning("Permission denied scanning %s", devdrive_dir)
        return []


def find_devdrive_volumes() -> list[dict[str, Any]]:
    """Return only those mounted volumes that contain a ``900DEVELOPER/`` directory at root."""
    return [v for v in list_volumes() if v["has_devdrive"]]


def is_system_volume(volume: dict[str, Any]) -> bool:
    """Return True if *volume* is a macOS system / recovery / internal volume."""
    name = volume.get("name", "")
    mount = volume.get("mount_point", "")

    if name in _SYSTEM_VOLUME_NAMES:
        return True

    if mount == "/":
        return True

    for prefix in _SYSTEM_MOUNT_PREFIXES:
        if mount.startswith(prefix):
            return True

    return False
