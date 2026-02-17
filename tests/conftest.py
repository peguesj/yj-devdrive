"""Shared fixtures for BTAU and DTF test suites."""

from __future__ import annotations

import json
import plistlib
from pathlib import Path
from typing import Any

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
    MeasuredPath,
    ScanResult,
    Severity,
    SystemInfo,
)


@pytest.fixture
def sample_diskutil_list_plist() -> bytes:
    """A realistic diskutil list -plist output with two external volumes."""
    data = {
        "AllDisksAndPartitions": [
            {
                "DeviceIdentifier": "disk0",
                "Partitions": [
                    {"DeviceIdentifier": "disk0s1"},
                ],
            },
            {
                "DeviceIdentifier": "disk3",
                "APFSVolumes": [
                    {"DeviceIdentifier": "disk3s1"},
                    {"DeviceIdentifier": "disk3s2"},
                ],
            },
            {
                "DeviceIdentifier": "disk4",
                "APFSVolumes": [
                    {"DeviceIdentifier": "disk4s1"},
                ],
            },
        ],
    }
    return plistlib.dumps(data)


def make_volume_info_plist(
    name: str,
    mount_point: str,
    total_bytes: int = 100_000_000_000,
    free_bytes: int = 50_000_000_000,
    fs_type: str = "apfs",
) -> bytes:
    """Build a diskutil info -plist bytes blob for a single volume."""
    data = {
        "VolumeName": name,
        "MountPoint": mount_point,
        "TotalSize": total_bytes,
        "FreeSpace": free_bytes,
        "FilesystemType": fs_type,
    }
    return plistlib.dumps(data)


@pytest.fixture
def volume_info_lnda() -> dict[str, Any]:
    """Volume dict for LNDA with a devdrive containing two projects."""
    return {
        "name": "LNDA",
        "mount_point": "/Volumes/LNDA",
        "total_bytes": 292_000_000_000,
        "free_bytes": 10_000_000_000,
        "fs_type": "apfs",
        "has_devdrive": True,
        "devdrive_path": "/Volumes/LNDA/900DEVELOPER",
        "projects": ["project-alpha", "project-beta"],
    }


@pytest.fixture
def volume_info_haos() -> dict[str, Any]:
    """Volume dict for HAOS with a devdrive containing one project."""
    return {
        "name": "HAOS",
        "mount_point": "/Volumes/HAOS",
        "total_bytes": 127_000_000_000,
        "free_bytes": 105_000_000_000,
        "fs_type": "apfs",
        "has_devdrive": True,
        "devdrive_path": "/Volumes/HAOS/900DEVELOPER",
        "projects": ["project-gamma"],
    }


@pytest.fixture
def system_volume_macintosh() -> dict[str, Any]:
    """A system volume that should be filtered out."""
    return {
        "name": "Macintosh HD",
        "mount_point": "/",
        "total_bytes": 500_000_000_000,
        "free_bytes": 100_000_000_000,
        "fs_type": "apfs",
        "has_devdrive": False,
        "devdrive_path": None,
        "projects": [],
    }


@pytest.fixture
def devdrive_mount(tmp_path: Path) -> Path:
    """Create a temporary directory to act as the 900DEVELOPER mount point."""
    mount = tmp_path / "900DEVELOPER"
    mount.mkdir()
    return mount


@pytest.fixture
def populated_source(tmp_path: Path) -> Path:
    """Create a source directory with realistic file structure for backup tests."""
    src = tmp_path / "source_project"
    src.mkdir()
    (src / "README.md").write_text("# Test Project\n")
    (src / "src").mkdir()
    (src / "src" / "main.py").write_text("print('hello')\n")
    (src / "src" / "utils.py").write_text("def helper(): pass\n")
    (src / "data").mkdir()
    (src / "data" / "config.json").write_text('{"key": "value"}\n')
    (src / "data" / "sample.txt").write_text("sample data content\n")
    return src


# ===================================================================
# DTF fixtures
# ===================================================================

_CATEGORY_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "DTF Category Definition",
    "type": "object",
    "required": ["name", "description", "severity"],
    "additionalProperties": False,
    "properties": {
        "name": {"type": "string"},
        "description": {"type": "string"},
        "severity": {"type": "string", "enum": ["safe", "cautious", "dangerous"]},
        "requires": {"type": "array", "items": {"type": "string"}, "default": []},
        "tags": {"type": "array", "items": {"type": "string"}, "default": []},
        "enabled": {"type": "boolean", "default": True},
        "paths": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["pattern"],
                "additionalProperties": False,
                "properties": {
                    "pattern": {"type": "string"},
                    "expand_home": {"type": "boolean", "default": True},
                    "description": {"type": "string", "default": ""},
                },
            },
            "default": [],
        },
        "commands": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["command"],
                "additionalProperties": False,
                "properties": {
                    "command": {"type": "string"},
                    "check_command": {"type": "string", "default": ""},
                    "description": {"type": "string", "default": ""},
                    "requires_sudo": {"type": "boolean", "default": False},
                },
            },
            "default": [],
        },
    },
}


