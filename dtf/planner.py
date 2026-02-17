"""Pure filter logic to build a cleanup plan from scan results.

No side effects -- the plan is a frozen data structure describing *what*
to clean, consumed later by executor.py.
"""

from __future__ import annotations

from dtf.types import (
    CleanPlan,
    CleanPlanItem,
    ScanResult,
    Severity,
)

# Ordered severity levels for comparison
_SEVERITY_ORDER: dict[Severity, int] = {
    Severity.safe: 0,
    Severity.cautious: 1,
    Severity.dangerous: 2,
}


def create_plan(
    scan_result: ScanResult,
    selected_categories: set[str] | None = None,
    max_severity: Severity = Severity.cautious,
    min_size_bytes: int = 0,
    dry_run: bool = True,
) -> CleanPlan:
    """Build a cleanup plan from scan results.

    Filters categories by name selection, severity threshold, and minimum
    size. Returns a frozen CleanPlan ready for the executor.

    Args:
        scan_result: The full scan result from discovery.scan_all().
        selected_categories: If provided, only include categories whose names
                             are in this set.  ``None`` means include all.
        max_severity: Maximum severity level to include.  Categories with a
                      higher severity are excluded.
        min_size_bytes: Exclude categories whose total scanned size is below
                        this threshold (useful for skipping trivially small
                        caches).
        dry_run: If True, the plan is marked as a dry run (executor should
                 only simulate).

    Returns:
        A frozen CleanPlan dataclass.
    """
    max_sev_order = _SEVERITY_ORDER.get(max_severity, 1)
    items: list[CleanPlanItem] = []
    total_estimated = 0

    for cat_scan in scan_result.categories:
        cat = cat_scan.category

        # Filter by name
        if selected_categories is not None and cat.name not in selected_categories:
            continue

        # Filter by severity
        cat_sev_order = _SEVERITY_ORDER.get(cat.severity, 1)
        if cat_sev_order > max_sev_order:
            continue

        # Filter by minimum size
        if cat_scan.total_size_bytes < min_size_bytes:
            continue

        # Skip categories with nothing to do
        if not cat_scan.measured_paths and not cat.commands:
            continue

        item = CleanPlanItem(
            category_name=cat.name,
            severity=cat.severity,
            paths_to_delete=cat_scan.measured_paths,
            commands_to_run=cat.commands,
            estimated_freed_bytes=cat_scan.total_size_bytes,
        )
        items.append(item)
        total_estimated += cat_scan.total_size_bytes

    return CleanPlan(
        items=tuple(items),
        total_estimated_freed_bytes=total_estimated,
        max_severity=max_severity,
        dry_run=dry_run,
    )
