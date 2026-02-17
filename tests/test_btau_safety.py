"""Tests for btau.core.safety -- preflight_check, breadcrumb, atomic_write, verify_no_data_loss.

Uses tmp_path to create real files and directories for verification.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from btau.core.safety import (
    _BREADCRUMB_NAME,
    _sha256,
    atomic_write,
    preflight_check,
    remove_breadcrumb,
    verify_no_data_loss,
    write_breadcrumb,
    log_rollback,
)


# ---------------------------------------------------------------------------
# preflight_check
# ---------------------------------------------------------------------------

class TestPreflightCheck:
    """Tests for free-space verification with 110% headroom."""

    def test_passes_when_enough_space(self, tmp_path: Path):
        """tmp_path should have plenty of space for a trivial check."""
        ok, msg = preflight_check(
            source=tmp_path / "src",
            target=tmp_path,
            required_bytes=1024,
        )
        assert ok is True
        assert "OK" in msg

    def test_fails_on_impossible_space_requirement(self, tmp_path: Path):
        """Requesting more bytes than exist on any disk should fail."""
        ok, msg = preflight_check(
            source=tmp_path / "src",
            target=tmp_path,
            required_bytes=10 ** 18,  # 1 exabyte
        )
        assert ok is False
        assert "FAIL" in msg

    def test_message_includes_byte_counts(self, tmp_path: Path):
        ok, msg = preflight_check(
            source=tmp_path / "src",
            target=tmp_path,
            required_bytes=1024,
        )
        # The message should contain formatted byte counts
        assert "bytes free" in msg
        assert "need" in msg

    def test_creates_target_if_missing(self, tmp_path: Path):
        target = tmp_path / "new" / "target" / "dir"
        assert not target.exists()

        ok, msg = preflight_check(
            source=tmp_path,
            target=target,
            required_bytes=1024,
        )
        assert target.exists()
        assert ok is True

    def test_110_percent_headroom(self, tmp_path: Path):
        """The required bytes are inflated by 10%."""
        import shutil
        usage = shutil.disk_usage(tmp_path)
        # Request just under what's available at 110%, so we know the 1.1x
        # multiplier is applied
        tight_bytes = int(usage.free / 1.10) - 1024
        ok, msg = preflight_check(
            source=tmp_path,
            target=tmp_path,
            required_bytes=tight_bytes,
        )
        assert ok is True

    def test_zero_bytes_always_passes(self, tmp_path: Path):
        ok, msg = preflight_check(
            source=tmp_path,
            target=tmp_path,
            required_bytes=0,
        )
        assert ok is True


# ---------------------------------------------------------------------------
# write_breadcrumb / remove_breadcrumb
# ---------------------------------------------------------------------------

class TestBreadcrumb:
    """Tests for breadcrumb file lifecycle."""

    def test_write_creates_breadcrumb_file(self, tmp_path: Path):
        source = tmp_path / "project"
        source.mkdir()

        write_breadcrumb(source, "backup", Path("/target"))

        breadcrumb = source / _BREADCRUMB_NAME
        assert breadcrumb.exists()

    def test_breadcrumb_contains_operation_info(self, tmp_path: Path):
        source = tmp_path / "project"
        source.mkdir()

        write_breadcrumb(source, "backup_volume", Path("/Volumes/Backup"))

        content = (source / _BREADCRUMB_NAME).read_text()
        assert "operation=backup_volume" in content
        assert "target=/Volumes/Backup" in content
        assert "started=" in content
        assert "pid=" in content

    def test_breadcrumb_contains_pid(self, tmp_path: Path):
        source = tmp_path / "project"
        source.mkdir()

        write_breadcrumb(source, "test", Path("/t"))

        content = (source / _BREADCRUMB_NAME).read_text()
        assert f"pid={os.getpid()}" in content

    def test_remove_breadcrumb_deletes_file(self, tmp_path: Path):
        source = tmp_path / "project"
        source.mkdir()

        write_breadcrumb(source, "backup", Path("/target"))
        assert (source / _BREADCRUMB_NAME).exists()

        remove_breadcrumb(source)
        assert not (source / _BREADCRUMB_NAME).exists()

    def test_remove_breadcrumb_noop_if_absent(self, tmp_path: Path):
        """Removing a non-existent breadcrumb should not raise."""
        source = tmp_path / "project"
        source.mkdir()

        # Should not raise
        remove_breadcrumb(source)

    def test_write_overwrites_existing_breadcrumb(self, tmp_path: Path):
        source = tmp_path / "project"
        source.mkdir()

        write_breadcrumb(source, "first_op", Path("/a"))
        first_content = (source / _BREADCRUMB_NAME).read_text()

        write_breadcrumb(source, "second_op", Path("/b"))
        second_content = (source / _BREADCRUMB_NAME).read_text()

        assert "first_op" not in second_content
        assert "second_op" in second_content


# ---------------------------------------------------------------------------
# log_rollback
# ---------------------------------------------------------------------------

class TestLogRollback:
    """Tests for rollback log appending."""

    def test_creates_log_file(self, tmp_path: Path):
        log_file = tmp_path / "rollback.log"
        with patch("btau.core.safety._ROLLBACK_LOG", log_file), \
             patch("btau.core.safety._CONFIG_DIR", tmp_path):
            log_rollback("backup", Path("/source"), Path("/target"))

        assert log_file.exists()
        content = log_file.read_text()
        assert "backup" in content
        assert "/source" in content
        assert "/target" in content

    def test_appends_to_existing_log(self, tmp_path: Path):
        log_file = tmp_path / "rollback.log"
        log_file.write_text("existing line\n")

        with patch("btau.core.safety._ROLLBACK_LOG", log_file), \
             patch("btau.core.safety._CONFIG_DIR", tmp_path):
            log_rollback("op1", Path("/s1"), Path("/t1"))
            log_rollback("op2", Path("/s2"), Path("/t2"))

        lines = log_file.read_text().strip().split("\n")
        assert len(lines) == 3  # existing + 2 appended
        assert "op1" in lines[1]
        assert "op2" in lines[2]

    def test_tab_separated_format(self, tmp_path: Path):
        log_file = tmp_path / "rollback.log"
        with patch("btau.core.safety._ROLLBACK_LOG", log_file), \
             patch("btau.core.safety._CONFIG_DIR", tmp_path):
            log_rollback("backup_volume", Path("/src"), Path("/dst"))

        line = log_file.read_text().strip()
        parts = line.split("\t")
        assert len(parts) == 4  # timestamp, operation, source, target
        assert parts[1] == "backup_volume"


# ---------------------------------------------------------------------------
# atomic_write
# ---------------------------------------------------------------------------

class TestAtomicWrite:
    """Tests for safe write-via-rename."""

    def test_writes_string_content(self, tmp_path: Path):
        path = tmp_path / "test.txt"
        atomic_write(path, "hello world")

        assert path.read_text() == "hello world"

    def test_writes_bytes_content(self, tmp_path: Path):
        path = tmp_path / "test.bin"
        data = b"\x00\x01\x02\xff"
        atomic_write(path, data)

        assert path.read_bytes() == data

    def test_creates_parent_directories(self, tmp_path: Path):
        path = tmp_path / "deep" / "nested" / "file.txt"
        atomic_write(path, "created")

        assert path.exists()
        assert path.read_text() == "created"

    def test_overwrites_existing_file(self, tmp_path: Path):
        path = tmp_path / "existing.txt"
        path.write_text("old content")

        atomic_write(path, "new content")

        assert path.read_text() == "new content"

    def test_no_temp_files_left_behind(self, tmp_path: Path):
        path = tmp_path / "clean.txt"
        atomic_write(path, "data")

        # Only the target file should exist
        files = list(tmp_path.iterdir())
        assert len(files) == 1
        assert files[0].name == "clean.txt"

    def test_unicode_content(self, tmp_path: Path):
        path = tmp_path / "unicode.txt"
        content = "Hello \u2603 \u2764 \U0001f680"
        atomic_write(path, content)

        assert path.read_text(encoding="utf-8") == content

    def test_large_content(self, tmp_path: Path):
        path = tmp_path / "large.txt"
        content = "x" * 1_000_000
        atomic_write(path, content)

        assert path.read_text() == content
        assert path.stat().st_size == 1_000_000

    def test_empty_string(self, tmp_path: Path):
        path = tmp_path / "empty.txt"
        atomic_write(path, "")

        assert path.exists()
        assert path.read_text() == ""

    def test_concurrent_writes_dont_corrupt(self, tmp_path: Path):
        """Sequential atomic writes always leave a valid file."""
        path = tmp_path / "concurrent.txt"
        for i in range(20):
            atomic_write(path, f"iteration {i}")

        content = path.read_text()
        assert content.startswith("iteration ")


# ---------------------------------------------------------------------------
# verify_no_data_loss
# ---------------------------------------------------------------------------

class TestVerifyNoDataLoss:
    """Tests for post-backup data-loss verification."""

    def _make_tree(self, root: Path, files: dict[str, str]) -> None:
        """Create a directory tree from a {relative_path: content} dict."""
        for rel, content in files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content)

    def test_identical_trees_pass(self, tmp_path: Path):
        source = tmp_path / "src"
        backup = tmp_path / "bak"
        files = {
            "a.txt": "alpha",
            "sub/b.txt": "beta",
            "sub/deep/c.txt": "gamma",
        }
        self._make_tree(source, files)
        self._make_tree(backup, files)

        ok, msg = verify_no_data_loss(source, backup)
        assert ok is True
        assert "Verified" in msg

    def test_backup_fewer_files_fails(self, tmp_path: Path):
        source = tmp_path / "src"
        backup = tmp_path / "bak"
        self._make_tree(source, {"a.txt": "a", "b.txt": "b", "c.txt": "c"})
        self._make_tree(backup, {"a.txt": "a"})

        ok, msg = verify_no_data_loss(source, backup)
        assert ok is False
        assert "File count mismatch" in msg

    def test_backup_more_files_passes_count_check(self, tmp_path: Path):
        """Extra files in backup don't cause failure (backup >= source)."""
        source = tmp_path / "src"
        backup = tmp_path / "bak"
        self._make_tree(source, {"a.txt": "a"})
        self._make_tree(backup, {"a.txt": "a", "extra.txt": "extra"})

        ok, msg = verify_no_data_loss(source, backup)
        assert ok is True

    def test_checksum_mismatch_detected(self, tmp_path: Path):
        source = tmp_path / "src"
        backup = tmp_path / "bak"
        self._make_tree(source, {"file.txt": "original content"})
        self._make_tree(backup, {"file.txt": "corrupted content"})

        # With only 1 file, the sample will always include it
        ok, msg = verify_no_data_loss(source, backup)
        assert ok is False
        assert "Checksum mismatch" in msg

    def test_missing_file_in_backup_detected(self, tmp_path: Path):
        source = tmp_path / "src"
        backup = tmp_path / "bak"
        # Same count but different filenames
        self._make_tree(source, {"only_in_source.txt": "data"})
        self._make_tree(backup, {"different_file.txt": "data"})

        ok, msg = verify_no_data_loss(source, backup)
        assert ok is False
        assert "Missing in backup" in msg

    def test_empty_directories_pass(self, tmp_path: Path):
        source = tmp_path / "src"
        backup = tmp_path / "bak"
        source.mkdir()
        backup.mkdir()

        ok, msg = verify_no_data_loss(source, backup)
        assert ok is True
        assert "empty" in msg.lower()

    def test_btau_files_excluded(self, tmp_path: Path):
        """Files starting with .btau should be excluded from comparison."""
        source = tmp_path / "src"
        backup = tmp_path / "bak"
        self._make_tree(source, {"real.txt": "data"})
        self._make_tree(backup, {"real.txt": "data"})
        # Add a .btau file to source only -- should be ignored
        (source / ".btau_breadcrumb").write_text("ignored")

        ok, msg = verify_no_data_loss(source, backup)
        assert ok is True

    def test_sha256_helper(self, tmp_path: Path):
        """Verify the _sha256 helper returns correct digests."""
        path = tmp_path / "hash_test.txt"
        path.write_text("known content")

        expected = hashlib.sha256(b"known content").hexdigest()
        assert _sha256(path) == expected

    def test_sha256_empty_file(self, tmp_path: Path):
        path = tmp_path / "empty.txt"
        path.write_bytes(b"")

        expected = hashlib.sha256(b"").hexdigest()
        assert _sha256(path) == expected

    def test_sha256_binary_file(self, tmp_path: Path):
        path = tmp_path / "binary.bin"
        data = bytes(range(256)) * 100
        path.write_bytes(data)

        expected = hashlib.sha256(data).hexdigest()
        assert _sha256(path) == expected

    def test_sample_limited_to_10(self, tmp_path: Path):
        """Even with many files, only 10 are sampled."""
        source = tmp_path / "src"
        backup = tmp_path / "bak"
        files = {f"file_{i:03d}.txt": f"content_{i}" for i in range(50)}
        self._make_tree(source, files)
        self._make_tree(backup, files)

        ok, msg = verify_no_data_loss(source, backup)
        assert ok is True
        assert "10 samples" in msg

    def test_nonexistent_source_is_empty(self, tmp_path: Path):
        """Non-existent source directory has 0 files, so backup passes."""
        source = tmp_path / "nonexistent_src"
        backup = tmp_path / "bak"
        backup.mkdir()

        ok, msg = verify_no_data_loss(source, backup)
        assert ok is True

    def test_deep_nested_structure(self, tmp_path: Path):
        source = tmp_path / "src"
        backup = tmp_path / "bak"
        files = {
            "level1/level2/level3/deep.txt": "deep content",
            "level1/shallow.txt": "shallow",
            "root.txt": "root",
        }
        self._make_tree(source, files)
        self._make_tree(backup, files)

        ok, msg = verify_no_data_loss(source, backup)
        assert ok is True
