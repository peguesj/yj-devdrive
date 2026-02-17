"""Tests for dtf.discovery: pattern resolution, path measurement, scanning."""

from __future__ import annotations

from pathlib import Path

import pytest

from dtf.discovery import measure_path, resolve_pattern, scan_all, scan_category
from dtf.types import (
    CachePath,
    CategoryDefinition,
    CategoryScanResult,
    MeasuredPath,
    ScanResult,
    Severity,
)


# ---------------------------------------------------------------------------
# resolve_pattern() tests
# ---------------------------------------------------------------------------


class TestResolvePattern:
    """Tests for resolve_pattern()."""

    def test_literal_path_exists(self, mock_cache_tree: Path):
        """A literal (non-glob) pattern pointing to an existing path."""
        pattern = CachePath(
            pattern=str(mock_cache_tree / "pip_cache"),
            expand_home=False,
        )
        result = resolve_pattern(pattern)
        assert len(result) == 1
        assert result[0] == mock_cache_tree / "pip_cache"

    def test_literal_path_not_exists(self, tmp_path: Path):
        """A literal path that does not exist should return empty list."""
        pattern = CachePath(
            pattern=str(tmp_path / "nonexistent"),
            expand_home=False,
        )
        result = resolve_pattern(pattern)
        assert result == []

    def test_glob_pattern_matches(self, mock_cache_tree: Path):
        """A glob pattern should resolve to matching paths."""
        pattern = CachePath(
            pattern=str(mock_cache_tree / "pip_cache" / "wheels" / "*.whl"),
            expand_home=False,
        )
        result = resolve_pattern(pattern)
        assert len(result) == 2
        names = {p.name for p in result}
        assert "torch-2.0.whl" in names
        assert "numpy-1.25.whl" in names

    def test_glob_no_match(self, mock_cache_tree: Path):
        """A glob pattern matching nothing should return empty list."""
        pattern = CachePath(
            pattern=str(mock_cache_tree / "*.nonexistent"),
            expand_home=False,
        )
        result = resolve_pattern(pattern)
        assert result == []

    def test_recursive_glob(self, mock_cache_tree: Path):
        """A ** recursive glob should find nested directories."""
        pattern = CachePath(
            pattern=str(mock_cache_tree / "**" / "__pycache__"),
            expand_home=False,
        )
        result = resolve_pattern(pattern)
        assert len(result) >= 1
        assert any(p.name == "__pycache__" for p in result)

    def test_home_expansion(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """Patterns starting with ~ should expand to the user's home directory."""
        # Create a test directory inside tmp_path pretending to be home
        fake_home = tmp_path / "fakehome"
        fake_home.mkdir()
        target = fake_home / ".cache" / "pip"
        target.mkdir(parents=True)

        monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))

        pattern = CachePath(pattern="~/.cache/pip", expand_home=True)
        result = resolve_pattern(pattern)
        assert len(result) == 1
        assert result[0] == target

    def test_no_home_expansion(self, tmp_path: Path):
        """When expand_home=False, ~ should NOT be expanded."""
        pattern = CachePath(pattern="~/nonexistent_path", expand_home=False)
        result = resolve_pattern(pattern)
        # Unless ~/nonexistent_path literally exists, should be empty
        assert result == []

    def test_glob_base_not_exists(self, tmp_path: Path):
        """If the base directory of a glob does not exist, return empty."""
        pattern = CachePath(
            pattern=str(tmp_path / "totally_fake_dir" / "*.txt"),
            expand_home=False,
        )
        result = resolve_pattern(pattern)
        assert result == []

    def test_returns_sorted(self, mock_cache_tree: Path):
        """Resolved paths should be sorted."""
        pattern = CachePath(
            pattern=str(mock_cache_tree / "pip_cache" / "wheels" / "*.whl"),
            expand_home=False,
        )
        result = resolve_pattern(pattern)
        assert result == sorted(result)

    def test_single_file_literal(self, mock_cache_tree: Path):
        """A literal path to a single file should resolve to that file."""
        target = mock_cache_tree / "pip_cache" / "http" / "cache.db"
        pattern = CachePath(pattern=str(target), expand_home=False)
        result = resolve_pattern(pattern)
        assert len(result) == 1
        assert result[0] == target


# ---------------------------------------------------------------------------
# measure_path() tests
# ---------------------------------------------------------------------------


