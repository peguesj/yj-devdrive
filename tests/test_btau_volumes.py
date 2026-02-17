"""Tests for btau.core.volumes -- volume discovery with mocked diskutil.

Every subprocess call to diskutil is mocked so tests run without
external drives or macOS-specific tooling.
"""

from __future__ import annotations

import plistlib
import subprocess
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from btau.core.volumes import (
    KNOWN_VOLUMES,
    _SYSTEM_MOUNT_PREFIXES,
    _SYSTEM_VOLUME_NAMES,
    _parse_volume_plist,
    find_devdrive_volumes,
    get_volume_info,
    is_system_volume,
    list_volumes,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_info_plist(
    name: str,
    mount_point: str,
    total_bytes: int = 100_000_000_000,
    free_bytes: int = 50_000_000_000,
    fs_type: str = "apfs",
) -> bytes:
    return plistlib.dumps({
        "VolumeName": name,
        "MountPoint": mount_point,
        "TotalSize": total_bytes,
        "FreeSpace": free_bytes,
        "FilesystemType": fs_type,
    })


def _make_list_plist(device_ids: list[tuple[str, list[str]]]) -> bytes:
    """Build diskutil list -plist bytes.

    device_ids: [(parent_id, [child_id, ...])]
    """
    partitions = []
    for parent, children in device_ids:
        entry: dict[str, Any] = {"DeviceIdentifier": parent}
        apfs_vols = [{"DeviceIdentifier": cid} for cid in children]
        entry["APFSVolumes"] = apfs_vols
        partitions.append(entry)
    return plistlib.dumps({"AllDisksAndPartitions": partitions})


# ---------------------------------------------------------------------------
# _parse_volume_plist
# ---------------------------------------------------------------------------

class TestParseVolumePlist:
    """Tests for the raw plist-to-dict parser."""

    def test_parses_all_fields(self):
        plist = {
            "VolumeName": "LNDA",
            "MountPoint": "/Volumes/LNDA",
            "TotalSize": 292_000_000_000,
            "FreeSpace": 10_000_000_000,
            "FilesystemType": "apfs",
        }
        result = _parse_volume_plist(plist)

        assert result["name"] == "LNDA"
        assert result["mount_point"] == "/Volumes/LNDA"
        assert result["total_bytes"] == 292_000_000_000
        assert result["free_bytes"] == 10_000_000_000
        assert result["fs_type"] == "apfs"

    def test_fallback_keys(self):
        """MediaName and Size are used when VolumeName/TotalSize are absent."""
        plist = {
            "MediaName": "USB Disk",
            "MountPoint": "/Volumes/USB",
            "Size": 64_000_000_000,
            "APFSContainerFree": 32_000_000_000,
            "Type": "hfs",
        }
        result = _parse_volume_plist(plist)

        assert result["name"] == "USB Disk"
        assert result["total_bytes"] == 64_000_000_000
        assert result["free_bytes"] == 32_000_000_000
        assert result["fs_type"] == "hfs"

    def test_no_mount_point_sets_devdrive_false(self):
        plist = {"VolumeName": "Ghost", "MountPoint": ""}
        result = _parse_volume_plist(plist)

        assert result["has_devdrive"] is False
        assert result["devdrive_path"] is None
        assert result["projects"] == []

    def test_devdrive_detected_when_present(self, tmp_path: Path):
        """When a 900DEVELOPER/ dir exists, the parser picks it up."""
        mount = tmp_path / "TestVol"
        dev_dir = mount / "900DEVELOPER"
        dev_dir.mkdir(parents=True)
        (dev_dir / "my-project").mkdir()
        (dev_dir / ".hidden").mkdir()  # should be excluded

        plist = {"VolumeName": "TestVol", "MountPoint": str(mount)}
        result = _parse_volume_plist(plist)

        assert result["has_devdrive"] is True
        assert result["devdrive_path"] == str(dev_dir)
        assert result["projects"] == ["my-project"]

    def test_empty_plist_returns_defaults(self):
        result = _parse_volume_plist({})
        assert result["name"] == ""
        assert result["mount_point"] == ""
        assert result["total_bytes"] == 0
        assert result["free_bytes"] == 0
        assert result["has_devdrive"] is False


# ---------------------------------------------------------------------------
# is_system_volume
# ---------------------------------------------------------------------------

class TestIsSystemVolume:
    """Tests for system-volume detection logic."""

    @pytest.mark.parametrize("name", list(_SYSTEM_VOLUME_NAMES))
    def test_system_volume_names_detected(self, name: str):
        vol = {"name": name, "mount_point": "/some/path"}
        assert is_system_volume(vol) is True

    def test_root_mount_is_system(self):
        vol = {"name": "SomeVol", "mount_point": "/"}
        assert is_system_volume(vol) is True

    @pytest.mark.parametrize("prefix", list(_SYSTEM_MOUNT_PREFIXES))
    def test_system_mount_prefixes(self, prefix: str):
        vol = {"name": "SomeVol", "mount_point": f"{prefix}/something"}
        assert is_system_volume(vol) is True

    def test_external_volume_not_system(self):
        vol = {"name": "LNDA", "mount_point": "/Volumes/LNDA"}
        assert is_system_volume(vol) is False

    def test_empty_name_and_mount(self):
        vol = {"name": "", "mount_point": ""}
        assert is_system_volume(vol) is False

    def test_volumes_prefix_not_system(self):
        """A mount under /Volumes is external, not system."""
        vol = {"name": "HAOS", "mount_point": "/Volumes/HAOS"}
        assert is_system_volume(vol) is False


# ---------------------------------------------------------------------------
# list_volumes  (fully mocked subprocess)
# ---------------------------------------------------------------------------

class TestListVolumes:
    """Tests for list_volumes with mocked diskutil calls."""

    @patch("btau.core.volumes._run_diskutil")
    def test_returns_volumes_from_apfs_containers(self, mock_diskutil):
        list_plist = _make_list_plist([
            ("disk3", ["disk3s1", "disk3s2"]),
        ])
        info_1 = _make_info_plist("LNDA", "/Volumes/LNDA")
        info_2 = _make_info_plist("HAOS", "/Volumes/HAOS")

        mock_diskutil.side_effect = [list_plist, info_1, info_2]

        vols = list_volumes()
        assert len(vols) == 2
        assert vols[0]["name"] == "LNDA"
        assert vols[1]["name"] == "HAOS"

    @patch("btau.core.volumes._run_diskutil")
    def test_skips_volumes_with_no_mount(self, mock_diskutil):
        list_plist = _make_list_plist([("disk1", ["disk1s1"])])
        info_no_mount = _make_info_plist("Ghost", "")

        mock_diskutil.side_effect = [list_plist, info_no_mount]

        vols = list_volumes()
        assert len(vols) == 0

    @patch("btau.core.volumes._run_diskutil")
    def test_deduplicates_by_mount_point(self, mock_diskutil):
        """Two device IDs resolving to same mount point => one entry."""
        list_plist = _make_list_plist([
            ("disk1", ["disk1s1"]),
            ("disk2", ["disk2s1"]),
        ])
        same_info = _make_info_plist("LNDA", "/Volumes/LNDA")

        mock_diskutil.side_effect = [list_plist, same_info, same_info]

        vols = list_volumes()
        assert len(vols) == 1

    @patch("btau.core.volumes._run_diskutil")
    def test_handles_diskutil_error_on_individual_volume(self, mock_diskutil):
        """If info call fails for one volume, it's skipped."""
        list_plist = _make_list_plist([("disk1", ["disk1s1", "disk1s2"])])
        info_ok = _make_info_plist("HAOS", "/Volumes/HAOS")

        mock_diskutil.side_effect = [
            list_plist,
            subprocess.CalledProcessError(1, "diskutil", stderr=b"error"),
            info_ok,
        ]

        vols = list_volumes()
        assert len(vols) == 1
        assert vols[0]["name"] == "HAOS"

    @patch("btau.core.volumes._run_diskutil")
    def test_empty_disk_list(self, mock_diskutil):
        empty_plist = plistlib.dumps({"AllDisksAndPartitions": []})
        mock_diskutil.return_value = empty_plist

        vols = list_volumes()
        assert vols == []

    @patch("btau.core.volumes._run_diskutil")
    def test_partitions_and_apfs_both_enumerated(self, mock_diskutil):
        """Volumes from both Partitions and APFSVolumes are gathered."""
        data = {
            "AllDisksAndPartitions": [
                {
                    "DeviceIdentifier": "disk0",
                    "Partitions": [{"DeviceIdentifier": "disk0s1"}],
                    "APFSVolumes": [{"DeviceIdentifier": "disk0s5"}],
                },
            ],
        }
        list_plist = plistlib.dumps(data)
        info_partition = _make_info_plist("BootPart", "/Volumes/Boot")
        info_apfs = _make_info_plist("DataVol", "/Volumes/Data")

        mock_diskutil.side_effect = [list_plist, info_partition, info_apfs]

        vols = list_volumes()
        assert len(vols) == 2
        names = {v["name"] for v in vols}
        assert names == {"BootPart", "DataVol"}


# ---------------------------------------------------------------------------
# get_volume_info
# ---------------------------------------------------------------------------

class TestGetVolumeInfo:

    @patch("btau.core.volumes._run_diskutil")
    def test_returns_matching_volume(self, mock_diskutil):
        list_plist = _make_list_plist([("disk1", ["disk1s1"])])
        info = _make_info_plist("LNDA", "/Volumes/LNDA", total_bytes=292_000_000_000)

        mock_diskutil.side_effect = [list_plist, info]

        vol = get_volume_info("LNDA")
        assert vol["name"] == "LNDA"
        assert vol["total_bytes"] == 292_000_000_000

    @patch("btau.core.volumes._run_diskutil")
    def test_raises_on_missing_volume(self, mock_diskutil):
        list_plist = _make_list_plist([("disk1", ["disk1s1"])])
        info = _make_info_plist("HAOS", "/Volumes/HAOS")

        mock_diskutil.side_effect = [list_plist, info]

        with pytest.raises(ValueError, match="LNDA"):
            get_volume_info("LNDA")


# ---------------------------------------------------------------------------
# find_devdrive_volumes
# ---------------------------------------------------------------------------

class TestFindDevdriveVolumes:

    @patch("btau.core.volumes._run_diskutil")
    def test_filters_to_devdrive_only(self, mock_diskutil, tmp_path: Path):
        """Only volumes with 900DEVELOPER/ at root are returned."""
        # Create a real 900DEVELOPER dir for one volume
        vol_with = tmp_path / "VolWith"
        (vol_with / "900DEVELOPER").mkdir(parents=True)

        vol_without = tmp_path / "VolWithout"
        vol_without.mkdir()

        list_plist = _make_list_plist([("disk1", ["disk1s1", "disk1s2"])])
        info_with = _make_info_plist("WithDev", str(vol_with))
        info_without = _make_info_plist("NoDev", str(vol_without))

        mock_diskutil.side_effect = [list_plist, info_with, info_without]

        devdrive_vols = find_devdrive_volumes()
        assert len(devdrive_vols) == 1
        assert devdrive_vols[0]["name"] == "WithDev"
        assert devdrive_vols[0]["has_devdrive"] is True


# ---------------------------------------------------------------------------
# KNOWN_VOLUMES constant
# ---------------------------------------------------------------------------

class TestKnownVolumes:

    def test_expected_volumes_present(self):
        assert "LNDA" in KNOWN_VOLUMES
        assert "HAOS" in KNOWN_VOLUMES
        assert "PORTABLE OPS" in KNOWN_VOLUMES

    def test_each_has_expected_keys(self):
        for name, info in KNOWN_VOLUMES.items():
            assert "expected_total_gb" in info, f"{name} missing expected_total_gb"
            assert "expected_free_gb" in info, f"{name} missing expected_free_gb"
            assert "expected_projects" in info, f"{name} missing expected_projects"
