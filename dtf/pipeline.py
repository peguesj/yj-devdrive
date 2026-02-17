"""Composable orchestrator: wires system detection, registry, discovery,
planner, executor, and reporter into complete pipelines.
"""

from __future__ import annotations

from pathlib import Path

from dtf.types import (
    CleanPlan,
    CleanReport,
    OutputFormat,
    ScanResult,
    Severity,
)
from dtf.system import get_system_info
from dtf.registry import filter_by_system, load_all_categories
from dtf.discovery import scan_all
from dtf.planner import create_plan
from dtf.executor import execute_plan
from dtf.reporter import format_human, format_json


def run_scan(categories_dir: Path | None = None) -> ScanResult:
    """Full scan pipeline: detect system -> load categories -> filter -> scan.

    Args:
        categories_dir: Optional override for the YAML categories directory.

    Returns:
        A frozen ScanResult with per-category measurements.
    """
    system_info = get_system_info()
    all_cats = load_all_categories(categories_dir)
    filtered = filter_by_system(all_cats, system_info)
    return scan_all(filtered)


def run_cleanup(
    scan_result: ScanResult | None = None,
    selected: set[str] | None = None,
    max_severity: Severity = Severity.cautious,
    dry_run: bool = True,
    force: bool = False,
    output_format: OutputFormat = OutputFormat.human,
    max_workers: int = 8,
) -> CleanReport:
    """Full cleanup pipeline: (scan) -> plan -> execute.

    Args:
        scan_result: Pre-computed scan result.  If None, a fresh scan is run.
        selected: Optional set of category names to include.
        max_severity: Maximum severity level to include in the plan.
        dry_run: If True, simulate without deleting.
        force: If True, skip any safety prompts (reserved for CLI layer).
        output_format: Desired output format (used by callers for reporting).
        max_workers: Thread pool size for concurrent cleanup.

    Returns:
        A frozen CleanReport with per-category results.
    """
    if scan_result is None:
        scan_result = run_scan()

    plan: CleanPlan = create_plan(
        scan_result,
        selected_categories=selected,
        max_severity=max_severity,
        dry_run=dry_run,
    )

    return execute_plan(plan, max_workers=max_workers)


def run_full(
    dry_run: bool = True,
    force: bool = False,
    severity: str = "cautious",
    output_format: str = "human",
    categories_dir: Path | None = None,
    selected: set[str] | None = None,
    max_workers: int = 8,
) -> str:
    """Single entry point: scan + cleanup + report.

    Accepts string arguments (suitable for CLI integration) and returns
    the formatted report string.

    Args:
        dry_run: If True, simulate without deleting.
        force: If True, skip safety prompts.
        severity: Max severity as string: "safe", "cautious", or "dangerous".
        output_format: Output format string: "human" or "json".
        categories_dir: Optional override for categories directory.
        selected: Optional set of category names to include.
        max_workers: Thread pool size for concurrent cleanup.

    Returns:
        Formatted report string (human-readable or JSON).
    """
    # Convert string args to enums
    try:
        sev = Severity(severity)
    except ValueError:
        sev = Severity.cautious

    try:
        fmt = OutputFormat(output_format)
    except ValueError:
        fmt = OutputFormat.human

    scan_result = run_scan(categories_dir)
    report = run_cleanup(
        scan_result=scan_result,
        selected=selected,
        max_severity=sev,
        dry_run=dry_run,
        force=force,
        output_format=fmt,
        max_workers=max_workers,
    )

    if fmt == OutputFormat.json:
        return format_json(report)
    else:
        return format_human(report)