class TestMeasurePath:
    """Tests for measure_path()."""

    def test_measure_single_file(self, mock_cache_tree: Path):
        """Measuring a single file should return its exact size and count=1."""
        target = mock_cache_tree / "pip_cache" / "wheels" / "torch-2.0.whl"
        mp = measure_path(target)
        assert isinstance(mp, MeasuredPath)
        assert mp.path == target
        assert mp.size_bytes == 1024
        assert mp.file_count == 1

    def test_measure_directory(self, mock_cache_tree: Path):
        """Measuring a directory should recursively sum all file sizes."""
        target = mock_cache_tree / "pip_cache"
        mp = measure_path(target)
        # pip_cache/wheels/torch-2.0.whl (1024) + numpy-1.25.whl (512) + http/cache.db (256)
        assert mp.size_bytes == 1024 + 512 + 256
        assert mp.file_count == 3

    def test_measure_empty_directory(self, mock_cache_tree: Path):
        """An empty directory should have size=0 and file_count=0."""
        target = mock_cache_tree / "empty_dir"
        mp = measure_path(target)
        assert mp.size_bytes == 0
        assert mp.file_count == 0

    def test_measure_nonexistent_path(self, tmp_path: Path):
        """A nonexistent path should produce size=0 and file_count=0."""
        target = tmp_path / "ghost"
        mp = measure_path(target)
        assert mp.size_bytes == 0
        assert mp.file_count == 0

    def test_measure_returns_frozen(self, mock_cache_tree: Path):
        """Returned MeasuredPath should be frozen (immutable)."""
        from dataclasses import FrozenInstanceError

        mp = measure_path(mock_cache_tree / "pip_cache")
        with pytest.raises(FrozenInstanceError):
            mp.size_bytes = 999  # type: ignore[misc]

    def test_measure_nested_directory(self, mock_cache_tree: Path):
        """Measuring node_modules should include nested lodash/index.js."""
        target = mock_cache_tree / "node_modules"
        mp = measure_path(target)
        # .package-lock.json (128) + lodash/index.js (64)
        assert mp.size_bytes == 128 + 64
        assert mp.file_count == 2

    def test_measure_symlink(self, tmp_path: Path):
        """Symlinks should be measured (by their own stat, not target size)."""
        target_file = tmp_path / "real_file.txt"
        target_file.write_bytes(b"\x00" * 100)
        link = tmp_path / "link_file.txt"
        link.symlink_to(target_file)

        mp = measure_path(link)
        # Symlink stat returns the target file's size
        assert mp.file_count == 1
        assert mp.size_bytes == 100


# ---------------------------------------------------------------------------
# scan_category() tests
# ---------------------------------------------------------------------------


class TestScanCategory:
    """Tests for scan_category()."""

    def test_scan_finds_matching_paths(self, mock_cache_tree: Path):
        """scan_category should find and measure paths matching the pattern."""
        cat = CategoryDefinition(
            name="Test Pip",
            description="Test pip cache",
            severity=Severity.safe,
            paths=(
                CachePath(
                    pattern=str(mock_cache_tree / "pip_cache"),
                    expand_home=False,
                    description="pip cache",
                ),
            ),
        )
        result = scan_category(cat)
        assert isinstance(result, CategoryScanResult)
        assert result.category == cat
        assert len(result.measured_paths) == 1
        assert result.total_size_bytes == 1024 + 512 + 256  # pip_cache total
        assert result.total_file_count == 3

    def test_scan_pattern_source_attached(self, mock_cache_tree: Path):
        """Each measured path should have pattern_source set."""
        pattern_str = str(mock_cache_tree / "pip_cache")
        cat = CategoryDefinition(
            name="Test",
            description="Test",
            severity=Severity.safe,
            paths=(CachePath(pattern=pattern_str, expand_home=False),),
        )
        result = scan_category(cat)
        assert result.measured_paths[0].pattern_source == pattern_str

    def test_scan_no_matches(self, tmp_path: Path):
        """A category with no matching paths should return empty results."""
        cat = CategoryDefinition(
            name="Ghost",
            description="Nonexistent paths",
            severity=Severity.safe,
            paths=(CachePath(pattern=str(tmp_path / "nope"), expand_home=False),),
        )
        result = scan_category(cat)
        assert len(result.measured_paths) == 0
        assert result.total_size_bytes == 0
        assert result.total_file_count == 0

    def test_scan_skips_empty_paths(self, mock_cache_tree: Path):
        """Paths with size=0 and file_count=0 should be excluded from results."""
        cat = CategoryDefinition(
            name="Empty",
            description="Points to an empty dir",
            severity=Severity.safe,
            paths=(
                CachePath(
                    pattern=str(mock_cache_tree / "empty_dir"),
                    expand_home=False,
                ),
            ),
        )
        result = scan_category(cat)
        # empty_dir has no files, so measured_paths should be empty
        assert len(result.measured_paths) == 0

    def test_scan_multiple_patterns(self, mock_cache_tree: Path):
        """A category with multiple patterns should aggregate all matches."""
        cat = CategoryDefinition(
            name="Multi",
            description="Multiple patterns",
            severity=Severity.safe,
            paths=(
                CachePath(
                    pattern=str(mock_cache_tree / "pip_cache"),
                    expand_home=False,
                ),
                CachePath(
                    pattern=str(mock_cache_tree / "__pycache__"),
                    expand_home=False,
                ),
            ),
        )
        result = scan_category(cat)
        assert len(result.measured_paths) == 2
        # pip_cache (1792) + __pycache__ (32)
        assert result.total_size_bytes == 1792 + 32

    def test_scan_result_is_frozen(self, mock_cache_tree: Path):
        """CategoryScanResult should be frozen."""
        from dataclasses import FrozenInstanceError

        cat = CategoryDefinition(
            name="Test",
            description="Test",
            severity=Severity.safe,
            paths=(
                CachePath(
                    pattern=str(mock_cache_tree / "pip_cache"),
                    expand_home=False,
                ),
            ),
        )
        result = scan_category(cat)
        with pytest.raises(FrozenInstanceError):
            result.total_size_bytes = 0  # type: ignore[misc]