@pytest.fixture
def category_schema() -> dict:
    """Return a copy of the JSON schema for category YAML files."""
    return _CATEGORY_SCHEMA.copy()


# ---------------------------------------------------------------------------
# Mock filesystem helpers
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_cache_tree(tmp_path: Path) -> Path:
    """Build a mock cache directory tree with measurable files.

    Layout:
        tmp_path/
            pip_cache/
                wheels/
                    torch-2.0.whl    (1024 bytes)
                    numpy-1.25.whl   (512 bytes)
                http/
                    cache.db         (256 bytes)
            node_modules/
                .package-lock.json  (128 bytes)
                lodash/
                    index.js         (64 bytes)
            __pycache__/
                app.cpython-312.pyc (32 bytes)
            empty_dir/
    """
    # pip_cache
    wheels = tmp_path / "pip_cache" / "wheels"
    wheels.mkdir(parents=True)
    (wheels / "torch-2.0.whl").write_bytes(b"\x00" * 1024)
    (wheels / "numpy-1.25.whl").write_bytes(b"\x00" * 512)

    http = tmp_path / "pip_cache" / "http"
    http.mkdir(parents=True)
    (http / "cache.db").write_bytes(b"\x00" * 256)

    # node_modules
    lodash = tmp_path / "node_modules" / "lodash"
    lodash.mkdir(parents=True)
    (tmp_path / "node_modules" / ".package-lock.json").write_bytes(b"\x00" * 128)
    (lodash / "index.js").write_bytes(b"\x00" * 64)

    # __pycache__
    pycache = tmp_path / "__pycache__"
    pycache.mkdir()
    (pycache / "app.cpython-312.pyc").write_bytes(b"\x00" * 32)

    # empty_dir (for edge cases)
    (tmp_path / "empty_dir").mkdir()

    return tmp_path


# ---------------------------------------------------------------------------
# Category definition fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def safe_category() -> CategoryDefinition:
    """A simple 'safe' severity category with one path and no commands."""
    return CategoryDefinition(
        name="Python Cache",
        description="Python bytecode caches",
        severity=Severity.safe,
        paths=(
            CachePath(pattern="**/__pycache__", expand_home=False, description="bytecode"),
        ),
        tags=("dev",),
        enabled=True,
    )


@pytest.fixture
def cautious_category() -> CategoryDefinition:
    """A 'cautious' severity category with a path and a command."""
    return CategoryDefinition(
        name="Node Modules",
        description="Node.js dependency trees",
        severity=Severity.cautious,
        paths=(
            CachePath(pattern="**/node_modules", expand_home=False),
        ),
        commands=(
            CleanCommand(
                command="npm cache clean --force",
                check_command="command -v npm",
                description="Purge npm cache",
            ),
        ),
        requires=("node",),
        tags=("dev",),
        enabled=True,
    )


@pytest.fixture
def dangerous_category() -> CategoryDefinition:
    """A 'dangerous' severity category."""
    return CategoryDefinition(
        name="Docker Volumes",
        description="Docker data volumes and build cache",
        severity=Severity.dangerous,
        paths=(
            CachePath(pattern="/var/lib/docker/volumes/*", expand_home=False),
        ),
        commands=(
            CleanCommand(
                command="docker system prune -af",
                check_command="command -v docker",
                description="Purge all Docker build cache and images",
                requires_sudo=True,
            ),
        ),
        requires=("docker",),
        tags=("container",),
        enabled=True,
    )


@pytest.fixture
def disabled_category() -> CategoryDefinition:
    """A disabled category that should be filtered out."""
    return CategoryDefinition(
        name="Disabled Cache",
        description="This category is disabled",
        severity=Severity.safe,
        paths=(CachePath(pattern="/tmp/disabled_cache"),),
        enabled=False,
    )


@pytest.fixture
def all_categories(
    safe_category: CategoryDefinition,
    cautious_category: CategoryDefinition,
    dangerous_category: CategoryDefinition,
    disabled_category: CategoryDefinition,
) -> tuple[CategoryDefinition, ...]:
    """All test categories as a tuple."""
    return (safe_category, cautious_category, dangerous_category, disabled_category)


# ---------------------------------------------------------------------------
# SystemInfo fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def full_system_info() -> SystemInfo:
    """SystemInfo with many runtimes and package managers available."""
    return SystemInfo(
        os_name="darwin",
        os_version="macOS 15.3",
        cpu_arch="arm64",
        hostname="test-mac",
        username="testuser",
        is_root=False,
        has_sudo=True,
        package_managers=("brew", "npm", "pip", "cargo"),
        runtimes=("python", "node", "rust", "docker"),
        disk_total_bytes=500_000_000_000,
        disk_free_bytes=250_000_000_000,
        disk_used_percent=50.0,
    )


@pytest.fixture
def minimal_system_info() -> SystemInfo:
    """SystemInfo with no runtimes or package managers detected."""
    return SystemInfo(
        os_name="linux",
        os_version="Ubuntu 24.04",
        cpu_arch="x86_64",
        hostname="minimal-box",
        username="user",
        is_root=False,
        has_sudo=False,
        package_managers=(),
        runtimes=(),
        disk_total_bytes=100_000_000_000,
        disk_free_bytes=90_000_000_000,
        disk_used_percent=10.0,
    )


