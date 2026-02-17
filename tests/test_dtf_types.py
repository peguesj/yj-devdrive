"""Tests for dtf.types: frozen dataclasses, enums, and format_size()."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from dtf.types import (
    CachePath,
    CategoryDefinition,
    CategoryScanResult,
    CleanCommand,
    CleanPlan,
    CleanPlanItem,
    CleanReport,
    CleanResult,
    LogContext,
    LogLevel,
    MeasuredPath,
    OutputFormat,
    ProgressInfo,
    ScanResult,
    Severity,
    SystemInfo,
    format_size,
)


# ---------------------------------------------------------------------------
# Enum tests
# ---------------------------------------------------------------------------


class TestSeverityEnum:
    """Tests for the Severity enum."""

    def test_severity_values(self):
        assert Severity.safe.value == "safe"
        assert Severity.cautious.value == "cautious"
        assert Severity.dangerous.value == "dangerous"

    def test_severity_from_string(self):
        assert Severity("safe") is Severity.safe
        assert Severity("cautious") is Severity.cautious
        assert Severity("dangerous") is Severity.dangerous

    def test_severity_invalid_value(self):
        with pytest.raises(ValueError):
            Severity("unknown")

    def test_severity_members(self):
        assert set(Severity) == {Severity.safe, Severity.cautious, Severity.dangerous}


class TestOutputFormatEnum:
    """Tests for the OutputFormat enum."""

    def test_output_format_values(self):
        assert OutputFormat.human.value == "human"
        assert OutputFormat.json.value == "json"
        assert OutputFormat.syslog.value == "syslog"

    def test_output_format_from_string(self):
        assert OutputFormat("human") is OutputFormat.human
        assert OutputFormat("json") is OutputFormat.json
        assert OutputFormat("syslog") is OutputFormat.syslog


class TestLogLevelEnum:
    """Tests for the LogLevel enum."""

    def test_all_levels_exist(self):
        expected = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        assert {lvl.value for lvl in LogLevel} == expected

    def test_log_level_from_string(self):
        assert LogLevel("DEBUG") is LogLevel.DEBUG
        assert LogLevel("CRITICAL") is LogLevel.CRITICAL


class TestLogContextEnum:
    """Tests for the LogContext enum."""

    def test_all_contexts_exist(self):
        expected = {"SCAN", "CLEAN", "INIT", "UI", "COMMAND", "PATH"}
        assert {ctx.value for ctx in LogContext} == expected


# ---------------------------------------------------------------------------
# Frozen dataclass tests
# ---------------------------------------------------------------------------


class TestCachePath:
    """Tests for the CachePath frozen dataclass."""

    def test_defaults(self):
        cp = CachePath(pattern="~/.cache/pip")
        assert cp.pattern == "~/.cache/pip"
        assert cp.expand_home is True
        assert cp.description == ""

    def test_custom_values(self):
        cp = CachePath(pattern="/tmp/test", expand_home=False, description="test path")
        assert cp.pattern == "/tmp/test"
        assert cp.expand_home is False
        assert cp.description == "test path"

    def test_frozen(self):
        cp = CachePath(pattern="test")
        with pytest.raises(FrozenInstanceError):
            cp.pattern = "modified"  # type: ignore[misc]

    def test_equality(self):
        a = CachePath(pattern="~/.cache/pip")
        b = CachePath(pattern="~/.cache/pip")
        assert a == b

    def test_inequality(self):
        a = CachePath(pattern="~/.cache/pip")
        b = CachePath(pattern="~/.cache/npm")
        assert a != b


class TestCleanCommand:
    """Tests for the CleanCommand frozen dataclass."""

    def test_defaults(self):
        cmd = CleanCommand(command="pip cache purge")
        assert cmd.command == "pip cache purge"
        assert cmd.check_command == ""
        assert cmd.description == ""
        assert cmd.requires_sudo is False

    def test_full_construction(self):
        cmd = CleanCommand(
            command="docker system prune -af",
            check_command="command -v docker",
            description="Prune Docker",
            requires_sudo=True,
        )
        assert cmd.requires_sudo is True
        assert cmd.check_command == "command -v docker"

    def test_frozen(self):
        cmd = CleanCommand(command="test")
        with pytest.raises(FrozenInstanceError):
            cmd.command = "modified"  # type: ignore[misc]


class TestCategoryDefinition:
    """Tests for the CategoryDefinition frozen dataclass."""

    def test_minimal_construction(self):
        cat = CategoryDefinition(
            name="Test",
            description="Test category",
            severity=Severity.safe,
        )
        assert cat.name == "Test"
        assert cat.paths == ()
        assert cat.commands == ()
        assert cat.requires == ()
        assert cat.tags == ()
        assert cat.enabled is True

    def test_full_construction(self, safe_category: CategoryDefinition):
        assert safe_category.name == "Python Cache"
        assert safe_category.severity == Severity.safe
        assert len(safe_category.paths) == 1
        assert safe_category.tags == ("dev",)
        assert safe_category.enabled is True

    def test_frozen(self, safe_category: CategoryDefinition):
        with pytest.raises(FrozenInstanceError):
            safe_category.name = "Modified"  # type: ignore[misc]

    def test_paths_are_tuple(self):
        cat = CategoryDefinition(
            name="Test",
            description="Test",
            severity=Severity.safe,
            paths=(CachePath(pattern="a"), CachePath(pattern="b")),
        )
        assert isinstance(cat.paths, tuple)
        assert len(cat.paths) == 2


class TestMeasuredPath:
    """Tests for the MeasuredPath frozen dataclass."""

    def test_construction(self):
        mp = MeasuredPath(
            path=Path("/tmp/test"),
            size_bytes=1024,
            file_count=5,
            pattern_source="~/.cache/pip",
        )
        assert mp.path == Path("/tmp/test")
        assert mp.size_bytes == 1024
        assert mp.file_count == 5
        assert mp.pattern_source == "~/.cache/pip"

    def test_defaults(self):
        mp = MeasuredPath(path=Path("/x"), size_bytes=0, file_count=0)
        assert mp.pattern_source == ""

    def test_frozen(self):
        mp = MeasuredPath(path=Path("/x"), size_bytes=0, file_count=0)
        with pytest.raises(FrozenInstanceError):
            mp.size_bytes = 999  # type: ignore[misc]


class TestCategoryScanResult:
    """Tests for the CategoryScanResult frozen dataclass."""

    def test_defaults(self, safe_category: CategoryDefinition):
        csr = CategoryScanResult(category=safe_category)
        assert csr.measured_paths == ()
        assert csr.total_size_bytes == 0
        assert csr.total_file_count == 0

    def test_with_data(self, safe_category: CategoryDefinition):
        mp = MeasuredPath(path=Path("/tmp"), size_bytes=100, file_count=1)
        csr = CategoryScanResult(
            category=safe_category,
            measured_paths=(mp,),
            total_size_bytes=100,
            total_file_count=1,
        )
        assert len(csr.measured_paths) == 1
        assert csr.total_size_bytes == 100


class TestScanResult:
    """Tests for the ScanResult frozen dataclass."""

    def test_defaults(self):
        sr = ScanResult()
        assert sr.categories == ()
        assert sr.total_size_bytes == 0
        assert sr.total_file_count == 0
        assert sr.scan_duration_seconds == 0.0

    def test_with_data(self, sample_scan_result: ScanResult):
        assert len(sample_scan_result.categories) == 2
        assert sample_scan_result.total_size_bytes == 1984
        assert sample_scan_result.total_file_count == 5


class TestCleanPlanItem:
    """Tests for the CleanPlanItem frozen dataclass."""

    def test_defaults(self):
        item = CleanPlanItem(
            category_name="Test",
            severity=Severity.safe,
        )
        assert item.paths_to_delete == ()
        assert item.commands_to_run == ()
        assert item.estimated_freed_bytes == 0


class TestCleanPlan:
    """Tests for the CleanPlan frozen dataclass."""

    def test_defaults(self):
        plan = CleanPlan()
        assert plan.items == ()
        assert plan.total_estimated_freed_bytes == 0
        assert plan.max_severity == Severity.safe
        assert plan.dry_run is True

    def test_with_items(self, sample_clean_plan: CleanPlan):
        assert len(sample_clean_plan.items) == 1
        assert sample_clean_plan.total_estimated_freed_bytes == 1792


class TestCleanResult:
    """Tests for the CleanResult frozen dataclass."""

    def test_defaults(self):
        cr = CleanResult(category_name="Test")
        assert cr.paths_deleted == ()
        assert cr.commands_executed == ()
        assert cr.bytes_freed == 0
        assert cr.errors == ()
        assert cr.duration_seconds == 0.0


class TestCleanReport:
    """Tests for the CleanReport frozen dataclass."""

    def test_defaults(self):
        report = CleanReport()
        assert report.results == ()
        assert report.total_bytes_freed == 0
        assert report.total_errors == 0
        assert report.dry_run is True
        assert report.disk_free_before == 0
        assert report.disk_free_after == 0


class TestSystemInfo:
    """Tests for the SystemInfo frozen dataclass."""

    def test_defaults(self):
        si = SystemInfo()
        assert si.os_name == ""
        assert si.package_managers == ()
        assert si.runtimes == ()
        assert si.is_root is False

    def test_full_construction(self, full_system_info: SystemInfo):
        assert full_system_info.os_name == "darwin"
        assert "node" in full_system_info.runtimes
        assert "brew" in full_system_info.package_managers
        assert full_system_info.disk_used_percent == 50.0


class TestProgressInfo:
    """Tests for the ProgressInfo frozen dataclass."""

    def test_defaults(self):
        pi = ProgressInfo()
        assert pi.current == 0
        assert pi.total == 0
        assert pi.percentage == 0.0
        assert pi.current_item == ""

    def test_full_construction(self):
        pi = ProgressInfo(
            current=5,
            total=10,
            percentage=50.0,
            current_item="Python Cache",
            category="python",
            operation="scan",
        )
        assert pi.current == 5
        assert pi.category == "python"


# ---------------------------------------------------------------------------
# format_size() tests
# ---------------------------------------------------------------------------


class TestFormatSize:
    """Tests for the format_size() utility function."""

    def test_zero_bytes(self):
        assert format_size(0) == "0.0 B"

    def test_bytes(self):
        assert format_size(500) == "500.0 B"

    def test_kilobytes(self):
        result = format_size(1024)
        assert result == "1.0 KB"

    def test_megabytes(self):
        result = format_size(1024 * 1024)
        assert result == "1.0 MB"

    def test_gigabytes(self):
        result = format_size(1024 ** 3)
        assert result == "1.0 GB"

    def test_terabytes(self):
        result = format_size(1024 ** 4)
        assert result == "1.0 TB"

    def test_petabytes(self):
        result = format_size(1024 ** 5)
        assert result == "1.0 PB"

    def test_fractional(self):
        result = format_size(1536)  # 1.5 KB
        assert result == "1.5 KB"

    def test_large_fractional(self):
        result = format_size(int(2.7 * 1024 * 1024))
        assert "MB" in result
        assert result.startswith("2.7")

    def test_negative_bytes(self):
        # format_size uses abs() comparison, should still produce a result
        result = format_size(-1024)
        assert "KB" in result

    def test_one_byte(self):
        assert format_size(1) == "1.0 B"

    def test_just_under_kb(self):
        result = format_size(1023)
        assert "B" in result
        assert "KB" not in result
