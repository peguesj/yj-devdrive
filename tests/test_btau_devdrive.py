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
    create_project,
    list_projects,
    pick_volume,
    resolve_conflicts,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_volumes(
    tmp_path: Path,
    layout: dict[str, list[str]],
    free_bytes: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Create real directories and return volume dicts.

    layout: {"LNDA": ["proj-a", "proj-b"], "HAOS": ["proj-c"]}
    free_bytes: optional per-volume free space, e.g. {"LNDA": 10_000, "HAOS": 50_000}
    """
    free_bytes = free_bytes or {}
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
            "free_bytes": free_bytes.get(vol_name, 0),
            "total_bytes": 0,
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


# ---------------------------------------------------------------------------
# pick_volume
# ---------------------------------------------------------------------------

class TestPickVolume:
    """Tests for volume selection logic."""

    def test_explicit_target_volume(self, tmp_path: Path):
        """Explicit target_volume arg takes priority."""
        volumes = _make_volumes(
            tmp_path,
            {"LNDA": ["proj-a"], "HAOS": []},
            free_bytes={"LNDA": 10_000, "HAOS": 500_000},
        )
        vol = pick_volume(target_volume="LNDA", volumes=volumes)
        assert vol["name"] == "LNDA"

    def test_env_var_fallback(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """DEVDRIVE_VOL env var is used when no explicit target."""
        volumes = _make_volumes(
            tmp_path,
            {"LNDA": [], "HAOS": []},
            free_bytes={"LNDA": 10_000, "HAOS": 500_000},
        )
        monkeypatch.setenv("DEVDRIVE_VOL", "LNDA")
        vol = pick_volume(volumes=volumes)
        assert vol["name"] == "LNDA"

    def test_auto_select_most_free_space(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """Without explicit target or env var, picks the volume with most free space."""
        monkeypatch.delenv("DEVDRIVE_VOL", raising=False)
        volumes = _make_volumes(
            tmp_path,
            {"LNDA": [], "HAOS": [], "PORTABLE OPS": []},
            free_bytes={"LNDA": 10_000, "HAOS": 500_000, "PORTABLE OPS": 200_000},
        )
        vol = pick_volume(volumes=volumes)
        assert vol["name"] == "HAOS"

    def test_explicit_overrides_env(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """Explicit target_volume takes priority over DEVDRIVE_VOL."""
        monkeypatch.setenv("DEVDRIVE_VOL", "LNDA")
        volumes = _make_volumes(
            tmp_path,
            {"LNDA": [], "HAOS": []},
            free_bytes={"LNDA": 10_000, "HAOS": 500_000},
        )
        vol = pick_volume(target_volume="HAOS", volumes=volumes)
        assert vol["name"] == "HAOS"

    def test_raises_on_no_volumes(self):
        """ValueError when no devdrive volumes are available."""
        with pytest.raises(ValueError, match="No devdrive volumes"):
            pick_volume(volumes=[])

    def test_raises_on_unknown_target(self, tmp_path: Path):
        """ValueError when the requested volume name is not mounted."""
        volumes = _make_volumes(tmp_path, {"LNDA": []})
        with pytest.raises(ValueError, match="MISSING"):
            pick_volume(target_volume="MISSING", volumes=volumes)

    def test_raises_on_unknown_env_var(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """ValueError when DEVDRIVE_VOL names a volume that doesn't exist."""
        monkeypatch.setenv("DEVDRIVE_VOL", "GHOST")
        volumes = _make_volumes(tmp_path, {"LNDA": []})
        with pytest.raises(ValueError, match="GHOST"):
            pick_volume(volumes=volumes)


# ---------------------------------------------------------------------------
# create_project
# ---------------------------------------------------------------------------

class TestCreateProject:
    """Tests for project creation with symlinks using mocked filesystem."""

    def _setup_volumes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        layout: dict[str, list[str]] | None = None,
        free_bytes: dict[str, int] | None = None,
    ) -> list[dict[str, Any]]:
        """Create volumes and patch pick_volume to use them."""
        layout = layout or {"HAOS": []}
        free_bytes = free_bytes or {"HAOS": 100 * 1024 ** 3}
        volumes = _make_volumes(tmp_path, layout, free_bytes=free_bytes)

        # Patch pick_volume inside devdrive module to use our fake volumes.
        import btau.core.devdrive as dd_mod
        original_pick = dd_mod.pick_volume

        def _patched_pick(target_volume=None, volumes_arg=None):
            return original_pick(target_volume=target_volume, volumes=volumes)

        monkeypatch.setattr(dd_mod, "pick_volume", _patched_pick)
        return volumes

    def test_creates_directory_and_symlinks(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """Project dir and ~/Developer symlink are created."""
        volumes = self._setup_volumes(tmp_path, monkeypatch)
        dev_dir = tmp_path / "Developer"
        forest = tmp_path / "forest"
        forest.mkdir()

        result = create_project("my-app", developer_dir=dev_dir, forest_mount=forest)

        # Real directory exists on the volume.
        real = Path(volumes[0]["devdrive_path"]) / "my-app"
        assert real.is_dir()

        # ~/Developer/my-app is a symlink to the real path.
        dev_link = dev_dir / "my-app"
        assert dev_link.is_symlink()
        assert dev_link.resolve() == real.resolve()

        # Forest link is created.
        forest_link = forest / "my-app"
        assert forest_link.is_symlink()
        assert forest_link.resolve() == real.resolve()

        # Result dict is populated.
        assert result["volume"] == "HAOS"
        assert result["real_path"] == str(real)
        assert result["dev_link"] == str(dev_link)
        assert result["forest_link"] == str(forest_link)
        assert isinstance(result["free_gb"], float)

    def test_creates_developer_dir_if_missing(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """~/Developer is created automatically if it doesn't exist."""
        self._setup_volumes(tmp_path, monkeypatch)
        dev_dir = tmp_path / "Developer"
        forest = tmp_path / "no-forest"  # doesn't exist, forest_link should be None

        result = create_project("new-proj", developer_dir=dev_dir, forest_mount=forest)

        assert dev_dir.is_dir()
        assert (dev_dir / "new-proj").is_symlink()
        assert result["forest_link"] is None

    def test_skips_forest_link_when_not_mounted(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """forest_link is None when forest_mount dir doesn't exist."""
        self._setup_volumes(tmp_path, monkeypatch)
        dev_dir = tmp_path / "Developer"

        result = create_project(
            "proj-x",
            developer_dir=dev_dir,
            forest_mount=tmp_path / "nonexistent-mount",
        )

        assert result["forest_link"] is None

    def test_raises_on_existing_project_on_volume(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """FileExistsError when the project already exists on the volume."""
        self._setup_volumes(tmp_path, monkeypatch, layout={"HAOS": ["existing"]})
        dev_dir = tmp_path / "Developer"
        forest = tmp_path / "forest"
        forest.mkdir()

        with pytest.raises(FileExistsError, match="already exists"):
            create_project("existing", developer_dir=dev_dir, forest_mount=forest)

    def test_raises_on_existing_developer_link(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """FileExistsError when ~/Developer/<name> already exists."""
        self._setup_volumes(tmp_path, monkeypatch)
        dev_dir = tmp_path / "Developer"
        dev_dir.mkdir()
        (dev_dir / "conflict").mkdir()

        with pytest.raises(FileExistsError, match="already exists"):
            create_project(
                "conflict",
                developer_dir=dev_dir,
                forest_mount=tmp_path / "forest",
            )

    def test_respects_target_volume(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """--vol flag routes to the specified volume."""
        free = {"LNDA": 10_000, "HAOS": 500_000}
        volumes = _make_volumes(tmp_path, {"LNDA": [], "HAOS": []}, free_bytes=free)

        import btau.core.devdrive as dd_mod
        original_pick = dd_mod.pick_volume

        def _patched_pick(target_volume=None, volumes_arg=None):
            return original_pick(target_volume=target_volume, volumes=volumes)

        monkeypatch.setattr(dd_mod, "pick_volume", _patched_pick)

        dev_dir = tmp_path / "Developer"
        result = create_project(
            "routed",
            target_volume="LNDA",
            developer_dir=dev_dir,
            forest_mount=tmp_path / "no-forest",
        )

        assert result["volume"] == "LNDA"
        real = Path(volumes[0]["devdrive_path"]) / "routed"
        assert real.is_dir()