# ---------------------------------------------------------------------------
# Scan result fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def sample_measured_paths(tmp_path: Path) -> tuple[MeasuredPath, ...]:
    """Pre-built MeasuredPath tuples for plan/report testing."""
    return (
        MeasuredPath(
            path=tmp_path / "pip_cache",
            size_bytes=1792,
            file_count=3,
            pattern_source="~/.cache/pip",
        ),
        MeasuredPath(
            path=tmp_path / "node_modules",
            size_bytes=192,
            file_count=2,
            pattern_source="**/node_modules",
        ),
    )


@pytest.fixture
def sample_scan_result(
    safe_category: CategoryDefinition,
    cautious_category: CategoryDefinition,
    tmp_path: Path,
) -> ScanResult:
    """A scan result with two categories containing measured paths."""
    pip_mp = MeasuredPath(
        path=tmp_path / "pip_cache",
        size_bytes=1792,
        file_count=3,
        pattern_source="**/__pycache__",
    )
    node_mp = MeasuredPath(
        path=tmp_path / "node_modules",
        size_bytes=192,
        file_count=2,
        pattern_source="**/node_modules",
    )

    cat_scan_safe = CategoryScanResult(
        category=safe_category,
        measured_paths=(pip_mp,),
        total_size_bytes=1792,
        total_file_count=3,
    )
    cat_scan_cautious = CategoryScanResult(
        category=cautious_category,
        measured_paths=(node_mp,),
        total_size_bytes=192,
        total_file_count=2,
    )

    return ScanResult(
        categories=(cat_scan_safe, cat_scan_cautious),
        total_size_bytes=1984,
        total_file_count=5,
        scan_duration_seconds=0.123,
    )


@pytest.fixture
def empty_scan_result() -> ScanResult:
    """A scan result with no categories (nothing found)."""
    return ScanResult()


# ---------------------------------------------------------------------------
# Plan and report fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def sample_clean_plan(tmp_path: Path) -> CleanPlan:
    """A clean plan with one item, for executor tests."""
    mp = MeasuredPath(
        path=tmp_path / "pip_cache",
        size_bytes=1792,
        file_count=3,
        pattern_source="~/.cache/pip",
    )
    item = CleanPlanItem(
        category_name="Python Cache",
        severity=Severity.safe,
        paths_to_delete=(mp,),
        commands_to_run=(),
        estimated_freed_bytes=1792,
    )
    return CleanPlan(
        items=(item,),
        total_estimated_freed_bytes=1792,
        max_severity=Severity.safe,
        dry_run=True,
    )


@pytest.fixture
def sample_clean_report() -> CleanReport:
    """A clean report for reporter tests."""
    result = CleanResult(
        category_name="Python Cache",
        paths_deleted=(Path("/tmp/test/__pycache__"),),
        commands_executed=("pip cache purge",),
        bytes_freed=1792,
        errors=(),
        duration_seconds=0.05,
    )
    return CleanReport(
        results=(result,),
        total_bytes_freed=1792,
        total_errors=0,
        duration_seconds=0.1,
        dry_run=True,
        disk_free_before=250_000_000_000,
        disk_free_after=250_001_792_000,
    )


# ---------------------------------------------------------------------------
# YAML category directory fixtures (for registry tests)
# ---------------------------------------------------------------------------


@pytest.fixture
def yaml_categories_dir(tmp_path: Path) -> Path:
    """Create a temporary categories directory with valid YAML files + schema.

    Produces:
        tmp_path/categories/
            _schema.json
            python.yaml
            node.yaml
            invalid.yaml   (missing required field -> should be skipped)
            _hidden.yaml    (starts with _ -> should be skipped)
    """
    cat_dir = tmp_path / "categories"
    cat_dir.mkdir()

    # Write the schema
    (cat_dir / "_schema.json").write_text(json.dumps(_CATEGORY_SCHEMA, indent=2))

    # Valid: python.yaml (safe severity)
    (cat_dir / "python.yaml").write_text(
        "name: Python\n"
        "description: Python caches\n"
        "severity: safe\n"
        "tags: [dev]\n"
        "paths:\n"
        "  - pattern: '**/__pycache__'\n"
        "    description: bytecode\n"
        "commands:\n"
        "  - command: 'pip cache purge'\n"
        "    check_command: 'command -v pip'\n"
    )

    # Valid: node.yaml (cautious severity, requires node)
    (cat_dir / "node.yaml").write_text(
        "name: Node\n"
        "description: Node.js caches\n"
        "severity: cautious\n"
        "requires: [node]\n"
        "tags: [dev]\n"
        "paths:\n"
        "  - pattern: '**/node_modules'\n"
    )

    # Invalid: missing 'severity' field
    (cat_dir / "invalid.yaml").write_text(
        "name: Bad\n"
        "description: Missing severity\n"
    )

    # Hidden: starts with underscore (should be skipped by convention)
    (cat_dir / "_hidden.yaml").write_text(
        "name: Hidden\n"
        "description: Should not be loaded\n"
        "severity: safe\n"
    )

    return cat_dir
