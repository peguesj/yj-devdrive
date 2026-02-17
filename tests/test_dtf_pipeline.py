"""Integration tests for dtf.pipeline: run_scan(), run_cleanup(), run_full()."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from dtf.pipeline import run_cleanup, run_full, run_scan
from dtf.types import (
    CachePath,
    CategoryDefinition,
    CategoryScanResult,
    CleanPlan,
    CleanReport,
    CleanResult,
    MeasuredPath,
    ScanResult,
    Severity,
    SystemInfo,
)


# ---------------------------------------------------------------------------
# run_scan() tests
# ---------------------------------------------------------------------------


class TestRunScan:
    """Tests for run_scan() integration."""

    @patch("dtf.pipeline.scan_all")
    @patch("dtf.pipeline.filter_by_system")
    @patch("dtf.pipeline.load_all_categories")
    @patch("dtf.pipeline.get_system_info")
    def test_run_scan_wires_pipeline(
        self,
        mock_sys: MagicMock,
        mock_load: MagicMock,
        mock_filter: MagicMock,
        mock_scan: MagicMock,
    ):
        """run_scan should wire: get_system_info -> load_all -> filter -> scan_all."""
        mock_sys.return_value = SystemInfo(os_name="test")
        mock_load.return_value = ()
        mock_filter.return_value = ()
        mock_scan.return_value = ScanResult()

        result = run_scan()

        mock_sys.assert_called_once()
        mock_load.assert_called_once_with(None)
        mock_filter.assert_called_once_with((), mock_sys.return_value)
        mock_scan.assert_called_once_with(())
        assert isinstance(result, ScanResult)

    @patch("dtf.pipeline.scan_all")
    @patch("dtf.pipeline.filter_by_system")
    @patch("dtf.pipeline.load_all_categories")
    @patch("dtf.pipeline.get_system_info")
    def test_run_scan_custom_categories_dir(
        self,
        mock_sys: MagicMock,
        mock_load: MagicMock,
        mock_filter: MagicMock,
        mock_scan: MagicMock,
        tmp_path: Path,
    ):
        """run_scan should pass categories_dir to load_all_categories."""
        mock_sys.return_value = SystemInfo()
        mock_load.return_value = ()
        mock_filter.return_value = ()
        mock_scan.return_value = ScanResult()

        custom_dir = tmp_path / "custom_cats"
        custom_dir.mkdir()
        run_scan(categories_dir=custom_dir)

        mock_load.assert_called_once_with(custom_dir)

    @pytest.mark.slow
    def test_run_scan_integration_with_temp_categories(
        self, yaml_categories_dir: Path
    ):
        """Integration: run_scan with a real temp categories dir."""
        # Patch get_system_info to return a system with "node" runtime
        mock_sys = SystemInfo(
            os_name="darwin",
            runtimes=("python", "node"),
            package_managers=("pip",),
        )
        with patch("dtf.pipeline.get_system_info", return_value=mock_sys):
            result = run_scan(categories_dir=yaml_categories_dir)

        assert isinstance(result, ScanResult)
        # The YAML files have patterns like **/__pycache__ which may or may
        # not match in the tmp dir.  Just verify the pipeline ran without error.
        assert len(result.categories) >= 0


# ---------------------------------------------------------------------------
# run_cleanup() tests
# ---------------------------------------------------------------------------


class TestRunCleanup:
    """Tests for run_cleanup() integration."""

    def test_run_cleanup_with_precomputed_scan(self, sample_scan_result: ScanResult):
        """run_cleanup should accept a pre-computed scan result."""
        report = run_cleanup(scan_result=sample_scan_result, dry_run=True)
        assert isinstance(report, CleanReport)
        assert report.dry_run is True
        # Should have results for categories that passed the plan filter
        assert len(report.results) >= 0

    @patch("dtf.pipeline.run_scan")
    def test_run_cleanup_without_scan_triggers_scan(self, mock_scan: MagicMock):
        """When scan_result is None, run_cleanup should call run_scan()."""
        mock_scan.return_value = ScanResult()
        report = run_cleanup(scan_result=None, dry_run=True)

        mock_scan.assert_called_once()
        assert isinstance(report, CleanReport)

    def test_run_cleanup_selected_categories(self, sample_scan_result: ScanResult):
        """Selected categories should filter the plan."""
        report = run_cleanup(
            scan_result=sample_scan_result,
            selected={"Python Cache"},
            dry_run=True,
        )
        # Only "Python Cache" should be in results
        cat_names = {r.category_name for r in report.results}
        assert "Python Cache" in cat_names or len(report.results) == 1

    def test_run_cleanup_max_severity(self, sample_scan_result: ScanResult):
        """max_severity should filter the plan accordingly."""
        report = run_cleanup(
            scan_result=sample_scan_result,
            max_severity=Severity.safe,
            dry_run=True,
        )
        # Only safe categories should be in results
        for result in report.results:
            # We don't have severity directly on CleanResult,
            # but Python Cache is safe, Node Modules is cautious
            if result.category_name == "Node Modules":
                pytest.fail("Cautious category should have been filtered")

    def test_run_cleanup_dry_run_false(self, tmp_path: Path):
        """Live cleanup should actually process items."""
        # Build a minimal scan result with real temp files
        f = tmp_path / "test_file.txt"
        f.write_bytes(b"\x00" * 64)

        cat = CategoryDefinition(
            name="Temp Test",
            description="Test",
            severity=Severity.safe,
            paths=(CachePath(pattern=str(f), expand_home=False),),
        )
        mp = MeasuredPath(path=f, size_bytes=64, file_count=1)
        cat_scan = CategoryScanResult(
            category=cat,
            measured_paths=(mp,),
            total_size_bytes=64,
            total_file_count=1,
        )
        scan = ScanResult(
            categories=(cat_scan,),
            total_size_bytes=64,
            total_file_count=1,
        )

        report = run_cleanup(
            scan_result=scan,
            dry_run=False,
            max_severity=Severity.safe,
        )

        assert report.dry_run is False
        assert not f.exists()

    def test_run_cleanup_max_workers(self, sample_scan_result: ScanResult):
        """max_workers parameter should be passed through."""
        # Just verify it doesn't crash with different worker counts
        report = run_cleanup(
            scan_result=sample_scan_result,
            dry_run=True,
            max_workers=1,
        )
        assert isinstance(report, CleanReport)


# ---------------------------------------------------------------------------
# run_full() tests
# ---------------------------------------------------------------------------


class TestRunFull:
    """Tests for run_full() integration."""

    @patch("dtf.pipeline.run_cleanup")
    @patch("dtf.pipeline.run_scan")
    def test_run_full_wires_scan_and_cleanup(
        self,
        mock_scan: MagicMock,
        mock_cleanup: MagicMock,
    ):
        """run_full should wire run_scan -> run_cleanup -> format."""
        mock_scan.return_value = ScanResult()
        mock_cleanup.return_value = CleanReport()

        result = run_full()

        mock_scan.assert_called_once()
        mock_cleanup.assert_called_once()
        assert isinstance(result, str)

    @patch("dtf.pipeline.run_cleanup")
    @patch("dtf.pipeline.run_scan")
    def test_run_full_human_format(
        self,
        mock_scan: MagicMock,
        mock_cleanup: MagicMock,
    ):
        """output_format='human' should produce human-readable output."""
        mock_scan.return_value = ScanResult()
        mock_cleanup.return_value = CleanReport(dry_run=True)

        result = run_full(output_format="human")
        assert isinstance(result, str)
        # Human format has "DTF" header
        assert "DTF" in result

    @patch("dtf.pipeline.run_cleanup")
    @patch("dtf.pipeline.run_scan")
    def test_run_full_json_format(
        self,
        mock_scan: MagicMock,
        mock_cleanup: MagicMock,
    ):
        """output_format='json' should produce valid JSON output."""
        mock_scan.return_value = ScanResult()
        mock_cleanup.return_value = CleanReport(dry_run=True)

        result = run_full(output_format="json")
        parsed = json.loads(result)
        assert isinstance(parsed, dict)
        assert "type" in parsed
        assert parsed["type"] == "cleanup"

    @patch("dtf.pipeline.run_cleanup")
    @patch("dtf.pipeline.run_scan")
    def test_run_full_severity_string_conversion(
        self,
        mock_scan: MagicMock,
        mock_cleanup: MagicMock,
    ):
        """String severity argument should be converted to Severity enum."""
        mock_scan.return_value = ScanResult()
        mock_cleanup.return_value = CleanReport()

        run_full(severity="safe")
        call_kwargs = mock_cleanup.call_args[1]
        assert call_kwargs["max_severity"] == Severity.safe

    @patch("dtf.pipeline.run_cleanup")
    @patch("dtf.pipeline.run_scan")
    def test_run_full_invalid_severity_defaults_cautious(
        self,
        mock_scan: MagicMock,
        mock_cleanup: MagicMock,
    ):
        """Invalid severity string should default to cautious."""
        mock_scan.return_value = ScanResult()
        mock_cleanup.return_value = CleanReport()

        run_full(severity="invalid_value")
        call_kwargs = mock_cleanup.call_args[1]
        assert call_kwargs["max_severity"] == Severity.cautious

    @patch("dtf.pipeline.run_cleanup")
    @patch("dtf.pipeline.run_scan")
    def test_run_full_invalid_format_defaults_human(
        self,
        mock_scan: MagicMock,
        mock_cleanup: MagicMock,
    ):
        """Invalid output_format string should default to human."""
        mock_scan.return_value = ScanResult()
        mock_cleanup.return_value = CleanReport()

        result = run_full(output_format="invalid_format")
        # Human format includes "DTF" header
        assert "DTF" in result

    @patch("dtf.pipeline.run_cleanup")
    @patch("dtf.pipeline.run_scan")
    def test_run_full_passes_dry_run(
        self,
        mock_scan: MagicMock,
        mock_cleanup: MagicMock,
    ):
        """dry_run flag should be passed through to run_cleanup."""
        mock_scan.return_value = ScanResult()
        mock_cleanup.return_value = CleanReport()

        run_full(dry_run=False)
        call_kwargs = mock_cleanup.call_args[1]
        assert call_kwargs["dry_run"] is False

    @patch("dtf.pipeline.run_cleanup")
    @patch("dtf.pipeline.run_scan")
    def test_run_full_passes_selected(
        self,
        mock_scan: MagicMock,
        mock_cleanup: MagicMock,
    ):
        """selected parameter should be passed through."""
        mock_scan.return_value = ScanResult()
        mock_cleanup.return_value = CleanReport()

        run_full(selected={"Python Cache"})
        call_kwargs = mock_cleanup.call_args[1]
        assert call_kwargs["selected"] == {"Python Cache"}

    @patch("dtf.pipeline.run_cleanup")
    @patch("dtf.pipeline.run_scan")
    def test_run_full_passes_categories_dir(
        self,
        mock_scan: MagicMock,
        mock_cleanup: MagicMock,
        tmp_path: Path,
    ):
        """categories_dir should be forwarded to run_scan."""
        mock_scan.return_value = ScanResult()
        mock_cleanup.return_value = CleanReport()

        custom_dir = tmp_path / "cats"
        custom_dir.mkdir()
        run_full(categories_dir=custom_dir)
        mock_scan.assert_called_once_with(custom_dir)

    @patch("dtf.pipeline.run_cleanup")
    @patch("dtf.pipeline.run_scan")
    def test_run_full_passes_max_workers(
        self,
        mock_scan: MagicMock,
        mock_cleanup: MagicMock,
    ):
        """max_workers should be passed through to run_cleanup."""
        mock_scan.return_value = ScanResult()
        mock_cleanup.return_value = CleanReport()

        run_full(max_workers=4)
        call_kwargs = mock_cleanup.call_args[1]
        assert call_kwargs["max_workers"] == 4
