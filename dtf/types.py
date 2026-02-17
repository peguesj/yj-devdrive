"""DTF core types: frozen dataclasses and enums for the cleanup pipeline.

Ported from ~/tools/dtf.py:44-75 and unified across dtf.py, dtf.d, dtf.sh.
All domain types are frozen (immutable) to enforce functional purity in the
scan/plan/report pipeline. Only the executor crosses the side-effect boundary.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Sequence


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class Severity(Enum):
    """Risk level for a cache cleanup operation."""
    safe = "safe"           # Always safe to delete (pip cache, __pycache__, etc.)
    cautious = "cautious"   # Usually safe but may require reinstall (node_modules, _build)
    dangerous = "dangerous" # May break things or lose data (Docker volumes, .env backups)


class OutputFormat(Enum):
    """Reporter output formats."""
    human = "human"
    json = "json"
    syslog = "syslog"


class LogLevel(Enum):
    """Syslog-compatible log levels."""
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class LogContext(Enum):
    """Operational context for structured logging."""
    SCAN = "SCAN"
    CLEAN = "CLEAN"
    INIT = "INIT"
    UI = "UI"
    COMMAND = "COMMAND"
    PATH = "PATH"


# ---------------------------------------------------------------------------
# Category definition types (loaded from YAML)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CachePath:
    """A single glob pattern or literal path to scan."""
    pattern: str
    expand_home: bool = True
    description: str = ""


@dataclass(frozen=True)
class CleanCommand:
    """A CLI command to run for cleanup (e.g., 'pip cache purge')."""
    command: str
    check_command: str = ""   # Command to verify tool exists before running
    description: str = ""
    requires_sudo: bool = False


@dataclass(frozen=True)
class CategoryDefinition:
    """A cache category as defined in a YAML file.

    Loaded by registry.py, consumed by discovery.py and planner.py.
    """
    name: str
    description: str
    severity: Severity
    paths: tuple[CachePath, ...] = ()
    commands: tuple[CleanCommand, ...] = ()
    requires: tuple[str, ...] = ()  # Runtime/tool requirements (e.g., "node", "docker")
    tags: tuple[str, ...] = ()      # For filtering (e.g., "dev", "build", "app")
    enabled: bool = True


# ---------------------------------------------------------------------------
# Scan result types (produced by discovery.py)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class MeasuredPath:
    """A resolved path with its measured size and file count."""
    path: Path
    size_bytes: int
    file_count: int
    pattern_source: str = ""  # The glob pattern that matched this path


@dataclass(frozen=True)
class CategoryScanResult:
    """Scan results for a single category."""
    category: CategoryDefinition
    measured_paths: tuple[MeasuredPath, ...] = ()
    total_size_bytes: int = 0
    total_file_count: int = 0


@dataclass(frozen=True)
class ScanResult:
    """Complete scan results across all categories."""
    categories: tuple[CategoryScanResult, ...] = ()
    total_size_bytes: int = 0
    total_file_count: int = 0
    scan_duration_seconds: float = 0.0


# ---------------------------------------------------------------------------
# Plan types (produced by planner.py)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CleanPlanItem:
    """A single item in a cleanup plan."""
    category_name: str
    severity: Severity
    paths_to_delete: tuple[MeasuredPath, ...] = ()
    commands_to_run: tuple[CleanCommand, ...] = ()
    estimated_freed_bytes: int = 0


@dataclass(frozen=True)
class CleanPlan:
    """A complete cleanup plan ready for execution."""
    items: tuple[CleanPlanItem, ...] = ()
    total_estimated_freed_bytes: int = 0
    max_severity: Severity = Severity.safe
    dry_run: bool = True


# ---------------------------------------------------------------------------
# Report types (produced by executor.py, formatted by reporter.py)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CleanResult:
    """Result of cleaning a single item."""
    category_name: str
    paths_deleted: tuple[Path, ...] = ()
    commands_executed: tuple[str, ...] = ()
    bytes_freed: int = 0
    errors: tuple[str, ...] = ()
    duration_seconds: float = 0.0


@dataclass(frozen=True)
class CleanReport:
    """Complete cleanup report."""
    results: tuple[CleanResult, ...] = ()
    total_bytes_freed: int = 0
    total_errors: int = 0
    duration_seconds: float = 0.0
    dry_run: bool = True
    disk_free_before: int = 0
    disk_free_after: int = 0


# ---------------------------------------------------------------------------
# System types (produced by system.py)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SystemInfo:
    """Detected system information."""
    os_name: str = ""
    os_version: str = ""
    cpu_arch: str = ""
    hostname: str = ""
    username: str = ""
    is_root: bool = False
    has_sudo: bool = False
    package_managers: tuple[str, ...] = ()
    runtimes: tuple[str, ...] = ()
    disk_total_bytes: int = 0
    disk_free_bytes: int = 0
    disk_used_percent: float = 0.0


# ---------------------------------------------------------------------------
# Progress types (for UI updates)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ProgressInfo:
    """Progress information for UI display."""
    current: int = 0
    total: int = 0
    percentage: float = 0.0
    current_item: str = ""
    category: str = ""
    operation: str = ""


# ---------------------------------------------------------------------------
# Utility functions
# ---------------------------------------------------------------------------

def format_size(size_bytes: int) -> str:
    """Format byte count as human-readable string."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(size_bytes) < 1024.0:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.1f} PB"
