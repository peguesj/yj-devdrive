"""Output formatting for scan results and cleanup reports.

Produces human-readable tables, JSON, or RFC 5424 syslog format.
"""

from __future__ import annotations

import json
import os
import socket
from datetime import datetime, timezone

from dtf.types import (
    CleanReport,
    CleanResult,
    CategoryScanResult,
    LogContext,
    LogLevel,
    ProgressInfo,
    ScanResult,
    format_size,
)


# ---------------------------------------------------------------------------
# Human-readable output
# ---------------------------------------------------------------------------

def format_human(report: CleanReport | ScanResult) -> str:
    """Format a CleanReport or ScanResult as a human-readable table.

    Args:
        report: Either a ScanResult (scan-only) or CleanReport (post-cleanup).

    Returns:
        Multi-line string suitable for terminal output.
    """
    if isinstance(report, ScanResult):
        return _format_scan_human(report)
    elif isinstance(report, CleanReport):
        return _format_report_human(report)
    else:
        return f"Unknown report type: {type(report).__name__}"


def _format_scan_human(scan: ScanResult) -> str:
    """Format a ScanResult for human display."""
    lines: list[str] = []
    lines.append("=" * 60)
    lines.append("  DTF - Cache Scan Results")
    lines.append("=" * 60)
    lines.append("")

    # Column-aligned category table
    if scan.categories:
        name_width = max(len(c.category.name) for c in scan.categories)
        name_width = max(name_width, 12)

        lines.append(f"  {'Category':<{name_width}}  {'Size':>10}  {'Files':>7}  Severity")
        lines.append(f"  {'-' * name_width}  {'-' * 10}  {'-' * 7}  --------")

        for cat_scan in sorted(scan.categories, key=lambda c: c.total_size_bytes, reverse=True):
            cat = cat_scan.category
            size_str = format_size(cat_scan.total_size_bytes)
            lines.append(
                f"  {cat.name:<{name_width}}  {size_str:>10}  {cat_scan.total_file_count:>7}  {cat.severity.value}"
            )

    lines.append("")
    lines.append(f"  Total: {format_size(scan.total_size_bytes)} in {scan.total_file_count} files")
    lines.append(f"  Scan time: {scan.scan_duration_seconds:.2f}s")
    lines.append("=" * 60)
    return "\n".join(lines)


def _format_report_human(report: CleanReport) -> str:
    """Format a CleanReport for human display."""
    lines: list[str] = []
    mode = "[DRY RUN]" if report.dry_run else "[LIVE]"
    lines.append("=" * 60)
    lines.append(f"  DTF - Cleanup Report {mode}")
    lines.append("=" * 60)
    lines.append("")

    for result in sorted(report.results, key=lambda r: r.bytes_freed, reverse=True):
        status = "OK" if not result.errors else "ERRORS"
        lines.append(
            f"  {result.category_name}: "
            f"{format_size(result.bytes_freed)} freed, "
            f"{len(result.paths_deleted)} paths, "
            f"{len(result.commands_executed)} commands [{status}]"
        )
        for err in result.errors:
            lines.append(f"    ! {err}")

    lines.append("")
    lines.append(f"  Total freed: {format_size(report.total_bytes_freed)}")
    lines.append(f"  Errors: {report.total_errors}")
    lines.append(f"  Duration: {report.duration_seconds:.2f}s")

    if report.disk_free_before > 0 and report.disk_free_after > 0:
        delta = report.disk_free_after - report.disk_free_before
        direction = "+" if delta >= 0 else ""
        lines.append(
            f"  Disk free: {format_size(report.disk_free_before)} -> "
            f"{format_size(report.disk_free_after)} ({direction}{format_size(abs(delta))})"
        )

    lines.append("=" * 60)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# JSON output
# ---------------------------------------------------------------------------

def format_json(report: CleanReport | ScanResult) -> str:
    """Format a CleanReport or ScanResult as JSON.

    Args:
        report: Either a ScanResult or CleanReport.

    Returns:
        Pretty-printed JSON string.
    """
    if isinstance(report, ScanResult):
        return _format_scan_json(report)
    elif isinstance(report, CleanReport):
        return _format_report_json(report)
    else:
        return json.dumps({"error": f"Unknown type: {type(report).__name__}"})


