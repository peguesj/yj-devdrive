"""Backup pipeline -- full and incremental volume/project backups.

Uses rsync (via :mod:`btau.core.sync`) to transfer data into sparseimages,
with pre-flight safety checks and post-backup verification.
"""

from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from btau.core.manifest import load_manifest, save_manifest, update_backup_record
from btau.core.safety import (
    log_rollback,
    preflight_check,
    remove_breadcrumb,
    verify_no_data_loss,
    write_breadcrumb,
)
from btau.core.sparse import attach, create_sparse, detach, is_mounted
from btau.core.sync import rsync

logger = logging.getLogger(__name__)


def backup_volume(
    source: Path,
    target_image: Path,
    incremental: bool = True,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Back up an entire volume (or 900DEVELOPER directory) to a sparseimage.

    Parameters
    ----------
    source:
        Path to the source directory (e.g. ``/Volumes/LNDA/900DEVELOPER``).
    target_image:
        Path to the sparseimage file.  Created if it does not exist.
    incremental:
        If True (default), rsync only transfers changed files.
        If False, a full transfer is performed.
    dry_run:
        Pass through to rsync -- simulate without copying.

    Returns
    -------
    dict
        ``success``, ``bytes_transferred``, ``files_transferred``,
        ``duration_seconds``, ``mount_point``, ``verified``.
    """
    source = Path(source)
    target_image = Path(target_image)
    start = time.monotonic()

    if not source.is_dir():
        return _error_result(f"Source directory does not exist: {source}")

    # Calculate source size for preflight check.
    source_bytes = _dir_size(source)

    # Create the sparseimage if it doesn't exist.
    created_image = False
    if not target_image.exists():
        size_mb = max(int(source_bytes / (1024 * 1024) * 1.5), 100)
        try:
            target_image = create_sparse(
                target_image,
                size_mb=size_mb,
                volume_name=f"BTAU-{source.name}",
            )
            created_image = True
        except Exception as exc:
            return _error_result(f"Failed to create sparseimage: {exc}")

    # Attach if not already mounted.
    was_mounted = is_mounted(target_image)
    try:
        mount_point = attach(target_image)
    except Exception as exc:
        return _error_result(f"Failed to attach sparseimage: {exc}")

    # Preflight space check.
    ok, msg = preflight_check(source, Path(mount_point), source_bytes)
    if not ok:
        if not was_mounted:
            detach(mount_point)
        return _error_result(msg)

    # Write breadcrumb and log rollback intent.
    write_breadcrumb(source, "backup_volume", Path(mount_point))
    log_rollback("backup_volume", source, Path(mount_point))

    # Build rsync flags.
    flags = ["-a", "-v", "-z", "-P"]
    if not incremental:
        flags.append("--ignore-times")

    # Execute rsync.
    result = rsync(source, Path(mount_point), flags=flags, dry_run=dry_run)
    duration = time.monotonic() - start

    # Verify (skip if dry run).
    verified = False
    verification_msg = "skipped (dry run)" if dry_run else ""
    if not dry_run and result.get("success"):
        verified, verification_msg = verify_no_data_loss(source, Path(mount_point))
        if not verified:
            logger.warning("Post-backup verification failed: %s", verification_msg)

    # Clean up breadcrumb on success.
    if result.get("success") and not dry_run:
        remove_breadcrumb(source)

    # Update manifest.
    if result.get("success") and not dry_run:
        manifest = load_manifest()
        update_backup_record(manifest, source.name, {
            "backup_path": str(target_image),
            "mount_point": mount_point,
            "bytes_transferred": result.get("bytes_transferred", 0),
            "files_transferred": result.get("files_transferred", 0),
        })
        save_manifest(manifest)

    # Detach if we attached it.
    if not was_mounted:
        detach(mount_point)

    return {
        "success": result.get("success", False),
        "bytes_transferred": result.get("bytes_transferred", 0),
        "files_transferred": result.get("files_transferred", 0),
        "duration_seconds": round(duration, 2),
        "mount_point": mount_point,
        "verified": verified,
        "verification_message": verification_msg,
        "dry_run": dry_run,
        "image_created": created_image,
    }


def backup_project(
    project_path: Path,
    target_dir: Path,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Back up a single project directory to *target_dir*.

    Unlike :func:`backup_volume`, this does a plain rsync to a directory
    (no sparseimage involved).

    Returns
    -------
    dict
        ``success``, ``bytes_transferred``, ``files_transferred``,
        ``duration_seconds``, ``verified``.
    """
    project_path = Path(project_path)
    target_dir = Path(target_dir)
    start = time.monotonic()

    if not project_path.is_dir():
        return _error_result(f"Project directory does not exist: {project_path}")

    source_bytes = _dir_size(project_path)

    ok, msg = preflight_check(project_path, target_dir, source_bytes)
    if not ok:
        return _error_result(msg)

    # Target subdirectory named after the project.
    dest = target_dir / project_path.name
    dest.mkdir(parents=True, exist_ok=True)

    write_breadcrumb(project_path, "backup_project", dest)
    log_rollback("backup_project", project_path, dest)

    result = rsync(project_path, dest, dry_run=dry_run)
    duration = time.monotonic() - start

    verified = False
    verification_msg = "skipped (dry run)" if dry_run else ""
    if not dry_run and result.get("success"):
        verified, verification_msg = verify_no_data_loss(project_path, dest)

    if result.get("success") and not dry_run:
        remove_breadcrumb(project_path)

    return {
        "success": result.get("success", False),
        "bytes_transferred": result.get("bytes_transferred", 0),
        "files_transferred": result.get("files_transferred", 0),
        "duration_seconds": round(duration, 2),
        "target": str(dest),
        "verified": verified,
        "verification_message": verification_msg,
        "dry_run": dry_run,
    }


def verify_backup(source: Path, backup: Path) -> dict[str, Any]:
    """Verify that a backup matches its source.

    Performs:
    1. File count comparison.
    2. Total size comparison (+/- 1% tolerance for metadata differences).
    3. SHA-256 spot-check of 10 random files.

    Returns
    -------
    dict
        ``passed``, ``source_files``, ``backup_files``, ``source_bytes``,
        ``backup_bytes``, ``message``.
    """
    source = Path(source)
    backup = Path(backup)

    source_bytes = _dir_size(source)
    backup_bytes = _dir_size(backup)

    passed, message = verify_no_data_loss(source, backup)

    source_count = _file_count(source)
    backup_count = _file_count(backup)

    # Additional size tolerance check.
    size_ok = True
    if source_bytes > 0:
        ratio = backup_bytes / source_bytes
        if ratio < 0.99:
            size_ok = False
            message += f" Size ratio {ratio:.3f} is below 0.99 threshold."

    return {
        "passed": passed and size_ok,
        "source_files": source_count,
        "backup_files": backup_count,
        "source_bytes": source_bytes,
        "backup_bytes": backup_bytes,
        "message": message,
    }


def list_backups(backup_dir: Path) -> list[dict[str, Any]]:
    """List available backups inside *backup_dir* with their ages.

    Looks for directories and ``.sparseimage`` files.

    Returns
    -------
    list[dict]
        Each dict: ``name``, ``path``, ``type``, ``size_bytes``,
        ``modified``, ``age_hours``.
    """
    backup_dir = Path(backup_dir)
    backups: list[dict[str, Any]] = []

    if not backup_dir.is_dir():
        return backups

    now = datetime.now(timezone.utc)

    for entry in sorted(backup_dir.iterdir()):
        if entry.name.startswith("."):
            continue

        if entry.is_dir() or entry.suffix == ".sparseimage":
            stat = entry.stat()
            mtime = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
            age_hours = (now - mtime).total_seconds() / 3600.0

            backups.append({
                "name": entry.name,
                "path": str(entry),
                "type": "sparseimage" if entry.suffix == ".sparseimage" else "directory",
                "size_bytes": stat.st_size if entry.is_file() else _dir_size(entry),
                "modified": mtime.isoformat(),
                "age_hours": round(age_hours, 1),
            })

    return backups


def _dir_size(path: Path) -> int:
    """Total bytes of all regular files under *path*."""
    total = 0
    try:
        for dirpath, _dirs, files in os.walk(path):
            for f in files:
                fp = Path(dirpath) / f
                try:
                    total += fp.stat().st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total


def _file_count(path: Path) -> int:
    """Count regular files under *path*."""
    count = 0
    try:
        for _dirpath, _dirs, files in os.walk(path):
            count += len(files)
    except OSError:
        pass
    return count


def _error_result(message: str) -> dict[str, Any]:
    """Return a standardised error result dict."""
    logger.error(message)
    return {
        "success": False,
        "error": message,
        "bytes_transferred": 0,
        "files_transferred": 0,
        "duration_seconds": 0,
        "verified": False,
    }
