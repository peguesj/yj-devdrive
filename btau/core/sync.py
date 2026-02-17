"""rsync wrapper -- portable, safe defaults for BTAU transfers.

Defaults to ``-a -v -z -P`` flags (archive, verbose, compress, progress).
Designed to work with macOS openrsync (protocol 29).
Does NOT include ``--delete`` by default for safety.
"""

from __future__ import annotations

import logging
import re
import subprocess
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_FLAGS: list[str] = ["-a", "-v", "-z", "-P"]

# Common exclusion patterns for developer projects.
DEFAULT_EXCLUDES: list[str] = [
    ".DS_Store",
    "*.pyc",
    "__pycache__",
    "node_modules",
    ".git",
    "_build",
    "deps",
]


def rsync(
    source: Path,
    target: Path,
    flags: list[str] | None = None,
    dry_run: bool = False,
    exclude: list[str] | None = None,
) -> dict[str, Any]:
    """Execute rsync from *source* to *target*.

    Parameters
    ----------
    source:
        Source path.  A trailing ``/`` is appended if absent so that rsync
        copies the *contents* rather than the directory itself.
    target:
        Destination path.  Created if it doesn't exist.
    flags:
        rsync flags; defaults to ``DEFAULT_FLAGS``.
    dry_run:
        If True, ``--dry-run`` is prepended to the flag list.
    exclude:
        Extra exclusion patterns (merged with ``DEFAULT_EXCLUDES``).

    Returns
    -------
    dict
        Parsed output via :func:`parse_rsync_output`, plus ``returncode``
        and ``raw_output``.
    """
    source = Path(source)
    target = Path(target)

    if flags is None:
        flags = list(DEFAULT_FLAGS)

    if dry_run:
        flags = ["--dry-run"] + flags

    # Merge exclusions.
    all_excludes = list(DEFAULT_EXCLUDES)
    if exclude:
        all_excludes.extend(exclude)

    cmd = ["rsync"] + flags
    for pattern in all_excludes:
        cmd.extend(["--exclude", pattern])

    # Ensure trailing slash on source for content-copy semantics.
    source_str = str(source)
    if not source_str.endswith("/"):
        source_str += "/"

    cmd.extend([source_str, str(target)])

    logger.info("rsync command: %s", " ".join(cmd))

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=3600,  # 1 hour max
        )
    except subprocess.TimeoutExpired:
        logger.error("rsync timed out after 3600 seconds")
        return {
            "success": False,
            "returncode": -1,
            "error": "timeout",
            "raw_output": "",
            "files_transferred": 0,
            "bytes_transferred": 0,
            "speed_bytes_per_sec": 0,
        }

    raw = result.stdout + result.stderr
    parsed = parse_rsync_output(raw)
    parsed["success"] = result.returncode == 0
    parsed["returncode"] = result.returncode
    parsed["raw_output"] = raw

    if result.returncode != 0:
        logger.warning("rsync exited %d: %s", result.returncode, result.stderr.strip())
    else:
        logger.info(
            "rsync complete: %d files, %d bytes",
            parsed["files_transferred"],
            parsed["bytes_transferred"],
        )

    return parsed


def parse_rsync_output(output: str) -> dict[str, Any]:
    """Extract transfer statistics from rsync's stdout/stderr.

    Handles both GNU rsync and macOS openrsync output formats.

    Returns
    -------
    dict
        ``files_transferred``, ``bytes_transferred``,
        ``speed_bytes_per_sec``, ``file_list`` (list of transferred file
        names, up to 500).
    """
    files_transferred = 0
    bytes_transferred = 0
    speed: float = 0.0
    file_list: list[str] = []

    # Try to parse "Number of files transferred: N"
    m = re.search(r"Number of (?:regular )?files transferred:\s*(\d[\d,]*)", output)
    if m:
        files_transferred = int(m.group(1).replace(",", ""))

    # Total transferred file size
    m = re.search(r"Total transferred file size:\s*([\d,]+)", output)
    if m:
        bytes_transferred = int(m.group(1).replace(",", ""))

    # Speed
    m = re.search(r"([\d,.]+)\s*bytes/sec", output)
    if m:
        speed = float(m.group(1).replace(",", ""))

    # Collect file names from verbose output (lines that look like paths).
    for line in output.splitlines():
        stripped = line.strip()
        # rsync verbose mode prints relative paths for transferred files.
        # Skip blank lines, summary lines, and lines starting with special chars.
        if (
            stripped
            and not stripped.startswith(("sent ", "total ", "Number ", "sending ", "receiving "))
            and "/" in stripped
            and not stripped.startswith(">")
            and len(file_list) < 500
        ):
            file_list.append(stripped)

    return {
        "files_transferred": files_transferred,
        "bytes_transferred": bytes_transferred,
        "speed_bytes_per_sec": speed,
        "file_list": file_list,
    }
