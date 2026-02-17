"""Scan pipeline: resolve glob patterns, measure paths, and aggregate results.

All functions are pure -- no side effects beyond reading the filesystem.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Sequence

from dtf.types import (
    CachePath,
    CategoryDefinition,
    CategoryScanResult,
    MeasuredPath,
    ScanResult,
)


def resolve_pattern(pattern: CachePath) -> list[Path]:
    """Resolve a CachePath glob pattern to a list of real filesystem paths.

    Expands ``~`` to the user's home directory when ``expand_home`` is True.
    Returns an empty list if the base directory does not exist or nothing matches.

    Args:
        pattern: A CachePath containing the glob pattern string.

    Returns:
        Sorted list of resolved Path objects.
    """
    raw = pattern.pattern

    if pattern.expand_home and raw.startswith("~"):
        raw = str(Path.home()) + raw[1:]

    # Determine if this is a glob or a literal path
    if "*" in raw or "?" in raw or "[" in raw:
        # Split into anchor and glob portion.
        # Path.glob expects a *relative* pattern, so we root at / and make
        # the pattern relative for Path("/").glob().
        # However, pathlib cannot glob with absolute patterns directly;
        # we split at the first wildcard component.
        parts = Path(raw).parts
        base_parts: list[str] = []
        glob_parts: list[str] = []
        hit_wild = False
        for part in parts:
            if hit_wild or "*" in part or "?" in part or "[" in part:
                hit_wild = True
                glob_parts.append(part)
            else:
                base_parts.append(part)

        if not base_parts:
            base = Path("/")
        else:
            base = Path(*base_parts) if len(base_parts) > 1 else Path(base_parts[0])

        if not base.exists():
            return []

        glob_str = str(Path(*glob_parts)) if glob_parts else ""
        if not glob_str:
            return [base] if base.exists() else []

        try:
            matched = sorted(base.glob(glob_str))
        except (OSError, ValueError):
            matched = []
        return matched
    else:
        # Literal path
        p = Path(raw)
        return [p] if p.exists() else []


def measure_path(path: Path) -> MeasuredPath:
    """Measure the total size (bytes) and file count of a path.

    For a regular file, size is its own size and count is 1.
    For a directory, recursively sums all contained files.
    Silently skips files that raise permission or OS errors.

    Args:
        path: The filesystem path to measure.

    Returns:
        A frozen MeasuredPath dataclass.
    """
    total_size = 0
    file_count = 0

    try:
        if path.is_file() or path.is_symlink():
            try:
                total_size = path.stat().st_size
                file_count = 1
            except OSError:
                pass
        elif path.is_dir():
            for item in path.rglob("*"):
                if item.is_file():
                    try:
                        total_size += item.stat().st_size
                        file_count += 1
                    except OSError:
                        pass
    except OSError:
        pass

    return MeasuredPath(
        path=path,
        size_bytes=total_size,
        file_count=file_count,
    )


def scan_category(category: CategoryDefinition) -> CategoryScanResult:
    """Scan all paths defined in a single category.

    Resolves each CachePath pattern and measures every match.

    Args:
        category: The category definition to scan.

    Returns:
        A frozen CategoryScanResult with measured paths and totals.
    """
    measured: list[MeasuredPath] = []
    total_size = 0
    total_files = 0

    for cache_path in category.paths:
        resolved = resolve_pattern(cache_path)
        for real_path in resolved:
            mp = measure_path(real_path)
            if mp.size_bytes > 0 or mp.file_count > 0:
                # Attach the source pattern
                mp = MeasuredPath(
                    path=mp.path,
                    size_bytes=mp.size_bytes,
                    file_count=mp.file_count,
                    pattern_source=cache_path.pattern,
                )
                measured.append(mp)
                total_size += mp.size_bytes
                total_files += mp.file_count

    return CategoryScanResult(
        category=category,
        measured_paths=tuple(measured),
        total_size_bytes=total_size,
        total_file_count=total_files,
    )


def scan_all(categories: Sequence[CategoryDefinition]) -> ScanResult:
    """Scan all categories and return aggregate results.

    Args:
        categories: Sequence of category definitions to scan.

    Returns:
        A frozen ScanResult with per-category results and grand totals.
    """
    start = time.monotonic()

    cat_results: list[CategoryScanResult] = []
    grand_size = 0
    grand_files = 0

    for cat in categories:
        result = scan_category(cat)
        cat_results.append(result)
        grand_size += result.total_size_bytes
        grand_files += result.total_file_count

    elapsed = time.monotonic() - start

    return ScanResult(
        categories=tuple(cat_results),
        total_size_bytes=grand_size,
        total_file_count=grand_files,
        scan_duration_seconds=round(elapsed, 3),
    )
