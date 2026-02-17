"""Safety mechanisms for BTAU operations.

Core principle: NEVER delete originals before verification passes.

Provides:
- Pre-flight space checks (110% headroom)
- Breadcrumb files to mark in-progress operations
- Rollback logging
- Atomic file writes (write-tmp, verify, rename)
- Post-operation data-loss verification
"""

from __future__ import annotations

import hashlib
import logging
import os
import random
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_CONFIG_DIR = Path.home() / ".config" / "btau"
_ROLLBACK_LOG = _CONFIG_DIR / "rollback.log"
_BREADCRUMB_NAME = ".btau_breadcrumb"


def preflight_check(
    source: Path,
    target: Path,
    required_bytes: int,
) -> tuple[bool, str]:
    """Verify that *target* has >= 110% of *required_bytes* free.

    Parameters
    ----------
    source:
        The source path (used for logging context only).
    target:
        The destination path whose filesystem will be checked.
    required_bytes:
        The number of bytes the operation needs.

    Returns
    -------
    (pass, message)
        A boolean and a human-readable status string.
    """
    target = Path(target)
    if not target.exists():
        target.mkdir(parents=True, exist_ok=True)

    usage = shutil.disk_usage(target)
    needed = int(required_bytes * 1.10)  # 110% headroom

    if usage.free >= needed:
        return True, (
            f"OK: {usage.free:,} bytes free on target "
            f"(need {needed:,}, source={source})"
        )

    return False, (
        f"FAIL: Only {usage.free:,} bytes free on target "
        f"(need {needed:,} = 110% of {required_bytes:,}, source={source})"
    )


def write_breadcrumb(source: Path, operation: str, target: Path) -> None:
    """Write a ``.btau_breadcrumb`` marker at *source* recording an in-progress operation.

    The breadcrumb is an atomic write so partial files are never left behind.
    """
    source = Path(source)
    breadcrumb = source / _BREADCRUMB_NAME
    ts = datetime.now(timezone.utc).isoformat()
    content = (
        f"operation={operation}\n"
        f"target={target}\n"
        f"started={ts}\n"
        f"pid={os.getpid()}\n"
    )
    atomic_write(breadcrumb, content)
    logger.info("Wrote breadcrumb at %s for %s", breadcrumb, operation)


def remove_breadcrumb(source: Path) -> None:
    """Remove a breadcrumb marker after a successful operation."""
    breadcrumb = Path(source) / _BREADCRUMB_NAME
    if breadcrumb.exists():
        breadcrumb.unlink()
        logger.info("Removed breadcrumb at %s", breadcrumb)


def log_rollback(operation: str, source: Path, target: Path) -> None:
    """Append a rollback record to ``~/.config/btau/rollback.log``.

    Each line is a tab-separated record of timestamp, operation, source, target.
    """
    _CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).isoformat()
    line = f"{ts}\t{operation}\t{source}\t{target}\n"
    with open(_ROLLBACK_LOG, "a") as f:
        f.write(line)
    logger.info("Logged rollback: %s %s -> %s", operation, source, target)


def atomic_write(path: Path, content: bytes | str) -> None:
    """Safely write *content* to *path* via tmp-file + rename.

    1. Write to a temporary file in the same directory.
    2. Flush and fsync.
    3. Rename atomically over the target path.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    if isinstance(content, str):
        content_bytes = content.encode("utf-8")
    else:
        content_bytes = content

    fd, tmp_path = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    try:
        os.write(fd, content_bytes)
        os.fsync(fd)
        os.close(fd)
        os.rename(tmp_path, path)
    except Exception:
        os.close(fd) if not os.get_inheritable(fd) else None
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise

    logger.debug("Atomic write complete: %s (%d bytes)", path, len(content_bytes))


def verify_no_data_loss(source: Path, backup: Path) -> tuple[bool, str]:
    """Compare *source* and *backup* to ensure no data was lost.

    Checks:
    1. File count: backup must have >= source file count.
    2. SHA-256 of up to 10 randomly sampled files must match.

    Returns
    -------
    (pass, message)
        Boolean and human-readable description.
    """
    source = Path(source)
    backup = Path(backup)

    source_files = _collect_files(source)
    backup_files = _collect_files(backup)

    if len(backup_files) < len(source_files):
        return False, (
            f"File count mismatch: source has {len(source_files)} files, "
            f"backup has {len(backup_files)}"
        )

    # Build a mapping of relative paths for the backup.
    backup_rel: dict[str, Path] = {}
    for bf in backup_files:
        try:
            rel = bf.relative_to(backup)
            backup_rel[str(rel)] = bf
        except ValueError:
            continue

    # Sample up to 10 source files and verify checksums.
    sample_size = min(10, len(source_files))
    if sample_size == 0:
        return True, "Both source and backup are empty -- trivially verified."

    sample = random.sample(source_files, sample_size)
    mismatches: list[str] = []

    for sf in sample:
        try:
            rel = str(sf.relative_to(source))
        except ValueError:
            continue

        bf = backup_rel.get(rel)
        if bf is None:
            mismatches.append(f"Missing in backup: {rel}")
            continue

        src_hash = _sha256(sf)
        bak_hash = _sha256(bf)
        if src_hash != bak_hash:
            mismatches.append(f"Checksum mismatch: {rel}")

    if mismatches:
        detail = "; ".join(mismatches)
        return False, f"Verification failed ({len(mismatches)} issues): {detail}"

    return True, (
        f"Verified: {len(source_files)} files in source, "
        f"{len(backup_files)} in backup, "
        f"{sample_size} samples matched by SHA-256."
    )


def _collect_files(root: Path) -> list[Path]:
    """Recursively collect all regular files under *root*."""
    files: list[Path] = []
    if not root.is_dir():
        return files
    for dirpath, _dirnames, filenames in os.walk(root):
        for fn in filenames:
            fp = Path(dirpath) / fn
            if fp.is_file() and not fp.name.startswith(".btau"):
                files.append(fp)
    return files


def _sha256(path: Path) -> str:
    """Return the hex SHA-256 digest of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()
