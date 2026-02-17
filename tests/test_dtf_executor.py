"""Tests for dtf.executor: delete_path(), run_command(), execute_plan()."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from dtf.executor import _execute_item, _get_disk_free, delete_path, execute_plan, run_command
from dtf.types import (
    CleanCommand,
    CleanPlan,
    CleanPlanItem,
    CleanReport,
    CleanResult,
    MeasuredPath,
    Severity,
)


# ---------------------------------------------------------------------------
# delete_path() tests
# ---------------------------------------------------------------------------


class TestDeletePath:
    """Tests for delete_path()."""

    def test_dry_run_file(self, tmp_path: Path):
        """Dry run on a file should report bytes without deleting."""
        f = tmp_path / "test.txt"
        f.write_bytes(b"\x00" * 256)

        success, freed, err = delete_path(f, dry_run=True)
        assert success is True
        assert freed == 256
        assert err == ""
        # File should still exist
        assert f.exists()

    def test_dry_run_directory(self, mock_cache_tree: Path):
        """Dry run on a directory should measure without deleting."""
        target = mock_cache_tree / "pip_cache"
        success, freed, err = delete_path(target, dry_run=True)
        assert success is True
        assert freed == 1024 + 512 + 256  # all files in pip_cache
        assert err == ""
        assert target.exists()

    def test_live_delete_file(self, tmp_path: Path):
        """Live run should actually delete the file."""
        f = tmp_path / "deleteme.txt"
        f.write_bytes(b"\x00" * 100)

        success, freed, err = delete_path(f, dry_run=False)
        assert success is True
        assert freed == 100
        assert err == ""
        assert not f.exists()

    def test_live_delete_directory(self, tmp_path: Path):
        """Live run should recursively delete the directory."""
        d = tmp_path / "deleteme"
        d.mkdir()
        (d / "a.txt").write_bytes(b"\x00" * 50)
        (d / "b.txt").write_bytes(b"\x00" * 30)

        success, freed, err = delete_path(d, dry_run=False)
        assert success is True
        assert freed == 80
        assert err == ""
        assert not d.exists()

    def test_nonexistent_path(self, tmp_path: Path):
        """Deleting a nonexistent path should succeed with 0 bytes freed."""
        target = tmp_path / "ghost"
        success, freed, err = delete_path(target, dry_run=False)
        assert success is True
        assert freed == 0
        assert err == ""

    def test_permission_error(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """A PermissionError should return success=False with error message."""
        f = tmp_path / "locked.txt"
        f.write_bytes(b"\x00" * 10)

        def _raise_perm(*args, **kwargs):
            raise PermissionError("Access denied")

        monkeypatch.setattr(Path, "unlink", _raise_perm)

        success, freed, err = delete_path(f, dry_run=False)
        assert success is False
        assert "Permission denied" in err

    def test_live_delete_symlink(self, tmp_path: Path):
        """Symlinks should be deleted (unlinked), not followed."""
        target = tmp_path / "real.txt"
        target.write_bytes(b"\x00" * 50)
        link = tmp_path / "link.txt"
        link.symlink_to(target)

        success, freed, err = delete_path(link, dry_run=False)
        assert success is True
        assert not link.exists()
        # The real file should still exist
        assert target.exists()

    def test_empty_directory(self, tmp_path: Path):
        """Deleting an empty directory should succeed with 0 bytes freed."""
        d = tmp_path / "empty"
        d.mkdir()
        success, freed, err = delete_path(d, dry_run=False)
        assert success is True
        assert freed == 0
        assert not d.exists()


# ---------------------------------------------------------------------------
# run_command() tests
# ---------------------------------------------------------------------------


class TestRunCommand:
    """Tests for run_command()."""

    def test_dry_run(self):
        """Dry run should NOT execute the command, just report."""
        cmd = CleanCommand(command="rm -rf /", description="Dangerous")
        success, msg = run_command(cmd, dry_run=True)
        assert success is True
        assert "[DRY RUN]" in msg
        assert "rm -rf /" in msg

    def test_dry_run_with_failing_check_command(self):
        """Dry run should still check the prerequisite command."""
        cmd = CleanCommand(
            command="nonexistent_tool clean",
            check_command="command -v nonexistent_tool_xyz",
        )
        success, msg = run_command(cmd, dry_run=True)
        # The check command should fail, so the whole thing fails
        assert success is False
        assert "Check command" in msg

    @patch("dtf.executor.subprocess.run")
    def test_live_success(self, mock_run: MagicMock):
        """Live run with successful command should return success."""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="Cleaned 100MB",
            stderr="",
        )
        cmd = CleanCommand(command="pip cache purge")
        success, msg = run_command(cmd, dry_run=False)
        assert success is True
        assert msg == "Cleaned 100MB"

    @patch("dtf.executor.subprocess.run")
    def test_live_failure(self, mock_run: MagicMock):
        """Live run with failing command should return failure."""
        mock_run.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="Permission denied",
        )
        cmd = CleanCommand(command="pip cache purge")
        success, msg = run_command(cmd, dry_run=False)
        assert success is False
        assert "Command failed" in msg

    @patch("dtf.executor.subprocess.run")
    def test_live_timeout(self, mock_run: MagicMock):
        """A timed-out command should return failure with timeout message."""
        mock_run.side_effect = subprocess.TimeoutExpired(cmd="test", timeout=300)
        cmd = CleanCommand(command="long-running-command")
        success, msg = run_command(cmd, dry_run=False)
        assert success is False
        assert "timed out" in msg

    @patch("dtf.executor.subprocess.run")
    def test_live_os_error(self, mock_run: MagicMock):
        """An OSError should return failure."""
        mock_run.side_effect = OSError("No such file or directory")
        cmd = CleanCommand(command="broken-command")
        success, msg = run_command(cmd, dry_run=False)
        assert success is False
        assert "Command error" in msg

    @patch("dtf.executor.subprocess.run")
    def test_check_command_success(self, mock_run: MagicMock):
        """When check_command succeeds, the main command should be executed."""
        # First call: check_command (returns 0)
        # Second call: actual command (returns 0)
        mock_run.side_effect = [
            MagicMock(returncode=0),
            MagicMock(returncode=0, stdout="Done", stderr=""),
        ]
        cmd = CleanCommand(
            command="pip cache purge",
            check_command="command -v pip",
        )
        success, msg = run_command(cmd, dry_run=False)
        assert success is True
        assert mock_run.call_count == 2

    @patch("dtf.executor.subprocess.run")
    def test_check_command_failure_blocks_execution(self, mock_run: MagicMock):
        """When check_command fails, the main command should NOT be executed."""
        mock_run.return_value = MagicMock(returncode=127)  # command not found
        cmd = CleanCommand(
            command="pip cache purge",
            check_command="command -v nonexistent",
        )
        success, msg = run_command(cmd, dry_run=False)
        assert success is False
        assert "Check command failed" in msg
        # Only the check command should have been called
        assert mock_run.call_count == 1

    @patch("dtf.executor.subprocess.run")
    def test_live_empty_stdout(self, mock_run: MagicMock):
        """Successful command with empty stdout should return empty string."""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="",
            stderr="",
        )
        cmd = CleanCommand(command="silent-command")
        success, msg = run_command(cmd, dry_run=False)
        assert success is True
        assert msg == ""


# ---------------------------------------------------------------------------
# _execute_item() tests
# ---------------------------------------------------------------------------


class TestExecuteItem:
    """Tests for the internal _execute_item() function."""

    def test_execute_item_dry_run(self, tmp_path: Path):
        """_execute_item in dry_run should not delete anything."""
        f = tmp_path / "test.txt"
        f.write_bytes(b"\x00" * 100)

        item = CleanPlanItem(
            category_name="Test",
            severity=Severity.safe,
            paths_to_delete=(
                MeasuredPath(path=f, size_bytes=100, file_count=1),
            ),
        )
        result = _execute_item(item, dry_run=True)
        assert isinstance(result, CleanResult)
        assert result.category_name == "Test"
        assert f in result.paths_deleted  # path is "deleted" (measured) even in dry run
        assert result.bytes_freed == 100
        assert f.exists()  # still exists

    def test_execute_item_live(self, tmp_path: Path):
        """_execute_item live should actually delete paths."""
        f = tmp_path / "gone.txt"
        f.write_bytes(b"\x00" * 50)

        item = CleanPlanItem(
            category_name="Test",
            severity=Severity.safe,
            paths_to_delete=(
                MeasuredPath(path=f, size_bytes=50, file_count=1),
            ),
        )
        result = _execute_item(item, dry_run=False)
        assert result.bytes_freed == 50
        assert not f.exists()

    def test_execute_item_records_duration(self, tmp_path: Path):
        """Result should have a non-negative duration."""
        item = CleanPlanItem(
            category_name="Test",
            severity=Severity.safe,
        )
        result = _execute_item(item, dry_run=True)
        assert result.duration_seconds >= 0.0

    @patch("dtf.executor.run_command")
    def test_execute_item_with_commands(self, mock_run_cmd: MagicMock, tmp_path: Path):
        """_execute_item should also run commands."""
        mock_run_cmd.return_value = (True, "Done")

        cmd = CleanCommand(command="pip cache purge")
        item = CleanPlanItem(
            category_name="Test",
            severity=Severity.safe,
            commands_to_run=(cmd,),
        )
        result = _execute_item(item, dry_run=False)
        assert "pip cache purge" in result.commands_executed
        mock_run_cmd.assert_called_once_with(cmd, dry_run=False)

    @patch("dtf.executor.run_command")
    def test_execute_item_command_error(self, mock_run_cmd: MagicMock):
        """Command failures should be recorded in errors."""
        mock_run_cmd.return_value = (False, "Command failed: permission denied")

        cmd = CleanCommand(command="broken")
        item = CleanPlanItem(
            category_name="Test",
            severity=Severity.safe,
            commands_to_run=(cmd,),
        )
        result = _execute_item(item, dry_run=False)
        assert len(result.errors) == 1
        assert "permission denied" in result.errors[0]


# ---------------------------------------------------------------------------
# execute_plan() tests
# ---------------------------------------------------------------------------


class TestExecutePlan:
    """Tests for execute_plan()."""

    def test_empty_plan(self):
        """An empty plan should produce an empty report."""
        plan = CleanPlan()
        report = execute_plan(plan)
        assert isinstance(report, CleanReport)
        assert len(report.results) == 0
        assert report.total_bytes_freed == 0
        assert report.total_errors == 0
        assert report.dry_run is True

    def test_dry_run_plan(self, tmp_path: Path):
        """Executing a dry-run plan should not delete files."""
        f = tmp_path / "survive.txt"
        f.write_bytes(b"\x00" * 200)

        item = CleanPlanItem(
            category_name="Test",
            severity=Severity.safe,
            paths_to_delete=(
                MeasuredPath(path=f, size_bytes=200, file_count=1),
            ),
            estimated_freed_bytes=200,
        )
        plan = CleanPlan(items=(item,), total_estimated_freed_bytes=200, dry_run=True)
        report = execute_plan(plan)

        assert report.dry_run is True
        assert report.total_bytes_freed == 200
        assert f.exists()

    def test_live_plan(self, tmp_path: Path):
        """Executing a live plan should delete files."""
        f = tmp_path / "doomed.txt"
        f.write_bytes(b"\x00" * 150)

        item = CleanPlanItem(
            category_name="Test",
            severity=Severity.safe,
            paths_to_delete=(
                MeasuredPath(path=f, size_bytes=150, file_count=1),
            ),
            estimated_freed_bytes=150,
        )
        plan = CleanPlan(
            items=(item,),
            total_estimated_freed_bytes=150,
            dry_run=False,
        )
        report = execute_plan(plan)

        assert report.dry_run is False
        assert report.total_bytes_freed == 150
        assert not f.exists()

    def test_multiple_items(self, tmp_path: Path):
        """Plan with multiple items should process all of them."""
        f1 = tmp_path / "a.txt"
        f2 = tmp_path / "b.txt"
        f1.write_bytes(b"\x00" * 100)
        f2.write_bytes(b"\x00" * 200)

        items = (
            CleanPlanItem(
                category_name="Cat A",
                severity=Severity.safe,
                paths_to_delete=(MeasuredPath(path=f1, size_bytes=100, file_count=1),),
                estimated_freed_bytes=100,
            ),
            CleanPlanItem(
                category_name="Cat B",
                severity=Severity.safe,
                paths_to_delete=(MeasuredPath(path=f2, size_bytes=200, file_count=1),),
                estimated_freed_bytes=200,
            ),
        )
        plan = CleanPlan(
            items=items,
            total_estimated_freed_bytes=300,
            dry_run=False,
        )
        report = execute_plan(plan, max_workers=2)

        assert report.total_bytes_freed == 300
        assert len(report.results) == 2
        assert not f1.exists()
        assert not f2.exists()

    def test_report_records_duration(self, tmp_path: Path):
        """Report should have a non-negative duration."""
        plan = CleanPlan(items=(), dry_run=True)
        report = execute_plan(plan)
        assert report.duration_seconds >= 0.0

    @patch("dtf.executor._get_disk_free")
    def test_disk_free_recorded(self, mock_disk: MagicMock, tmp_path: Path):
        """Report should record disk free before and after."""
        mock_disk.side_effect = [100_000_000, 100_001_000]
        # Need a non-empty plan so execute_plan doesn't short-circuit
        item = CleanPlanItem(
            category_name="Test",
            severity=Severity.safe,
            paths_to_delete=(
                MeasuredPath(path=tmp_path / "nope", size_bytes=0, file_count=0),
            ),
        )
        plan = CleanPlan(items=(item,), dry_run=True)
        report = execute_plan(plan)
        assert report.disk_free_before == 100_000_000
        assert report.disk_free_after == 100_001_000

    def test_exception_in_item_handled(self, tmp_path: Path):
        """An unhandled exception in a plan item should be caught and recorded."""
        # Create a plan item pointing to a path that will cause issues
        item = CleanPlanItem(
            category_name="Broken",
            severity=Severity.safe,
            paths_to_delete=(
                MeasuredPath(path=tmp_path / "test.txt", size_bytes=0, file_count=0),
            ),
        )
        plan = CleanPlan(items=(item,), dry_run=True)

        # Patch _execute_item to raise
        with patch("dtf.executor._execute_item", side_effect=RuntimeError("boom")):
            report = execute_plan(plan)

        assert report.total_errors == 1
        assert any("boom" in e for r in report.results for e in r.errors)

    def test_max_workers_parameter(self, tmp_path: Path):
        """max_workers should be passed to the thread pool without error."""
        f = tmp_path / "test.txt"
        f.write_bytes(b"\x00" * 10)

        item = CleanPlanItem(
            category_name="Test",
            severity=Severity.safe,
            paths_to_delete=(MeasuredPath(path=f, size_bytes=10, file_count=1),),
        )
        plan = CleanPlan(items=(item,), dry_run=True)

        # Should not raise with max_workers=1
        report = execute_plan(plan, max_workers=1)
        assert len(report.results) == 1


# ---------------------------------------------------------------------------
# _get_disk_free() tests
# ---------------------------------------------------------------------------


class TestGetDiskFree:
    """Tests for the internal _get_disk_free() helper."""

    @patch("dtf.executor.subprocess.run")
    def test_successful_parse(self, mock_run: MagicMock):
        """Should parse df output and return free bytes."""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="Filesystem  1K-blocks     Used Available Use% Mounted on\n"
                   "/dev/sda1   500000000 250000000 250000000  50% /\n",
        )
        result = _get_disk_free()
        assert result == 250000000 * 1024

    @patch("dtf.executor.subprocess.run")
    def test_df_failure(self, mock_run: MagicMock):
        """If df fails, should return 0."""
        mock_run.return_value = MagicMock(returncode=1, stdout="")
        result = _get_disk_free()
        assert result == 0

    @patch("dtf.executor.subprocess.run")
    def test_df_exception(self, mock_run: MagicMock):
        """If df raises, should return 0."""
        mock_run.side_effect = subprocess.SubprocessError("df failed")
        result = _get_disk_free()
        assert result == 0
