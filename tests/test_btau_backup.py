"""Tests for btau.core.backup -- backup pipeline with mocked operations.

All external operations (sparse, sync, safety disk checks) are mocked
so tests run without real volumes or disk images.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from btau.core.backup import (
    backup_project,
    backup_volume,
    list_backups,
    verify_backup,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_tree(root: Path, files: dict[str, str]) -> None:
    """Create a directory tree from a {relative_path: content} dict."""
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)


def _mock_rsync_success(**overrides) -> dict[str, Any]:
    """Return a successful rsync result dict."""
    result = {
        "success": True,
        "returncode": 0,
        "bytes_transferred": overrides.get("bytes_transferred", 1024),
        "files_transferred": overrides.get("files_transferred", 5),
        "speed_bytes_per_sec": 500_000,
        "raw_output": "",
        "file_list": [],
    }
    result.update(overrides)
    return result


def _mock_rsync_failure(**overrides) -> dict[str, Any]:
    result = {
        "success": False,
        "returncode": 1,
        "bytes_transferred": 0,
        "files_transferred": 0,
        "speed_bytes_per_sec": 0,
        "raw_output": "rsync: error",
        "file_list": [],
        "error": "rsync failed",
    }
    result.update(overrides)
    return result


# ---------------------------------------------------------------------------
# backup_volume
# ---------------------------------------------------------------------------

class TestBackupVolume:
    """Tests for the full volume backup pipeline."""

    @patch("btau.core.backup.save_manifest")
    @patch("btau.core.backup.load_manifest", return_value={"volumes": {}})
    @patch("btau.core.backup.remove_breadcrumb")
    @patch("btau.core.backup.verify_no_data_loss", return_value=(True, "Verified"))
    @patch("btau.core.backup.write_breadcrumb")
    @patch("btau.core.backup.log_rollback")
    @patch("btau.core.backup.preflight_check", return_value=(True, "OK"))
    @patch("btau.core.backup.rsync")
    @patch("btau.core.backup.detach", return_value=True)
    @patch("btau.core.backup.attach", return_value="/Volumes/BTAU-source")
    @patch("btau.core.backup.is_mounted", return_value=False)
    def test_successful_backup(
        self,
        mock_is_mounted,
        mock_attach,
        mock_detach,
        mock_rsync,
        mock_preflight,
        mock_log_rollback,
        mock_breadcrumb,
        mock_verify,
        mock_remove_bc,
        mock_load,
        mock_save,
        tmp_path: Path,
    ):
        source = tmp_path / "source"
        source.mkdir()
        (source / "file.txt").write_text("data")
        image = tmp_path / "backup.sparseimage"
        image.write_bytes(b"fake image")

        mock_rsync.return_value = _mock_rsync_success()

        result = backup_volume(source, image)

        assert result["success"] is True
        assert result["verified"] is True
        assert result["duration_seconds"] >= 0
        assert result["mount_point"] == "/Volumes/BTAU-source"
        mock_breadcrumb.assert_called_once()
        mock_remove_bc.assert_called_once()
        mock_detach.assert_called_once()

    @patch("btau.core.backup.save_manifest")
    @patch("btau.core.backup.load_manifest", return_value={"volumes": {}})
    @patch("btau.core.backup.remove_breadcrumb")
    @patch("btau.core.backup.write_breadcrumb")
    @patch("btau.core.backup.log_rollback")
    @patch("btau.core.backup.preflight_check", return_value=(True, "OK"))
    @patch("btau.core.backup.rsync")
    @patch("btau.core.backup.detach", return_value=True)
    @patch("btau.core.backup.attach", return_value="/Volumes/BTAU-dry")
    @patch("btau.core.backup.is_mounted", return_value=False)
    def test_dry_run_skips_verification(
        self,
        mock_is_mounted,
        mock_attach,
        mock_detach,
        mock_rsync,
        mock_preflight,
        mock_log_rollback,
        mock_breadcrumb,
        mock_remove_bc,
        mock_load,
        mock_save,
        tmp_path: Path,
    ):
        source = tmp_path / "source"
        source.mkdir()
        image = tmp_path / "backup.sparseimage"
        image.write_bytes(b"fake")

        mock_rsync.return_value = _mock_rsync_success()

        result = backup_volume(source, image, dry_run=True)

        assert result["dry_run"] is True
        assert result["verified"] is False
        # Breadcrumb should NOT be removed in dry run
        mock_remove_bc.assert_not_called()

    def test_missing_source_returns_error(self, tmp_path: Path):
        result = backup_volume(
            tmp_path / "nonexistent",
            tmp_path / "image.sparseimage",
        )
        assert result["success"] is False
        assert "does not exist" in result.get("error", "")

    @patch("btau.core.backup.preflight_check", return_value=(False, "FAIL: No space"))
    @patch("btau.core.backup.detach", return_value=True)
    @patch("btau.core.backup.attach", return_value="/Volumes/Full")
    @patch("btau.core.backup.is_mounted", return_value=False)
    def test_preflight_failure_aborts(
        self, mock_mounted, mock_attach, mock_detach, mock_preflight, tmp_path: Path
    ):
        source = tmp_path / "source"
        source.mkdir()
        image = tmp_path / "backup.sparseimage"
        image.write_bytes(b"fake")

        result = backup_volume(source, image)

        assert result["success"] is False
        assert "No space" in result.get("error", "")
        # Should detach since we attached
        mock_detach.assert_called_once()

    @patch("btau.core.backup.save_manifest")
    @patch("btau.core.backup.load_manifest", return_value={"volumes": {}})
    @patch("btau.core.backup.remove_breadcrumb")
    @patch("btau.core.backup.verify_no_data_loss", return_value=(True, "OK"))
    @patch("btau.core.backup.write_breadcrumb")
    @patch("btau.core.backup.log_rollback")
    @patch("btau.core.backup.preflight_check", return_value=(True, "OK"))
    @patch("btau.core.backup.rsync")
    @patch("btau.core.backup.create_sparse")
    @patch("btau.core.backup.detach", return_value=True)
    @patch("btau.core.backup.attach", return_value="/Volumes/New")
    @patch("btau.core.backup.is_mounted", return_value=False)
    def test_creates_sparseimage_if_missing(
        self,
        mock_mounted,
        mock_attach,
        mock_detach,
        mock_create,
        mock_rsync,
        mock_preflight,
        mock_log_rollback,
        mock_breadcrumb,
        mock_verify,
        mock_remove_bc,
        mock_load,
        mock_save,
        tmp_path: Path,
    ):
        source = tmp_path / "source"
        source.mkdir()
        (source / "data.txt").write_text("x" * 1000)

        image = tmp_path / "new.sparseimage"
        # The image does NOT exist yet
        mock_create.return_value = image
        mock_rsync.return_value = _mock_rsync_success()
        # Simulate create_sparse making the file
        def create_side_effect(*a, **kw):
            image.write_bytes(b"created")
            return image
        mock_create.side_effect = create_side_effect

        result = backup_volume(source, image)

        assert result["image_created"] is True
        mock_create.assert_called_once()

    @patch("btau.core.backup.write_breadcrumb")
    @patch("btau.core.backup.log_rollback")
    @patch("btau.core.backup.preflight_check", return_value=(True, "OK"))
    @patch("btau.core.backup.rsync")
    @patch("btau.core.backup.detach", return_value=True)
    @patch("btau.core.backup.attach", return_value="/Volumes/Test")
    @patch("btau.core.backup.is_mounted", return_value=True)
    def test_already_mounted_not_detached(
        self,
        mock_mounted,
        mock_attach,
        mock_detach,
        mock_rsync,
        mock_preflight,
        mock_log_rollback,
        mock_breadcrumb,
        tmp_path: Path,
    ):
        source = tmp_path / "source"
        source.mkdir()
        image = tmp_path / "backup.sparseimage"
        image.write_bytes(b"fake")

        mock_rsync.return_value = _mock_rsync_failure()

        result = backup_volume(source, image)

        # Since it was already mounted, detach should NOT be called
        # (The code detaches only if not was_mounted. But rsync failed,
        #  so breadcrumb isn't removed. was_mounted=True means no detach.)
        mock_detach.assert_not_called()


# ---------------------------------------------------------------------------
# backup_project
# ---------------------------------------------------------------------------

class TestBackupProject:
    """Tests for single-project backup."""

    @patch("btau.core.backup.remove_breadcrumb")
    @patch("btau.core.backup.verify_no_data_loss", return_value=(True, "OK"))
    @patch("btau.core.backup.write_breadcrumb")
    @patch("btau.core.backup.log_rollback")
    @patch("btau.core.backup.preflight_check", return_value=(True, "OK"))
    @patch("btau.core.backup.rsync")
    def test_successful_project_backup(
        self,
        mock_rsync,
        mock_preflight,
        mock_log_rollback,
        mock_breadcrumb,
        mock_verify,
        mock_remove_bc,
        tmp_path: Path,
    ):
        project = tmp_path / "my-project"
        project.mkdir()
        (project / "main.py").write_text("print(1)")
        target = tmp_path / "backups"

        mock_rsync.return_value = _mock_rsync_success()

        result = backup_project(project, target)

        assert result["success"] is True
        assert result["verified"] is True
        assert result["target"] == str(target / "my-project")

    def test_missing_project_returns_error(self, tmp_path: Path):
        result = backup_project(
            tmp_path / "nonexistent",
            tmp_path / "backups",
        )
        assert result["success"] is False
        assert "does not exist" in result.get("error", "")

    @patch("btau.core.backup.remove_breadcrumb")
    @patch("btau.core.backup.write_breadcrumb")
    @patch("btau.core.backup.log_rollback")
    @patch("btau.core.backup.preflight_check", return_value=(True, "OK"))
    @patch("btau.core.backup.rsync")
    def test_dry_run_skips_cleanup(
        self,
        mock_rsync,
        mock_preflight,
        mock_log_rollback,
        mock_breadcrumb,
        mock_remove_bc,
        tmp_path: Path,
    ):
        project = tmp_path / "proj"
        project.mkdir()
        target = tmp_path / "bak"

        mock_rsync.return_value = _mock_rsync_success()

        result = backup_project(project, target, dry_run=True)

        assert result["dry_run"] is True
        mock_remove_bc.assert_not_called()

    @patch("btau.core.backup.preflight_check", return_value=(False, "FAIL"))
    def test_preflight_failure_aborts(self, mock_preflight, tmp_path: Path):
        project = tmp_path / "proj"
        project.mkdir()

        result = backup_project(project, tmp_path / "bak")

        assert result["success"] is False


# ---------------------------------------------------------------------------
# verify_backup
# ---------------------------------------------------------------------------

class TestVerifyBackup:
    """Tests for backup verification."""

    def test_identical_directories_pass(self, tmp_path: Path):
        source = tmp_path / "src"
        backup = tmp_path / "bak"
        files = {"a.txt": "alpha", "b.txt": "beta"}
        _make_tree(source, files)
        _make_tree(backup, files)

        result = verify_backup(source, backup)

        assert result["passed"] is True
        assert result["source_files"] >= 2
        assert result["backup_files"] >= 2

    def test_backup_fewer_files_fails(self, tmp_path: Path):
        source = tmp_path / "src"
        backup = tmp_path / "bak"
        _make_tree(source, {"a.txt": "a", "b.txt": "b", "c.txt": "c"})
        _make_tree(backup, {"a.txt": "a"})

        result = verify_backup(source, backup)

        assert result["passed"] is False

    def test_size_ratio_check(self, tmp_path: Path):
        """Backup significantly smaller than source fails the size check."""
        source = tmp_path / "src"
        backup = tmp_path / "bak"
        _make_tree(source, {"big.txt": "x" * 10000})
        _make_tree(backup, {"big.txt": "x"})  # much smaller

        result = verify_backup(source, backup)

        assert result["passed"] is False
        assert "Size ratio" in result["message"] or "Checksum" in result["message"]

    def test_result_contains_byte_counts(self, tmp_path: Path):
        source = tmp_path / "src"
        backup = tmp_path / "bak"
        _make_tree(source, {"f.txt": "hello"})
        _make_tree(backup, {"f.txt": "hello"})

        result = verify_backup(source, backup)

        assert "source_bytes" in result
        assert "backup_bytes" in result
        assert result["source_bytes"] > 0

    def test_empty_directories(self, tmp_path: Path):
        source = tmp_path / "src"
        backup = tmp_path / "bak"
        source.mkdir()
        backup.mkdir()

        result = verify_backup(source, backup)

        assert result["passed"] is True
        assert result["source_files"] == 0
        assert result["backup_files"] == 0


# ---------------------------------------------------------------------------
# list_backups
# ---------------------------------------------------------------------------

class TestListBackups:
    """Tests for backup enumeration."""

    def test_lists_directories(self, tmp_path: Path):
        (tmp_path / "project-a").mkdir()
        (tmp_path / "project-b").mkdir()

        backups = list_backups(tmp_path)

        names = {b["name"] for b in backups}
        assert "project-a" in names
        assert "project-b" in names
        for b in backups:
            assert b["type"] == "directory"

    def test_lists_sparseimages(self, tmp_path: Path):
        img = tmp_path / "backup.sparseimage"
        img.write_bytes(b"fake image data")

        backups = list_backups(tmp_path)

        assert len(backups) == 1
        assert backups[0]["type"] == "sparseimage"
        assert backups[0]["name"] == "backup.sparseimage"
        assert backups[0]["size_bytes"] > 0

    def test_ignores_hidden_entries(self, tmp_path: Path):
        (tmp_path / ".hidden").mkdir()
        (tmp_path / ".DS_Store").write_text("")
        (tmp_path / "visible").mkdir()

        backups = list_backups(tmp_path)

        names = [b["name"] for b in backups]
        assert ".hidden" not in names
        assert ".DS_Store" not in names
        assert "visible" in names

    def test_ignores_regular_files(self, tmp_path: Path):
        """Only directories and .sparseimage files are listed."""
        (tmp_path / "notes.txt").write_text("not a backup")
        (tmp_path / "actual-backup").mkdir()

        backups = list_backups(tmp_path)

        assert len(backups) == 1
        assert backups[0]["name"] == "actual-backup"

    def test_includes_age_hours(self, tmp_path: Path):
        (tmp_path / "recent-backup").mkdir()

        backups = list_backups(tmp_path)

        assert len(backups) == 1
        assert "age_hours" in backups[0]
        assert backups[0]["age_hours"] >= 0

    def test_includes_modified_timestamp(self, tmp_path: Path):
        (tmp_path / "timestamped").mkdir()

        backups = list_backups(tmp_path)

        assert "modified" in backups[0]
        # Should be a parseable ISO timestamp
        datetime.fromisoformat(backups[0]["modified"])

    def test_nonexistent_dir_returns_empty(self, tmp_path: Path):
        backups = list_backups(tmp_path / "nonexistent")
        assert backups == []

    def test_empty_dir_returns_empty(self, tmp_path: Path):
        empty = tmp_path / "empty"
        empty.mkdir()

        backups = list_backups(empty)
        assert backups == []

    def test_mixed_content(self, tmp_path: Path):
        (tmp_path / "dir-backup").mkdir()
        (tmp_path / "img.sparseimage").write_bytes(b"image")
        (tmp_path / "readme.txt").write_text("ignore me")
        (tmp_path / ".hidden").mkdir()

        backups = list_backups(tmp_path)

        assert len(backups) == 2
        types = {b["type"] for b in backups}
        assert types == {"directory", "sparseimage"}

    def test_sorted_by_name(self, tmp_path: Path):
        for name in ["zebra-backup", "alpha-backup", "mid-backup"]:
            (tmp_path / name).mkdir()

        backups = list_backups(tmp_path)
        names = [b["name"] for b in backups]
        assert names == sorted(names)


# ---------------------------------------------------------------------------
# _error_result helper (indirectly tested)
# ---------------------------------------------------------------------------

class TestErrorResult:
    """Verify the error result dict structure via backup functions."""

    def test_error_result_has_required_keys(self, tmp_path: Path):
        result = backup_volume(
            tmp_path / "nope",
            tmp_path / "img.sparseimage",
        )
        assert "success" in result
        assert "error" in result
        assert "bytes_transferred" in result
        assert "files_transferred" in result
        assert "duration_seconds" in result
        assert "verified" in result
        assert result["success"] is False
        assert result["bytes_transferred"] == 0
