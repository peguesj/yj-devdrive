"""Tests for btau.core.automove."""

import time
from pathlib import Path
from unittest.mock import patch

import pytest

from btau.core.automove import AutoMoveEngine, MoveProposal, _dir_size, _last_access_days


@pytest.fixture
def engine(tmp_path: Path) -> AutoMoveEngine:
    dev_dir = tmp_path / "Developer"
    dev_dir.mkdir()
    sparse = tmp_path / "sparse"
    sparse.mkdir()
    return AutoMoveEngine(
        developer_dir=dev_dir,
        sparse_mount=sparse,
        size_threshold_gb=0.001,  # ~1 MB for testing
        age_threshold_days=0,     # Any age qualifies
        disk_pressure_threshold_gb=999999,  # Disable pressure for basic tests
        target_headroom_gb=999999,
        anti_thrash_hours=24,
    )


class TestScanLocalProjects:
    def test_finds_real_dirs(self, engine: AutoMoveEngine) -> None:
        (engine.developer_dir / "proj1").mkdir()
        (engine.developer_dir / "proj2").mkdir()
        projects = engine._scan_local_projects()
        names = [p["name"] for p in projects]
        assert "proj1" in names
        assert "proj2" in names

    def test_skips_symlinks(self, engine: AutoMoveEngine) -> None:
        real = engine.sparse_mount / "linked_proj"
        real.mkdir()
        (engine.developer_dir / "linked_proj").symlink_to(real)
        projects = engine._scan_local_projects()
        assert not any(p["name"] == "linked_proj" for p in projects)

    def test_skips_dotfiles(self, engine: AutoMoveEngine) -> None:
        (engine.developer_dir / ".hidden").mkdir()
        projects = engine._scan_local_projects()
        assert not any(p["name"] == ".hidden" for p in projects)


class TestHasActiveLocks:
    def test_no_git_dir(self, engine: AutoMoveEngine) -> None:
        proj = engine.developer_dir / "proj"
        proj.mkdir()
        assert engine._has_active_locks(proj) is False

    def test_index_lock(self, engine: AutoMoveEngine) -> None:
        proj = engine.developer_dir / "proj"
        git = proj / ".git"
        git.mkdir(parents=True)
        (git / "index.lock").touch()
        assert engine._has_active_locks(proj) is True


class TestRecentlyMoved:
    def test_no_marker(self, engine: AutoMoveEngine) -> None:
        proj = engine.developer_dir / "proj"
        proj.mkdir()
        assert engine._recently_moved(proj) is False

    def test_recent_marker(self, engine: AutoMoveEngine) -> None:
        proj = engine.developer_dir / "proj"
        proj.mkdir()
        (proj / ".btau_moved").write_text(str(time.time()))
        assert engine._recently_moved(proj) is True

    def test_old_marker(self, engine: AutoMoveEngine) -> None:
        proj = engine.developer_dir / "proj"
        proj.mkdir()
        marker = proj / ".btau_moved"
        marker.write_text(str(time.time() - 100000))
        # Force old mtime.
        import os
        old = time.time() - 100000
        os.utime(marker, (old, old))
        engine_short = AutoMoveEngine(
            developer_dir=engine.developer_dir,
            sparse_mount=engine.sparse_mount,
            anti_thrash_hours=1,
        )
        assert engine_short._recently_moved(proj) is False


class TestEvaluateRules:
    def test_empty_developer_dir(self, engine: AutoMoveEngine) -> None:
        assert engine.evaluate_rules() == []

    def test_finds_qualifying_projects(self, engine: AutoMoveEngine) -> None:
        proj = engine.developer_dir / "bigproj"
        proj.mkdir()
        # Create some files to give it size.
        (proj / "data.bin").write_bytes(b"x" * 2000)

        proposals = engine.evaluate_rules()
        assert len(proposals) >= 1
        assert proposals[0].project_name == "bigproj"

    def test_skips_locked_projects(self, engine: AutoMoveEngine) -> None:
        proj = engine.developer_dir / "locked"
        git = proj / ".git"
        git.mkdir(parents=True)
        (git / "index.lock").touch()
        (proj / "data.bin").write_bytes(b"x" * 2000)

        proposals = engine.evaluate_rules()
        assert not any(p.project_name == "locked" for p in proposals)


class TestMoveProposal:
    def test_to_dict(self) -> None:
        p = MoveProposal(
            project_name="test",
            source=Path("/a"),
            destination=Path("/b"),
            reason="size",
            size_bytes=1073741824,
            days_since_access=10.5,
            score=10.5,
        )
        d = p.to_dict()
        assert d["project_name"] == "test"
        assert d["size_gb"] == 1.0
        assert d["days_since_access"] == 10.5


class TestDirSize:
    def test_empty_dir(self, tmp_path: Path) -> None:
        d = tmp_path / "empty"
        d.mkdir()
        assert _dir_size(d) == 0

    def test_with_files(self, tmp_path: Path) -> None:
        d = tmp_path / "files"
        d.mkdir()
        (d / "a.txt").write_bytes(b"hello")
        (d / "b.txt").write_bytes(b"world!")
        assert _dir_size(d) == 11


class TestLastAccessDays:
    def test_recent_dir(self, tmp_path: Path) -> None:
        d = tmp_path / "recent"
        d.mkdir()
        (d / "file.txt").write_text("x")
        days = _last_access_days(d)
        assert days < 1.0
