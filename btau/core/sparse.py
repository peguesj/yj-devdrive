"""Sparseimage management -- thin wrapper around hdiutil.

Creates, attaches, detaches, compacts, and inspects sparse disk image
files used by BTAU to house the unified 900DEVELOPER mount.
"""

from __future__ import annotations

import logging
import plistlib
import subprocess
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def _run_hdiutil(args: list[str], *, timeout: int = 120) -> subprocess.CompletedProcess[bytes]:
    """Execute an hdiutil sub-command and return the CompletedProcess."""
    cmd = ["hdiutil"] + args
    logger.debug("Running: %s", " ".join(cmd))
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            check=True,
            timeout=timeout,
        )
    except subprocess.CalledProcessError as exc:
        stderr = exc.stderr.decode(errors="replace") if exc.stderr else ""
        logger.error("hdiutil %s failed: %s", args[0], stderr)
        raise
    except FileNotFoundError:
        logger.error("hdiutil not found -- this tool requires macOS")
        raise


def create_sparse(
    path: Path,
    size_mb: int = 10,
    volume_name: str = "900DEVELOPER",
    fs_type: str = "APFS",
) -> Path:
    """Create a new sparse disk image at *path*.

    Parameters
    ----------
    path:
        Destination file path (should end in ``.sparseimage``).
    size_mb:
        Initial maximum size in megabytes.
    volume_name:
        The volume name that will appear in /Volumes/ when mounted.
    fs_type:
        Filesystem type -- typically ``"APFS"`` or ``"HFS+"``.

    Returns
    -------
    Path
        The resolved path to the created sparseimage file.
    """
    path = Path(path)
    if path.suffix != ".sparseimage":
        path = path.with_suffix(".sparseimage")

    path.parent.mkdir(parents=True, exist_ok=True)

    _run_hdiutil([
        "create",
        "-size", f"{size_mb}m",
        "-type", "SPARSE",
        "-fs", fs_type,
        "-volname", volume_name,
        str(path),
    ])

    # hdiutil may append .sparseimage if we didn't already include it
    if not path.exists():
        candidate = path.with_suffix(".sparseimage")
        if candidate.exists():
            path = candidate

    logger.info("Created sparseimage: %s (%d MB, %s)", path, size_mb, fs_type)
    return path


def attach(image_path: Path) -> str:
    """Mount a sparseimage and return the mount-point path.

    Raises
    ------
    RuntimeError
        If the mount point cannot be determined from hdiutil output.
    """
    image_path = Path(image_path)
    result = _run_hdiutil([
        "attach",
        str(image_path),
        "-plist",
        "-nobrowse",
    ])

    plist = plistlib.loads(result.stdout)
    entities = plist.get("system-entities", [])
    for entity in entities:
        mp = entity.get("mount-point")
        if mp:
            logger.info("Attached %s at %s", image_path.name, mp)
            return mp

    raise RuntimeError(
        f"hdiutil attach succeeded but no mount-point found for {image_path}"
    )


def detach(mount_point: str) -> bool:
    """Unmount a sparseimage by its mount point.

    Returns True on success, False on failure (logged but not raised).
    """
    try:
        _run_hdiutil(["detach", mount_point])
        logger.info("Detached %s", mount_point)
        return True
    except subprocess.CalledProcessError:
        logger.warning("Failed to detach %s -- attempting force detach", mount_point)
        try:
            _run_hdiutil(["detach", mount_point, "-force"])
            logger.info("Force-detached %s", mount_point)
            return True
        except subprocess.CalledProcessError:
            logger.error("Force detach also failed for %s", mount_point)
            return False


def compact(image_path: Path) -> bool:
    """Reclaim unused space inside a sparseimage.

    The image must NOT be mounted when compacting.

    Returns True on success, False on failure.
    """
    image_path = Path(image_path)
    if is_mounted(image_path):
        logger.error("Cannot compact %s while it is mounted", image_path)
        return False

    try:
        _run_hdiutil(["compact", str(image_path)])
        logger.info("Compacted %s", image_path.name)
        return True
    except subprocess.CalledProcessError:
        return False


def get_info(image_path: Path) -> dict[str, Any]:
    """Return metadata about a sparseimage file.

    Keys: ``size_bytes``, ``mounted``, ``mount_point``, ``format``,
    ``volume_name``.
    """
    image_path = Path(image_path)
    result = _run_hdiutil(["imageinfo", "-plist", str(image_path)])
    plist = plistlib.loads(result.stdout)

    # Determine mount status by checking hdiutil info (attach list).
    mounted, mount_point = _find_mount(image_path)

    return {
        "path": str(image_path),
        "size_bytes": image_path.stat().st_size if image_path.exists() else 0,
        "mounted": mounted,
        "mount_point": mount_point,
        "format": plist.get("Format", ""),
        "volume_name": plist.get("Properties", {}).get("Software License Agreement", ""),
    }


def is_mounted(image_path: Path) -> bool:
    """Return True if the sparseimage at *image_path* is currently mounted."""
    mounted, _ = _find_mount(image_path)
    return mounted


def _find_mount(image_path: Path) -> tuple[bool, str | None]:
    """Check hdiutil info for an active mount of *image_path*."""
    image_path = Path(image_path).resolve()
    try:
        result = _run_hdiutil(["info", "-plist"])
    except subprocess.CalledProcessError:
        return False, None

    plist = plistlib.loads(result.stdout)
    for img in plist.get("images", []):
        img_path = img.get("image-path", "")
        try:
            if Path(img_path).resolve() == image_path:
                for entity in img.get("system-entities", []):
                    mp = entity.get("mount-point")
                    if mp:
                        return True, mp
        except (OSError, ValueError):
            continue

    return False, None
