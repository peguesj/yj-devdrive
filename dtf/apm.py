"""CCEM APM client: post scan/cleanup events to the local APM dashboard.

Communicates with the CCEM APM server on localhost (default port 3031).
All functions are fire-and-forget -- failures are silently ignored so that
APM downtime never blocks cleanup operations.
"""

from __future__ import annotations

import json
import urllib.request
import urllib.error
from datetime import datetime, timezone

from dtf.types import (
    CleanReport,
    ScanResult,
    format_size,
)


def post_event(
    event_type: str,
    data: dict[str, object],
    port: int = 3031,
) -> bool:
    """POST a JSON event to the CCEM APM server.

    Args:
        event_type: Event type identifier (e.g. ``dtf.scan``, ``dtf.cleanup``).
        data: Arbitrary JSON-serializable payload.
        port: APM server port (default 3031).

    Returns:
        True if the POST succeeded (HTTP 2xx), False otherwise.
    """
    url = f"http://localhost:{port}/api/events"
    payload = {
        "type": event_type,
        "source": "dtf",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": data,
    }

    try:
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return 200 <= resp.status < 300
    except (urllib.error.URLError, OSError, ValueError):
        return False


def report_scan(scan_result: ScanResult, port: int = 3031) -> bool:
    """Report scan results to the CCEM APM dashboard.

    Args:
        scan_result: The completed scan result.
        port: APM server port.

    Returns:
        True if the event was posted successfully.
    """
    categories_summary: list[dict[str, object]] = []
    for cat_scan in scan_result.categories:
        categories_summary.append({
            "name": cat_scan.category.name,
            "severity": cat_scan.category.severity.value,
            "size_bytes": cat_scan.total_size_bytes,
            "size_human": format_size(cat_scan.total_size_bytes),
            "file_count": cat_scan.total_file_count,
        })

    data: dict[str, object] = {
        "total_size_bytes": scan_result.total_size_bytes,
        "total_size_human": format_size(scan_result.total_size_bytes),
        "total_file_count": scan_result.total_file_count,
        "scan_duration_seconds": scan_result.scan_duration_seconds,
        "category_count": len(scan_result.categories),
        "categories": categories_summary,
    }

    return post_event("dtf.scan", data, port=port)


def report_cleanup(report: CleanReport, port: int = 3031) -> bool:
    """Report cleanup results to the CCEM APM dashboard.

    Args:
        report: The completed cleanup report.
        port: APM server port.

    Returns:
        True if the event was posted successfully.
    """
    results_summary: list[dict[str, object]] = []
    for result in report.results:
        results_summary.append({
            "category_name": result.category_name,
            "bytes_freed": result.bytes_freed,
            "bytes_freed_human": format_size(result.bytes_freed),
            "paths_deleted_count": len(result.paths_deleted),
            "commands_executed_count": len(result.commands_executed),
            "error_count": len(result.errors),
        })

    data: dict[str, object] = {
        "dry_run": report.dry_run,
        "total_bytes_freed": report.total_bytes_freed,
        "total_bytes_freed_human": format_size(report.total_bytes_freed),
        "total_errors": report.total_errors,
        "duration_seconds": report.duration_seconds,
        "disk_free_before": report.disk_free_before,
        "disk_free_after": report.disk_free_after,
        "results": results_summary,
    }

    return post_event("dtf.cleanup", data, port=port)