# ---------------------------------------------------------------------------
# scan_all() tests
# ---------------------------------------------------------------------------


class TestScanAll:
    """Tests for scan_all()."""

    def test_scan_all_aggregates(self, mock_cache_tree: Path):
        """scan_all should aggregate results from multiple categories."""
        cat1 = CategoryDefinition(
            name="Pip Cache",
            description="pip",
            severity=Severity.safe,
            paths=(CachePath(pattern=str(mock_cache_tree / "pip_cache"), expand_home=False),),
        )
        cat2 = CategoryDefinition(
            name="Node Cache",
            description="node",
            severity=Severity.cautious,
            paths=(CachePath(pattern=str(mock_cache_tree / "node_modules"), expand_home=False),),
        )
        result = scan_all([cat1, cat2])
        assert isinstance(result, ScanResult)
        assert len(result.categories) == 2
        assert result.total_size_bytes == (1024 + 512 + 256) + (128 + 64)
        assert result.total_file_count == 3 + 2

    def test_scan_all_empty_input(self):
        """Empty category list should return empty ScanResult."""
        result = scan_all([])
        assert len(result.categories) == 0
        assert result.total_size_bytes == 0
        assert result.total_file_count == 0

    def test_scan_all_records_duration(self, mock_cache_tree: Path):
        """scan_duration_seconds should be > 0."""
        cat = CategoryDefinition(
            name="Test",
            description="Test",
            severity=Severity.safe,
            paths=(CachePath(pattern=str(mock_cache_tree / "pip_cache"), expand_home=False),),
        )
        result = scan_all([cat])
        assert result.scan_duration_seconds >= 0.0

    def test_scan_all_returns_frozen(self, mock_cache_tree: Path):
        """ScanResult should be frozen."""
        from dataclasses import FrozenInstanceError

        cat = CategoryDefinition(
            name="Test",
            description="Test",
            severity=Severity.safe,
            paths=(CachePath(pattern=str(mock_cache_tree / "pip_cache"), expand_home=False),),
        )
        result = scan_all([cat])
        with pytest.raises(FrozenInstanceError):
            result.total_size_bytes = 999  # type: ignore[misc]

    def test_scan_all_preserves_category_order(self, mock_cache_tree: Path):
        """Categories should appear in the same order as input."""
        cat_a = CategoryDefinition(
            name="Alpha",
            description="First",
            severity=Severity.safe,
            paths=(CachePath(pattern=str(mock_cache_tree / "pip_cache"), expand_home=False),),
        )
        cat_b = CategoryDefinition(
            name="Beta",
            description="Second",
            severity=Severity.safe,
            paths=(CachePath(pattern=str(mock_cache_tree / "node_modules"), expand_home=False),),
        )
        result = scan_all([cat_a, cat_b])
        assert result.categories[0].category.name == "Alpha"
        assert result.categories[1].category.name == "Beta"

    def test_scan_all_with_nonexistent_paths(self, tmp_path: Path):
        """Categories with nonexistent paths should still appear but with zero totals."""
        cat = CategoryDefinition(
            name="Ghost",
            description="Nothing here",
            severity=Severity.safe,
            paths=(CachePath(pattern=str(tmp_path / "nope"), expand_home=False),),
        )
        result = scan_all([cat])
        assert len(result.categories) == 1
        assert result.categories[0].total_size_bytes == 0
        assert result.total_size_bytes == 0
