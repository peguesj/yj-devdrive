"""Tests for btau.core.devdrive -- symlink forest builder.

Uses tmp_path to create real symlinks and directories, validating
build_forest, resolve_conflicts, check_forest_health, and list_projects.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from btau.core.devdrive import (
    build_forest,
    check_forest_health,
    list_projects,
    resolve_conflicts,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_volumes(tmp_path: Path, layout: dict[str, list[str]]) -> list[dict[str, Any]]:
    """Create real directories and return volume dicts.

    layout: {"LNDA": ["proj-a", "proj-b"], "HAOS": ["proj-c"]}
    """
    volumes = []
    for vol_name, projects in layout.items():
        vol_root = tmp_path / "Volumes" / vol_name
        dev_path = vol_root / "900DEVELOPER"
        dev_path.mkdir(parents=True)
        for proj in projects:
            (dev_path / proj).mkdir()
            # Put a marker file in each project to verify link targets
            (dev_path / proj / "marker.txt").write_text(f"{vol_name}/{proj}")

        volumes.append({
            "name": vol_name,
            "mount_point": str(vol_root),
            "devdrive_path": str(dev_path),
            "projects": projects,
            "has_devdrive": True,
        })
    return volumes


# ---------------------------------------------------------------------------
# resolve_conflicts
# ---------------------------------------------------------------------------

class TestResolveConflicts:
    """Tests for duplicate project-name resolution."""

    def test_unique_names_get_original_link_name(self):
        projects = [
            {"name": "alpha", "volume": "LNDA", "source_path": "/a"},
            {"name": "beta", "volume": "HAOS", "source_path": "/b"},
        ]
        resolved = resolve_conflicts(projects)

        by_name = {r["link_name"]: r for r in resolved}
        assert "alpha" in by_name
        assert "beta" in by_name
        assert by_name["alpha"]["conflict"] is False
        assert by_name["beta"]["conflict"] is False

    def test_duplicate_names_get_volume_suffix(self):
        projects = [
            {"name": "shared", "volume": "LNDA", "source_path": "/a/shared"},
            {"name": "shared", "volume": "HAOS", "source_path": "/b/shared"},
        ]
        resolved = resolve_conflicts(projects)

        link_names = {r["link_name"] for r in resolved}
        assert "shared@LNDA" in link_names
        assert "shared@HAOS" in link_names
        for r in resolved:
            assert r["conflict"] is True

    def test_mixed_unique_and_duplicate(self):
        projects = [
            {"name": "unique-proj", "volume": "LNDA", "source_path": "/a"},
            {"name": "dup", "volume": "LNDA", "source_path": "/a/dup"},
            {"name": "dup", "volume": "HAOS", "source_path": "/b/dup"},
        ]
        resolved = resolve_conflicts(projects)

        link_names = {r["link_name"] for r in resolved}
        assert "unique-proj" in link_names
        assert "dup@LNDA" in link_names
        assert "dup@HAOS" in link_names

    def test_empty_input(self):
        assert resolve_conflicts([]) == []

    def test_single_project(self):
        projects = [{"name": "solo", "volume": "LNDA", "source_path": "/a"}]
        resolved = resolve_conflicts(projects)
        assert len(resolved) == 1
        assert resolved[0]["link_name"] == "solo"
        assert resolved[0]["conflict"] is False

    def test_results_sorted_by_link_name(self):
        projects = [
            {"name": "zebra", "volume": "V1", "source_path": "/z"},
            {"name": "alpha", "volume": "V1", "source_path": "/a"},
            {"name": "middle", "volume": "V1", "source_path": "/m"},
        ]
        resolved = resolve_conflicts(projects)
        link_names = [r["link_name"] for r in resolved]
        assert link_names == sorted(link_names)

    def test_three_way_conflict(self):
        """Three volumes with the same project name."""
        projects = [
            {"name": "app", "volume": "V1", "source_path": "/v1/app"},
            {"name": "app", "volume": "V2", "source_path": "/v2/app"},
            {"name": "app", "volume": "V3", "source_path": "/v3/app"},
        ]
        resolved = resolve_conflicts(projects)
        assert len(resolved) == 3
        link_names = {r["link_name"] for r in resolved}
        assert link_names == {"app@V1", "app@V2", "app@V3"}


# ---------------------------------------------------------------------------
# build_forest
# ---------------------------------------------------------------------------

class TestBuildForest:
    """Tests for symlink creation in a real temp directory."""

    def test_creates_symlinks_for_all_projects(self, tmp_path: Path):
        mount = tmp_path / "mount"
        mount.mkdir()
        volumes = _make_volumes(tmp_path, {"LNDA": ["proj-a", "proj-b"]})

        result = build_forest(mount, volumes)

        assert "proj-a" in result["created"]
        assert "proj-b" in result["created"]
        assert result["errors"] == []

        # Verify actual symlinks exist
        link_a = mount / "proj-a"
        assert link_a.is_symlink()
        assert (link_a / "marker.txt").read_text() == "LNDA/proj-a"

    def test_skips_existing_correct_symlinks(self, tmp_path: Path):
        mount = tmp_path / "mount"
        mount.mkdir()
        volumes = _make_volumes(tmp_path, {"LNDA": ["proj-a"]})

        # First build
        build_forest(mount, volumes)
        # Second build -- should skip
        result = build_forest(mount, volumes)

        assert "proj-a" in result["skipped"]
        assert result["created"] == []

    def test_replaces_stale_symlinks(self, tmp_path: Path):
        mount = tmp_path / "mount"
        mount.mkdir()
        volumes = _make_volumes(tmp_path, {"LNDA": ["proj-a"]})

        # Create a stale symlink pointing elsewhere
        stale_target = tmp_path / "old_target"
        stale_target.mkdir()
        (mount / "proj-a").symlink_to(stale_target)

        result = build_forest(mount, volumes)

        assert "proj-a" in result["created"]
        # The symlink should now point to the correct target
        actual_target = (mount / "proj-a").resolve()
        expected_target = Path(volumes[0]["devdrive_path"]) / "proj-a"
        assert actual_target == expected_target.resolve()

    def test_conflict_resolution_with_real_symlinks(self, tmp_path: Path):
        mount = tmp_path / "mount"
        mount.mkdir()
        volumes = _make_volumes(tmp_path, {
            "LNDA": ["shared-proj"],
            "HAOS": ["shared-proj"],
        })

        result = build_forest(mount, volumes)

        # Both should be created with @volume suffixes
        created_set = set(result["created"])
        assert "shared-proj@LNDA" in created_set or "shared-proj@HAOS" in created_set
        assert len(result["conflicts"]) == 2

        # Verify both symlinks resolve correctly
        for link_name in ["shared-proj@LNDA", "shared-proj@HAOS"]:
            link = mount / link_name
            assert link.is_symlink(), f"{link_name} should be a symlink"
            assert link.exists(), f"{link_name} target should exist"

    def test_raises_on_missing_mount_point(self, tmp_path: Path):
        nonexistent = tmp_path / "does_not_exist"
        with pytest.raises(FileNotFoundError, match="does not exist"):
            build_forest(nonexistent, [])

    def test_volumes_without_devdrive_path_skipped(self, tmp_path: Path):
        mount = tmp_path / "mount"
        mount.mkdir()
        volumes = [
            {"name": "EMPTY", "devdrive_path": None, "projects": []},
        ]
        result = build_forest(mount, volumes)

        assert result["created"] == []
        assert result["errors"] == []

    def test_build_returns_all_keys(self, tmp_path: Path):
        mount = tmp_path / "mount"
        mount.mkdir()
        result = build_forest(mount, [])

        assert "created" in result
        assert "skipped" in result
        assert "conflicts" in result
        assert "errors" in result


# ---------------------------------------------------------------------------
# check_forest_health
# ---------------------------------------------------------------------------

class TestCheckForestHealth:
    """Tests for health auditing of the symlink forest."""

    def test_healthy_symlinks(self, tmp_path: Path):
        mount = tmp_path / "mount"
        mount.mkdir()
        target = tmp_path / "real_project"
        target.mkdir()
        (mount / "proj").symlink_to(target)

        health = check_forest_health(mount)

        assert health["healthy"] == ["proj"]
        assert health["broken"] == []
        assert health["not_symlink"] == []
        assert health["total"] == 1

    def test_broken_symlinks(self, tmp_path: Path):
        mount = tmp_path / "mount"
        mount.mkdir()
        (mount / "dead-link").symlink_to("/nonexistent/path/nowhere")

        health = check_forest_health(mount)

        assert health["healthy"] == []
        assert health["broken"] == ["dead-link"]
        assert health["total"] == 1

    def test_regular_directories_flagged(self, tmp_path: Path):
        mount = tmp_path / "mount"
        mount.mkdir()
        (mount / "real-dir").mkdir()

        health = check_forest_health(mount)

        assert health["not_symlink"] == ["real-dir"]
        assert health["healthy"] == []

    def test_hidden_entries_ignored(self, tmp_path: Path):
        mount = tmp_path / "mount"
        mount.mkdir()
        (mount / ".hidden").mkdir()
        (mount / ".DS_Store").write_text("")

        health = check_forest_health(mount)

        assert health["total"] == 0
        assert health["healthy"] == []
        assert health["broken"] == []
        assert health["not_symlink"] == []

    def test_mixed_health(self, tmp_path: Path):
        mount = tmp_path / "mount"
        mount.mkdir()

        alive_target = tmp_path / "alive"
        alive_target.mkdir()

        (mount / "good-link").symlink_to(alive_target)
        (mount / "bad-link").symlink_to("/no/such/path")
        (mount / "plain-dir").mkdir()

        health = check_forest_health(mount)

        assert health["healthy"] == ["good-link"]
        assert health["broken"] == ["bad-link"]
        assert health["not_symlink"] == ["plain-dir"]
        assert health["total"] == 3

    def test_nonexistent_mount_returns_empty(self, tmp_path: Path):
        health = check_forest_health(tmp_path / "nonexistent")

        assert health == {"healthy": [], "broken": [], "not_symlink": [], "total": 0}

    def test_entries_sorted_alphabetically(self, tmp_path: Path):
        mount = tmp_path / "mount"
        mount.mkdir()
        targets = []
        for name in ["zebra", "alpha", "middle"]:
            t = tmp_path / name
            t.mkdir()
            targets.append(t)
            (mount / name).symlink_to(t)

        health = check_forest_health(mount)
        assert health["healthy"] == ["alpha", "middle", "zebra"]


# ---------------------------------------------------------------------------
# list_projects
# ---------------------------------------------------------------------------

class TestListProjects:
    """Tests for listing projects visible in the forest."""

    def test_lists_symlinks_with_volume_info(self, tmp_path: Path):
        """Volume name is parsed from /Volumes/<NAME>/... in the symlink target."""
        mount = tmp_path / "mount"
        mount.mkdir()

        # Use a /Volumes/ path so list_projects can parse the volume name.
        # The target won't exist, so alive=False, but source_volume is set.
        (mount / "my-proj").symlink_to("/Volumes/LNDA/900DEVELOPER/my-proj")

        projects = list_projects(mount)

        assert len(projects) == 1
        proj = projects[0]
        assert proj["name"] == "my-proj"
        assert proj["is_symlink"] is True
        assert proj["alive"] is False  # target doesn't exist on this machine
        assert proj["source_volume"] == "LNDA"

    def test_alive_symlink(self, tmp_path: Path):
        """Symlink to a real directory is reported as alive."""
        mount = tmp_path / "mount"
        mount.mkdir()
        target = tmp_path / "real_project"
        target.mkdir()

        (mount / "proj").symlink_to(target)

        projects = list_projects(mount)

        assert len(projects) == 1
        assert projects[0]["is_symlink"] is True
        assert projects[0]["alive"] is True

    def test_dead_symlink_marked_not_alive(self, tmp_path: Path):
        mount = tmp_path / "mount"
        mount.mkdir()
        (mount / "dead").symlink_to("/Volumes/GONE/900DEVELOPER/dead")

        projects = list_projects(mount)

        assert len(projects) == 1
        assert projects[0]["alive"] is False
        assert projects[0]["source_volume"] == "GONE"

    def test_regular_dir_has_no_source_volume(self, tmp_path: Path):
        mount = tmp_path / "mount"
        mount.mkdir()
        (mount / "local-proj").mkdir()

        projects = list_projects(mount)

        assert len(projects) == 1
        proj = projects[0]
        assert proj["is_symlink"] is False
        assert proj["source_volume"] is None

    def test_hidden_entries_excluded(self, tmp_path: Path):
        mount = tmp_path / "mount"
        mount.mkdir()
        (mount / ".hidden").mkdir()
        (mount / "visible").mkdir()

        projects = list_projects(mount)

        names = [p["name"] for p in projects]
        assert ".hidden" not in names
        assert "visible" in names

    def test_empty_mount(self, tmp_path: Path):
        mount = tmp_path / "mount"
        mount.mkdir()

        projects = list_projects(mount)
        assert projects == []

    def test_nonexistent_mount_returns_empty(self, tmp_path: Path):
        projects = list_projects(tmp_path / "nonexistent")
        assert projects == []

    def test_non_volumes_path_gives_none_volume(self, tmp_path: Path):
        """Symlinks pointing outside /Volumes/ have source_volume = None."""
        mount = tmp_path / "mount"
        mount.mkdir()
        target = tmp_path / "local" / "project"
        target.mkdir(parents=True)
        (mount / "proj").symlink_to(target)

        projects = list_projects(mount)
        assert projects[0]["source_volume"] is None

    def test_results_sorted_alphabetically(self, tmp_path: Path):
        mount = tmp_path / "mount"
        mount.mkdir()
        for name in ["zebra", "alpha", "middle"]:
            (mount / name).mkdir()

        projects = list_projects(mount)
        names = [p["name"] for p in projects]
        assert names == ["alpha", "middle", "zebra"]
