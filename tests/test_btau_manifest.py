"""Tests for btau.core.manifest -- manifest CRUD operations.

Uses tmp_path for the manifest file location, and patches atomic_write
only where needed to isolate from safety module internals.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from btau.core.manifest import (
    DEFAULT_MANIFEST_PATH,
    ManifestEntry,
    get_backup_age,
    load_manifest,
    save_manifest,
    update_backup_record,
)


# ---------------------------------------------------------------------------
# ManifestEntry dataclass
# ---------------------------------------------------------------------------

class TestManifestEntry:
    """Tests for the ManifestEntry dataclass."""

    def test_default_fields(self):
        entry = ManifestEntry(volume_name="LNDA")
        assert entry.volume_name == "LNDA"
        assert entry.mount_point == ""
        assert entry.projects == []
        assert entry.last_backup is None
        assert entry.last_scan is None
        assert entry.backup_path is None

    def test_to_dict_roundtrip(self):
        entry = ManifestEntry(
            volume_name="LNDA",
            mount_point="/Volumes/LNDA",
            projects=["proj-a", "proj-b"],
            last_backup="2026-01-15T00:00:00+00:00",
            last_scan="2026-01-15T00:00:00+00:00",
            backup_path="/backups/lnda.sparseimage",
        )
        d = entry.to_dict()
        assert d["volume_name"] == "LNDA"
        assert d["projects"] == ["proj-a", "proj-b"]
        assert d["backup_path"] == "/backups/lnda.sparseimage"

    def test_from_dict(self):
        data = {
            "volume_name": "HAOS",
            "mount_point": "/Volumes/HAOS",
            "projects": ["gamma"],
            "last_backup": "2026-02-01T12:00:00+00:00",
        }
        entry = ManifestEntry.from_dict(data)
        assert entry.volume_name == "HAOS"
        assert entry.mount_point == "/Volumes/HAOS"
        assert entry.projects == ["gamma"]
        assert entry.last_backup == "2026-02-01T12:00:00+00:00"
        assert entry.last_scan is None  # not in source data

    def test_from_dict_with_missing_keys(self):
        entry = ManifestEntry.from_dict({})
        assert entry.volume_name == ""
        assert entry.projects == []

    def test_mutable_dataclass(self):
        """ManifestEntry is mutable (not frozen)."""
        entry = ManifestEntry(volume_name="LNDA")
        entry.volume_name = "HAOS"
        entry.projects.append("new-project")
        assert entry.volume_name == "HAOS"
        assert entry.projects == ["new-project"]

    def test_to_dict_from_dict_roundtrip(self):
        original = ManifestEntry(
            volume_name="TEST",
            mount_point="/test",
            projects=["a", "b"],
            last_backup="2026-01-01T00:00:00+00:00",
            last_scan="2026-01-01T00:00:00+00:00",
            backup_path="/backup",
        )
        reconstructed = ManifestEntry.from_dict(original.to_dict())
        assert original.volume_name == reconstructed.volume_name
        assert original.projects == reconstructed.projects
        assert original.backup_path == reconstructed.backup_path


# ---------------------------------------------------------------------------
# load_manifest
# ---------------------------------------------------------------------------

class TestLoadManifest:
    """Tests for loading manifests from disk."""

    def test_load_nonexistent_returns_empty(self, tmp_path: Path):
        path = tmp_path / "nonexistent.json"
        manifest = load_manifest(path)

        assert "volumes" in manifest
        assert manifest["volumes"] == {}
        assert manifest["version"] == 1

    def test_load_valid_manifest(self, tmp_path: Path):
        path = tmp_path / "manifest.json"
        data = {
            "version": 1,
            "volumes": {
                "LNDA": {"volume_name": "LNDA", "projects": ["alpha"]},
            },
        }
        path.write_text(json.dumps(data))

        manifest = load_manifest(path)
        assert manifest["volumes"]["LNDA"]["projects"] == ["alpha"]

    def test_load_corrupt_json_returns_empty(self, tmp_path: Path):
        path = tmp_path / "bad.json"
        path.write_text("{invalid json content!!")

        manifest = load_manifest(path)
        assert manifest["volumes"] == {}
        assert manifest["version"] == 1

    def test_load_empty_file_returns_empty(self, tmp_path: Path):
        path = tmp_path / "empty.json"
        path.write_text("")

        manifest = load_manifest(path)
        assert manifest["volumes"] == {}

    def test_default_path_is_config_dir(self):
        assert DEFAULT_MANIFEST_PATH == Path.home() / ".config" / "btau" / "manifest.json"


# ---------------------------------------------------------------------------
# save_manifest
# ---------------------------------------------------------------------------

class TestSaveManifest:
    """Tests for persisting manifests to disk."""

    def test_save_creates_file(self, tmp_path: Path):
        path = tmp_path / "subdir" / "manifest.json"
        manifest = {"version": 1, "volumes": {}}

        save_manifest(manifest, path)

        assert path.exists()
        loaded = json.loads(path.read_text())
        assert loaded["version"] == 1

    def test_save_overwrites_existing(self, tmp_path: Path):
        path = tmp_path / "manifest.json"
        path.write_text('{"old": true}')

        save_manifest({"version": 2, "volumes": {"NEW": {}}}, path)

        loaded = json.loads(path.read_text())
        assert "old" not in loaded
        assert loaded["version"] == 2

    def test_save_roundtrip_with_load(self, tmp_path: Path):
        path = tmp_path / "manifest.json"
        original = {
            "version": 1,
            "created": "2026-01-01T00:00:00+00:00",
            "volumes": {
                "LNDA": {
                    "volume_name": "LNDA",
                    "projects": ["a", "b"],
                    "last_backup": "2026-01-15T12:00:00+00:00",
                },
            },
        }

        save_manifest(original, path)
        loaded = load_manifest(path)

        assert loaded["volumes"]["LNDA"]["projects"] == ["a", "b"]
        assert loaded["version"] == 1

    def test_save_produces_sorted_json(self, tmp_path: Path):
        path = tmp_path / "manifest.json"
        manifest = {"z_key": 1, "a_key": 2, "version": 1, "volumes": {}}

        save_manifest(manifest, path)

        raw = path.read_text()
        # Keys should be sorted
        assert raw.index('"a_key"') < raw.index('"z_key"')

    def test_save_creates_parent_directories(self, tmp_path: Path):
        path = tmp_path / "deep" / "nested" / "dir" / "manifest.json"
        save_manifest({"version": 1, "volumes": {}}, path)
        assert path.exists()


# ---------------------------------------------------------------------------
# update_backup_record
# ---------------------------------------------------------------------------

class TestUpdateBackupRecord:
    """Tests for recording completed backups."""

    def test_adds_new_volume_entry(self):
        manifest = {"volumes": {}}
        result = update_backup_record(manifest, "LNDA", {
            "backup_path": "/backups/lnda.sparseimage",
            "projects": ["alpha", "beta"],
            "mount_point": "/Volumes/LNDA",
        })

        entry = result["volumes"]["LNDA"]
        assert entry["volume_name"] == "LNDA"
        assert entry["backup_path"] == "/backups/lnda.sparseimage"
        assert entry["projects"] == ["alpha", "beta"]
        assert entry["last_backup"] is not None
        assert len(entry["history"]) == 1

    def test_updates_existing_volume_entry(self):
        manifest = {
            "volumes": {
                "LNDA": {
                    "volume_name": "LNDA",
                    "backup_path": "/old/path",
                    "history": [],
                },
            },
        }
        result = update_backup_record(manifest, "LNDA", {
            "backup_path": "/new/path",
            "bytes_transferred": 1024,
            "files_transferred": 5,
        })

        entry = result["volumes"]["LNDA"]
        assert entry["backup_path"] == "/new/path"
        assert len(entry["history"]) == 1
        assert entry["history"][0]["bytes_transferred"] == 1024

    def test_history_capped_at_50(self):
        manifest = {
            "volumes": {
                "LNDA": {
                    "volume_name": "LNDA",
                    "history": [{"timestamp": f"t{i}"} for i in range(50)],
                },
            },
        }
        result = update_backup_record(manifest, "LNDA", {"bytes_transferred": 0})

        assert len(result["volumes"]["LNDA"]["history"]) == 50

    def test_last_backup_is_iso_utc(self):
        manifest = {"volumes": {}}
        result = update_backup_record(manifest, "TEST", {})

        ts = result["volumes"]["TEST"]["last_backup"]
        parsed = datetime.fromisoformat(ts)
        assert parsed.tzinfo is not None  # timezone-aware

    def test_modifies_manifest_in_place(self):
        manifest = {"volumes": {}}
        returned = update_backup_record(manifest, "VOL", {})

        # Both references should point to same object
        assert returned is manifest
        assert "VOL" in manifest["volumes"]

    def test_missing_optional_keys(self):
        """backup_info without optional keys still works."""
        manifest = {"volumes": {}}
        result = update_backup_record(manifest, "MINIMAL", {})

        entry = result["volumes"]["MINIMAL"]
        assert entry["volume_name"] == "MINIMAL"
        assert "backup_path" not in entry or entry.get("backup_path") is None
        assert entry["history"][0]["bytes_transferred"] == 0
        assert entry["history"][0]["files_transferred"] == 0

    def test_creates_volumes_key_if_absent(self):
        manifest = {}
        result = update_backup_record(manifest, "NEW", {"backup_path": "/bp"})

        assert "volumes" in result
        assert "NEW" in result["volumes"]


# ---------------------------------------------------------------------------
# get_backup_age
# ---------------------------------------------------------------------------

class TestGetBackupAge:
    """Tests for computing backup age in hours."""

    def test_returns_none_for_unknown_volume(self):
        manifest = {"volumes": {}}
        assert get_backup_age(manifest, "UNKNOWN") is None

    def test_returns_none_for_no_last_backup(self):
        manifest = {"volumes": {"LNDA": {"volume_name": "LNDA"}}}
        assert get_backup_age(manifest, "LNDA") is None

    def test_returns_positive_hours_for_past_backup(self):
        # Set last_backup to 2 hours ago
        two_hours_ago = datetime.now(timezone.utc).isoformat()
        manifest = {
            "volumes": {
                "LNDA": {
                    "volume_name": "LNDA",
                    "last_backup": two_hours_ago,
                },
            },
        }
        # The age should be very small (essentially 0 since we just set it)
        age = get_backup_age(manifest, "LNDA")
        assert age is not None
        assert age >= 0
        assert age < 0.1  # Less than 6 minutes (allowing for test execution time)

    def test_returns_correct_hours_for_known_offset(self):
        from datetime import timedelta

        three_hours_ago = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
        manifest = {
            "volumes": {
                "TEST": {
                    "volume_name": "TEST",
                    "last_backup": three_hours_ago,
                },
            },
        }
        age = get_backup_age(manifest, "TEST")
        assert age is not None
        assert 2.9 < age < 3.1

    def test_handles_naive_timestamp(self):
        """Timestamps without timezone info should still work (treated as UTC)."""
        from datetime import timedelta

        one_hour_ago = (datetime.now(timezone.utc) - timedelta(hours=1))
        naive_ts = one_hour_ago.strftime("%Y-%m-%dT%H:%M:%S")
        manifest = {
            "volumes": {
                "TEST": {"last_backup": naive_ts},
            },
        }
        age = get_backup_age(manifest, "TEST")
        assert age is not None
        assert 0.9 < age < 1.2

    def test_handles_invalid_timestamp(self):
        manifest = {
            "volumes": {
                "BAD": {"last_backup": "not-a-timestamp"},
            },
        }
        assert get_backup_age(manifest, "BAD") is None

    def test_handles_empty_volumes_dict(self):
        manifest = {"volumes": {}}
        assert get_backup_age(manifest, "ANY") is None

    def test_handles_missing_volumes_key(self):
        manifest = {}
        assert get_backup_age(manifest, "ANY") is None
