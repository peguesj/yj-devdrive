"""Tests for dtf.reporter: format_human(), format_json(), format_syslog()."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dtf.reporter import format_human, format_json, format_syslog
from dtf.types import (
    CategoryDefinition,
    CategoryScanResult,
    CleanReport,
    CleanResult,
    LogContext,
    LogLevel,
    MeasuredPath,
    ProgressInfo,
    ScanResult,
    Severity,
)


# ---------------------------------------------------------------------------
# format_human() tests - CleanReport
# ---------------------------------------------------------------------------


class TestFormatHumanReport:
    """Tests for format_human() with CleanReport input."""

    def test_basic_output(self, sample_clean_report: CleanReport):
        """Should produce a string with DTF header and key sections."""
        output = format_human(sample_clean_report)
        assert isinstance(output, str)
        assert "DTF" in output
        assert "Cleanup Report" in output

    def test_dry_run_indicator(self, sample_clean_report: CleanReport):
        """Dry-run report should contain [DRY RUN]."""
        output = format_human(sample_clean_report)
        assert "[DRY RUN]" in output

    def test_live_run_indicator(self):
        """Live report should contain [LIVE]."""
        report = CleanReport(dry_run=False)
        output = format_human(report)
        assert "[LIVE]" in output

    def test_includes_category_name(self, sample_clean_report: CleanReport):
        """Output should include the category name."""
        output = format_human(sample_clean_report)
        assert "Python Cache" in output

    def test_includes_bytes_freed(self, sample_clean_report: CleanReport):
        """Output should include human-readable bytes freed."""
        output = format_human(sample_clean_report)
        assert "freed" in output

    def test_includes_total_errors(self, sample_clean_report: CleanReport):
        """Output should include error count."""
        output = format_human(sample_clean_report)
        assert "Errors: 0" in output

    def test_includes_duration(self, sample_clean_report: CleanReport):
        """Output should include duration."""
        output = format_human(sample_clean_report)
        assert "Duration:" in output

    def test_includes_disk_free_delta(self, sample_clean_report: CleanReport):
        """When disk_free_before and after are set, delta should be shown."""
        output = format_human(sample_clean_report)
        assert "Disk free:" in output
        assert "->" in output

    def test_no_disk_free_when_zero(self):
        """When disk_free_before is 0, disk free line should not appear."""
        report = CleanReport(dry_run=True, disk_free_before=0, disk_free_after=0)
        output = format_human(report)
        assert "Disk free:" not in output

    def test_error_results_shown(self):
        """Results with errors should show error messages."""
        result = CleanResult(
            category_name="Broken",
            errors=("Permission denied: /root/cache",),
        )
        report = CleanReport(
            results=(result,),
            total_errors=1,
            dry_run=True,
        )
        output = format_human(report)
        assert "ERRORS" in output
        assert "Permission denied" in output

    def test_empty_report(self):
        """An empty report should still produce valid output."""
        report = CleanReport()
        output = format_human(report)
        assert "DTF" in output
        assert "Total freed: 0.0 B" in output


# ---------------------------------------------------------------------------
# format_human() tests - ScanResult
# ---------------------------------------------------------------------------


class TestFormatHumanScan:
    """Tests for format_human() with ScanResult input."""

    def test_scan_result_header(self):
        """ScanResult should produce 'Cache Scan Results' header."""
        scan = ScanResult()
        output = format_human(scan)
        assert "Cache Scan Results" in output

    def test_scan_with_categories(self):
        """Scan results should list categories with sizes."""
        cat = CategoryDefinition(
            name="Python",
            description="Python caches",
            severity=Severity.safe,
        )
        mp = MeasuredPath(path=Path("/tmp/pycache"), size_bytes=2048, file_count=5)
        cat_scan = CategoryScanResult(
            category=cat,
            measured_paths=(mp,),
            total_size_bytes=2048,
            total_file_count=5,
        )
        scan = ScanResult(
            categories=(cat_scan,),
            total_size_bytes=2048,
            total_file_count=5,
            scan_duration_seconds=0.5,
        )
        output = format_human(scan)
        assert "Python" in output
        assert "safe" in output
        assert "5" in output  # file count
        assert "Scan time:" in output

    def test_scan_total_line(self):
        """Output should include a total line."""
        scan = ScanResult(total_size_bytes=1024, total_file_count=10)
        output = format_human(scan)
        assert "Total:" in output

    def test_unknown_type_returns_message(self):
        """Passing an unknown type should return an error message."""
        output = format_human("not a report")  # type: ignore[arg-type]
        assert "Unknown report type" in output


# ---------------------------------------------------------------------------
# format_json() tests - CleanReport
# ---------------------------------------------------------------------------


class TestFormatJsonReport:
    """Tests for format_json() with CleanReport input."""

    def test_valid_json(self, sample_clean_report: CleanReport):
        """Output should be valid JSON."""
        output = format_json(sample_clean_report)
        parsed = json.loads(output)
        assert isinstance(parsed, dict)

    def test_type_field(self, sample_clean_report: CleanReport):
        """JSON should have type='cleanup'."""
        parsed = json.loads(format_json(sample_clean_report))
        assert parsed["type"] == "cleanup"

    def test_includes_dry_run(self, sample_clean_report: CleanReport):
        """JSON should include dry_run field."""
        parsed = json.loads(format_json(sample_clean_report))
        assert parsed["dry_run"] is True

    def test_includes_totals(self, sample_clean_report: CleanReport):
        """JSON should include total_bytes_freed and total_errors."""
        parsed = json.loads(format_json(sample_clean_report))
        assert "total_bytes_freed" in parsed
        assert "total_bytes_freed_human" in parsed
        assert "total_errors" in parsed

    def test_includes_results_array(self, sample_clean_report: CleanReport):
        """JSON should include a results array with per-category data."""
        parsed = json.loads(format_json(sample_clean_report))
        assert "results" in parsed
        assert isinstance(parsed["results"], list)
        assert len(parsed["results"]) == 1

    def test_result_fields(self, sample_clean_report: CleanReport):
        """Each result in JSON should have expected fields."""
        parsed = json.loads(format_json(sample_clean_report))
        result = parsed["results"][0]
        assert result["category_name"] == "Python Cache"
        assert "bytes_freed" in result
        assert "bytes_freed_human" in result
        assert "paths_deleted" in result
        assert "commands_executed" in result
        assert "errors" in result
        assert "duration_seconds" in result

    def test_includes_disk_free(self, sample_clean_report: CleanReport):
        """JSON should include disk_free_before and disk_free_after."""
        parsed = json.loads(format_json(sample_clean_report))
        assert "disk_free_before" in parsed
        assert "disk_free_after" in parsed

    def test_empty_report(self):
        """Empty report should produce valid JSON."""
        report = CleanReport()
        parsed = json.loads(format_json(report))
        assert parsed["results"] == []
        assert parsed["total_bytes_freed"] == 0


# ---------------------------------------------------------------------------
# format_json() tests - ScanResult
# ---------------------------------------------------------------------------


class TestFormatJsonScan:
    """Tests for format_json() with ScanResult input."""

    def test_valid_json(self):
        """Output should be valid JSON."""
        scan = ScanResult()
        parsed = json.loads(format_json(scan))
        assert isinstance(parsed, dict)

    def test_type_field(self):
        """JSON should have type='scan'."""
        scan = ScanResult()
        parsed = json.loads(format_json(scan))
        assert parsed["type"] == "scan"

    def test_includes_totals(self):
        """JSON should include total_size_bytes and total_file_count."""
        scan = ScanResult(total_size_bytes=5000, total_file_count=20)
        parsed = json.loads(format_json(scan))
        assert parsed["total_size_bytes"] == 5000
        assert parsed["total_file_count"] == 20
        assert "total_size_human" in parsed

    def test_categories_array(self):
        """JSON should include categories array."""
        cat = CategoryDefinition(
            name="Test",
            description="Test",
            severity=Severity.safe,
        )
        cat_scan = CategoryScanResult(
            category=cat,
            total_size_bytes=100,
            total_file_count=1,
        )
        scan = ScanResult(categories=(cat_scan,))
        parsed = json.loads(format_json(scan))
        assert len(parsed["categories"]) == 1
        assert parsed["categories"][0]["name"] == "Test"
        assert parsed["categories"][0]["severity"] == "safe"

    def test_category_paths_included(self):
        """Each category in JSON should include its measured paths."""
        cat = CategoryDefinition(
            name="Test",
            description="Test",
            severity=Severity.safe,
        )
        mp = MeasuredPath(
            path=Path("/tmp/test"),
            size_bytes=200,
            file_count=3,
            pattern_source="~/.cache/test",
        )
        cat_scan = CategoryScanResult(
            category=cat,
            measured_paths=(mp,),
            total_size_bytes=200,
            total_file_count=3,
        )
        scan = ScanResult(categories=(cat_scan,))
        parsed = json.loads(format_json(scan))
        paths = parsed["categories"][0]["paths"]
        assert len(paths) == 1
        assert paths[0]["path"] == "/tmp/test"
        assert paths[0]["size_bytes"] == 200
        assert paths[0]["pattern_source"] == "~/.cache/test"

    def test_unknown_type_returns_error_json(self):
        """Passing an unknown type should return JSON with error field."""
        output = format_json("not a report")  # type: ignore[arg-type]
        parsed = json.loads(output)
        assert "error" in parsed


# ---------------------------------------------------------------------------
# format_syslog() tests
# ---------------------------------------------------------------------------


class TestFormatSyslog:
    """Tests for format_syslog()."""

    def test_basic_syslog_format(self):
        """Output should be a properly structured syslog line."""
        output = format_syslog(
            level=LogLevel.INFO,
            context=LogContext.SCAN,
            scope="category.Python",
            message="Scanning Python caches",
        )
        assert isinstance(output, str)
        # RFC 5424: <priority>version timestamp hostname app-name procid msgid sd msg
        assert output.startswith("<")
        assert "DTF" in output
        assert "category.Python" in output
        assert "Scanning Python caches" in output

    def test_priority_calculation_info(self):
        """INFO level with Local0 facility should produce priority = 16*8 + 6 = 134."""
        output = format_syslog(
            level=LogLevel.INFO,
            context=LogContext.SCAN,
            scope="test",
            message="test",
        )
        assert output.startswith("<134>")

    def test_priority_calculation_error(self):
        """ERROR level should produce priority = 16*8 + 3 = 131."""
        output = format_syslog(
            level=LogLevel.ERROR,
            context=LogContext.CLEAN,
            scope="test",
            message="error occurred",
        )
        assert output.startswith("<131>")

    def test_priority_calculation_warning(self):
        """WARNING level should produce priority = 16*8 + 4 = 132."""
        output = format_syslog(
            level=LogLevel.WARNING,
            context=LogContext.COMMAND,
            scope="test",
            message="warning",
        )
        assert output.startswith("<132>")

    def test_priority_calculation_debug(self):
        """DEBUG level should produce priority = 16*8 + 7 = 135."""
        output = format_syslog(
            level=LogLevel.DEBUG,
            context=LogContext.INIT,
            scope="test",
            message="debug",
        )
        assert output.startswith("<135>")

    def test_priority_calculation_critical(self):
        """CRITICAL level should produce priority = 16*8 + 2 = 130."""
        output = format_syslog(
            level=LogLevel.CRITICAL,
            context=LogContext.CLEAN,
            scope="test",
            message="critical",
        )
        assert output.startswith("<130>")

    def test_context_in_structured_data(self):
        """The context should appear in the structured data element."""
        output = format_syslog(
            level=LogLevel.INFO,
            context=LogContext.SCAN,
            scope="test.scope",
            message="hello",
        )
        assert 'context="SCAN"' in output
        assert 'scope="test.scope"' in output

    def test_timestamp_format(self):
        """Timestamp should be ISO 8601 format ending with Z."""
        output = format_syslog(
            level=LogLevel.INFO,
            context=LogContext.SCAN,
            scope="test",
            message="test",
        )
        # Extract timestamp: <134>1 TIMESTAMP ...
        parts = output.split(" ", 3)
        timestamp = parts[1]
        assert timestamp.endswith("Z")
        assert "T" in timestamp

    def test_with_progress(self):
        """Progress info should be embedded in structured data."""
        progress = ProgressInfo(
            current=5,
            total=10,
            percentage=50.0,
            current_item="Python Cache",
            category="python",
            operation="scan",
        )
        output = format_syslog(
            level=LogLevel.INFO,
            context=LogContext.SCAN,
            scope="test",
            message="Scanning...",
            progress=progress,
        )
        assert 'progress="5/10"' in output
        assert 'percentage="50.0"' in output
        assert 'item="Python Cache"' in output
        assert 'category="python"' in output
        assert 'operation="scan"' in output

    def test_without_progress(self):
        """Without progress, structured data should not include progress fields."""
        output = format_syslog(
            level=LogLevel.INFO,
            context=LogContext.SCAN,
            scope="test",
            message="No progress",
        )
        assert "progress=" not in output
        assert "percentage=" not in output

    def test_progress_item_truncated_to_50_chars(self):
        """Long progress.current_item should be truncated to 50 characters."""
        long_name = "A" * 100
        progress = ProgressInfo(
            current=1,
            total=1,
            percentage=100.0,
            current_item=long_name,
        )
        output = format_syslog(
            level=LogLevel.INFO,
            context=LogContext.SCAN,
            scope="test",
            message="test",
            progress=progress,
        )
        # The item should be truncated to 50 chars
        assert f'item="{long_name[:50]}"' in output
        assert long_name not in output

    def test_all_log_contexts(self):
        """All LogContext values should produce valid syslog output."""
        for ctx in LogContext:
            output = format_syslog(
                level=LogLevel.INFO,
                context=ctx,
                scope="test",
                message=f"Testing {ctx.value}",
            )
            assert f'context="{ctx.value}"' in output

    def test_namespace_is_dtf(self):
        """The app-name / namespace should be 'DTF'."""
        output = format_syslog(
            level=LogLevel.INFO,
            context=LogContext.SCAN,
            scope="test",
            message="test",
        )
        # DTF appears as app-name and in structured data element
        assert "DTF@32473" in output

    def test_progress_with_empty_optional_fields(self):
        """Progress with empty optional fields should not include them."""
        progress = ProgressInfo(
            current=1,
            total=5,
            percentage=20.0,
            current_item="",
            category="",
            operation="",
        )
        output = format_syslog(
            level=LogLevel.INFO,
            context=LogContext.SCAN,
            scope="test",
            message="test",
            progress=progress,
        )
        assert 'progress="1/5"' in output
        assert 'percentage="20.0"' in output
        # Empty strings should NOT be included
        assert "item=" not in output
        assert "category=" not in output
        assert "operation=" not in output
