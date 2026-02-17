"""Tests for dtf.planner: create_plan() with various filters."""

from __future__ import annotations

from pathlib import Path

import pytest

from dtf.planner import _SEVERITY_ORDER, create_plan
from dtf.types import (
    CachePath,
    CategoryDefinition,
    CategoryScanResult,
    CleanCommand,
    CleanPlan,
    CleanPlanItem,
    MeasuredPath,
    ScanResult,
    Severity,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_scan_result(
    *category_specs: tuple[str, Severity, int, int, bool],
    tmp_path: Path | None = None,
) -> ScanResult:
    """Build a ScanResult from compact specs.

    Each spec is (name, severity, total_size_bytes, file_count, has_commands).
    """
    cat_scans = []
    total_size = 0
    total_files = 0

    for name, sev, size, files, has_cmds in category_specs:
        base_path = (tmp_path or Path("/tmp")) / name.lower().replace(" ", "_")
        cat = CategoryDefinition(
            name=name,
            description=f"{name} description",
            severity=sev,
            paths=(CachePath(pattern=str(base_path), expand_home=False),),
            commands=(
                CleanCommand(command=f"{name.lower()} clean"),
            ) if has_cmds else (),
        )
        measured = (
            MeasuredPath(
                path=base_path,
                size_bytes=size,
                file_count=files,
                pattern_source=str(base_path),
            ),
        ) if size > 0 else ()

        cat_scan = CategoryScanResult(
            category=cat,
            measured_paths=measured,
            total_size_bytes=size,
            total_file_count=files,
        )
        cat_scans.append(cat_scan)
        total_size += size
        total_files += files

    return ScanResult(
        categories=tuple(cat_scans),
        total_size_bytes=total_size,
        total_file_count=total_files,
        scan_duration_seconds=0.01,
    )


# ---------------------------------------------------------------------------
# _SEVERITY_ORDER tests
# ---------------------------------------------------------------------------


class TestSeverityOrder:
    """Tests for the _SEVERITY_ORDER constant."""

    def test_safe_is_lowest(self):
        assert _SEVERITY_ORDER[Severity.safe] == 0

    def test_cautious_is_middle(self):
        assert _SEVERITY_ORDER[Severity.cautious] == 1

    def test_dangerous_is_highest(self):
        assert _SEVERITY_ORDER[Severity.dangerous] == 2

    def test_safe_less_than_cautious(self):
        assert _SEVERITY_ORDER[Severity.safe] < _SEVERITY_ORDER[Severity.cautious]

    def test_cautious_less_than_dangerous(self):
        assert _SEVERITY_ORDER[Severity.cautious] < _SEVERITY_ORDER[Severity.dangerous]


# ---------------------------------------------------------------------------
# create_plan() tests
# ---------------------------------------------------------------------------


class TestCreatePlan:
    """Tests for create_plan()."""

    def test_basic_plan_creation(self, sample_scan_result: ScanResult):
        """Default parameters should produce a plan with relevant items."""
        plan = create_plan(sample_scan_result)
        assert isinstance(plan, CleanPlan)
        assert plan.dry_run is True
        assert plan.max_severity == Severity.cautious

    def test_plan_includes_safe_and_cautious_by_default(
        self, sample_scan_result: ScanResult
    ):
        """Default max_severity=cautious should include safe and cautious."""
        plan = create_plan(sample_scan_result)
        names = {item.category_name for item in plan.items}
        assert "Python Cache" in names  # safe
        assert "Node Modules" in names  # cautious

    def test_plan_filters_by_max_severity_safe(self, sample_scan_result: ScanResult):
        """max_severity=safe should exclude cautious and dangerous."""
        plan = create_plan(sample_scan_result, max_severity=Severity.safe)
        names = {item.category_name for item in plan.items}
        assert "Python Cache" in names
        assert "Node Modules" not in names

    def test_plan_includes_dangerous_when_allowed(self):
        """max_severity=dangerous should include all severity levels."""
        scan = _make_scan_result(
            ("Safe Cat", Severity.safe, 100, 1, False),
            ("Cautious Cat", Severity.cautious, 200, 2, False),
            ("Danger Cat", Severity.dangerous, 500, 5, True),
        )
        plan = create_plan(scan, max_severity=Severity.dangerous)
        names = {item.category_name for item in plan.items}
        assert "Safe Cat" in names
        assert "Cautious Cat" in names
        assert "Danger Cat" in names

    def test_selected_categories_filter(self, sample_scan_result: ScanResult):
        """Only categories in selected_categories should be included."""
        plan = create_plan(
            sample_scan_result,
            selected_categories={"Python Cache"},
        )
        names = {item.category_name for item in plan.items}
        assert names == {"Python Cache"}

    def test_selected_categories_empty_set(self, sample_scan_result: ScanResult):
        """An empty selected_categories set should produce an empty plan."""
        plan = create_plan(
            sample_scan_result,
            selected_categories=set(),
        )
        assert len(plan.items) == 0

    def test_selected_categories_none_includes_all(
        self, sample_scan_result: ScanResult
    ):
        """selected_categories=None should include all eligible categories."""
        plan = create_plan(sample_scan_result, selected_categories=None)
        assert len(plan.items) == 2

    def test_min_size_bytes_filter(self):
        """Categories below min_size_bytes should be excluded."""
        scan = _make_scan_result(
            ("Small", Severity.safe, 50, 1, False),
            ("Large", Severity.safe, 5000, 10, False),
        )
        plan = create_plan(scan, min_size_bytes=100)
        names = {item.category_name for item in plan.items}
        assert "Small" not in names
        assert "Large" in names

    def test_min_size_zero_includes_all(self):
        """min_size_bytes=0 should not filter anything."""
        scan = _make_scan_result(
            ("Tiny", Severity.safe, 1, 1, False),
        )
        plan = create_plan(scan, min_size_bytes=0)
        assert len(plan.items) == 1

    def test_dry_run_flag(self, sample_scan_result: ScanResult):
        """dry_run parameter should be stored in the plan."""
        plan_dry = create_plan(sample_scan_result, dry_run=True)
        plan_live = create_plan(sample_scan_result, dry_run=False)
        assert plan_dry.dry_run is True
        assert plan_live.dry_run is False

    def test_total_estimated_freed_bytes(self, sample_scan_result: ScanResult):
        """total_estimated_freed_bytes should sum all included items."""
        plan = create_plan(sample_scan_result)
        expected = sum(item.estimated_freed_bytes for item in plan.items)
        assert plan.total_estimated_freed_bytes == expected

    def test_empty_scan_result(self, empty_scan_result: ScanResult):
        """An empty scan result should produce an empty plan."""
        plan = create_plan(empty_scan_result)
        assert len(plan.items) == 0
        assert plan.total_estimated_freed_bytes == 0

    def test_category_with_zero_size_and_no_commands_skipped(self):
        """Categories with no measured paths AND no commands should be skipped."""
        scan = _make_scan_result(
            ("Empty", Severity.safe, 0, 0, False),
        )
        plan = create_plan(scan)
        assert len(plan.items) == 0

    def test_category_with_zero_size_but_commands_included(self):
        """Categories with no paths but with commands should still be included."""
        scan = _make_scan_result(
            ("Commands Only", Severity.safe, 0, 0, True),
        )
        plan = create_plan(scan)
        # The category has commands but zero measured paths and size=0.
        # The planner checks: not cat_scan.measured_paths and not cat.commands
        # Since it HAS commands, it should be included
        assert len(plan.items) == 1
        assert plan.items[0].category_name == "Commands Only"

    def test_plan_items_have_correct_severity(self):
        """Each plan item should carry the category's severity."""
        scan = _make_scan_result(
            ("Safe", Severity.safe, 100, 1, False),
            ("Cautious", Severity.cautious, 200, 2, False),
        )
        plan = create_plan(scan, max_severity=Severity.cautious)
        for item in plan.items:
            if item.category_name == "Safe":
                assert item.severity == Severity.safe
            elif item.category_name == "Cautious":
                assert item.severity == Severity.cautious

    def test_plan_items_carry_paths(self, sample_scan_result: ScanResult):
        """Plan items should include the measured paths from the scan."""
        plan = create_plan(sample_scan_result)
        for item in plan.items:
            if item.category_name == "Python Cache":
                assert len(item.paths_to_delete) == 1
                assert item.paths_to_delete[0].size_bytes == 1792

    def test_plan_items_carry_commands(self, sample_scan_result: ScanResult):
        """Plan items for categories with commands should include them."""
        plan = create_plan(sample_scan_result)
        for item in plan.items:
            if item.category_name == "Node Modules":
                assert len(item.commands_to_run) == 1
                assert "npm cache" in item.commands_to_run[0].command

    def test_plan_is_frozen(self, sample_scan_result: ScanResult):
        """CleanPlan should be frozen."""
        from dataclasses import FrozenInstanceError

        plan = create_plan(sample_scan_result)
        with pytest.raises(FrozenInstanceError):
            plan.dry_run = False  # type: ignore[misc]

    def test_multiple_filters_combine(self):
        """All filters (name, severity, size) should work together."""
        scan = _make_scan_result(
            ("Alpha", Severity.safe, 5000, 10, False),
            ("Beta", Severity.cautious, 100, 1, False),
            ("Gamma", Severity.dangerous, 50000, 100, True),
            ("Delta", Severity.safe, 10, 1, False),
        )
        plan = create_plan(
            scan,
            selected_categories={"Alpha", "Beta", "Delta"},
            max_severity=Severity.cautious,
            min_size_bytes=50,
        )
        names = {item.category_name for item in plan.items}
        # Alpha: safe, 5000 >= 50, selected -> included
        assert "Alpha" in names
        # Beta: cautious <= cautious, 100 >= 50, selected -> included
        assert "Beta" in names
        # Gamma: dangerous > cautious -> excluded
        assert "Gamma" not in names
        # Delta: safe, 10 < 50 -> excluded by min_size
        assert "Delta" not in names