def _scan_category_to_dict(cat_scan: CategoryScanResult) -> dict[str, object]:
    """Convert a CategoryScanResult to a JSON-serializable dict."""
    return {
        "name": cat_scan.category.name,
        "severity": cat_scan.category.severity.value,
        "total_size_bytes": cat_scan.total_size_bytes,
        "total_size_human": format_size(cat_scan.total_size_bytes),
        "total_file_count": cat_scan.total_file_count,
        "paths": [
            {
                "path": str(mp.path),
                "size_bytes": mp.size_bytes,
                "file_count": mp.file_count,
                "pattern_source": mp.pattern_source,
            }
            for mp in cat_scan.measured_paths
        ],
    }


def _clean_result_to_dict(result: CleanResult) -> dict[str, object]:
    """Convert a CleanResult to a JSON-serializable dict."""
    return {
        "category_name": result.category_name,
        "bytes_freed": result.bytes_freed,
        "bytes_freed_human": format_size(result.bytes_freed),
        "paths_deleted": [str(p) for p in result.paths_deleted],
        "commands_executed": list(result.commands_executed),
        "errors": list(result.errors),
        "duration_seconds": result.duration_seconds,
    }


def _format_scan_json(scan: ScanResult) -> str:
    """Serialize a ScanResult to JSON."""
    data = {
        "type": "scan",
        "total_size_bytes": scan.total_size_bytes,
        "total_size_human": format_size(scan.total_size_bytes),
        "total_file_count": scan.total_file_count,
        "scan_duration_seconds": scan.scan_duration_seconds,
        "categories": [_scan_category_to_dict(c) for c in scan.categories],
    }
    return json.dumps(data, indent=2)


def _format_report_json(report: CleanReport) -> str:
    """Serialize a CleanReport to JSON."""
    data = {
        "type": "cleanup",
        "dry_run": report.dry_run,
        "total_bytes_freed": report.total_bytes_freed,
        "total_bytes_freed_human": format_size(report.total_bytes_freed),
        "total_errors": report.total_errors,
        "duration_seconds": report.duration_seconds,
        "disk_free_before": report.disk_free_before,
        "disk_free_after": report.disk_free_after,
        "results": [_clean_result_to_dict(r) for r in report.results],
    }
    return json.dumps(data, indent=2)


# ---------------------------------------------------------------------------
# Syslog (RFC 5424) output
# ---------------------------------------------------------------------------

def format_syslog(
    level: LogLevel,
    context: LogContext,
    scope: str,
    message: str,
    progress: ProgressInfo | None = None,
) -> str:
    """Format a single log entry in RFC 5424 syslog format.

    Ported from legacy/dtf.py DTFLogger.format_syslog (lines 231-262).

    Args:
        level: Log severity level.
        context: Operational context (SCAN, CLEAN, etc.).
        scope: Sub-scope identifier (e.g. ``category.Python``).
        message: The log message body.
        progress: Optional progress information to embed as structured data.

    Returns:
        A single RFC 5424 formatted syslog line.
    """
    namespace = "DTF"
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    hostname = socket.gethostname()
    pid = os.getpid()

    facility = 16  # Local0
    severity_map = {
        LogLevel.DEBUG: 7,
        LogLevel.INFO: 6,
        LogLevel.WARNING: 4,
        LogLevel.ERROR: 3,
        LogLevel.CRITICAL: 2,
    }
    severity = severity_map.get(level, 6)
    priority = facility * 8 + severity

    # Build structured data element
    sd = f'[{namespace}@32473 context="{context.value}" scope="{scope}"'

    if progress is not None:
        sd += f' progress="{progress.current}/{progress.total}"'
        sd += f' percentage="{progress.percentage:.1f}"'
        if progress.current_item:
            sd += f' item="{progress.current_item[:50]}"'
        if progress.category:
            sd += f' category="{progress.category}"'
        if progress.operation:
            sd += f' operation="{progress.operation}"'

    sd += "]"

    return f"<{priority}>1 {timestamp} {hostname} {namespace} {pid} - {sd} {message}"
