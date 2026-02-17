"""Tests for btau.core.sparse -- sparseimage management with mocked hdiutil.

All hdiutil subprocess calls are mocked so tests run anywhere.
"""

from __future__ import annotations

import plistlib
import subprocess
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, call, patch

import pytest

from btau.core.sparse import (
    attach,
    compact,
    create_sparse,
    detach,
    get_info,
    is_mounted,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_attach_plist(mount_point: str) -> bytes:
    """Build hdiutil attach -plist output."""
    return plistlib.dumps({
        "system-entities": [
            {"mount-point": mount_point},
        ],
    })


def _make_info_plist_images(images: list[dict[str, Any]]) -> bytes:
    """Build hdiutil info -plist output with image entries."""
    return plistlib.dumps({"images": images})


def _make_imageinfo_plist(fmt: str = "UDSP") -> bytes:
    """Build hdiutil imageinfo -plist output."""
    return plistlib.dumps({
        "Format": fmt,
        "Properties": {"Software License Agreement": "900DEVELOPER"},
    })


def _completed(stdout: bytes = b"", returncode: int = 0) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(
        args=["hdiutil"],
        returncode=returncode,
        stdout=stdout,
        stderr=b"",
    )


# ---------------------------------------------------------------------------
# create_sparse
# ---------------------------------------------------------------------------

class TestCreateSparse:
    """Tests for sparseimage creation."""

    @patch("btau.core.sparse._run_hdiutil")
    def test_creates_with_default_params(self, mock_hdiutil, tmp_path: Path):
        image_path = tmp_path / "test.sparseimage"
        # hdiutil create doesn't return useful stdout for us
        mock_hdiutil.return_value = _completed()
        # Simulate that hdiutil created the file
        image_path.write_bytes(b"fake image data")

        result = create_sparse(image_path)

        mock_hdiutil.assert_called_once()
        args = mock_hdiutil.call_args[0][0]
        assert args[0] == "create"
        assert "-size" in args
        assert "10m" in args
        assert "-type" in args
        assert "SPARSE" in args
        assert "-fs" in args
        assert "APFS" in args
        assert "-volname" in args
        assert "900DEVELOPER" in args
        assert result == image_path

    @patch("btau.core.sparse._run_hdiutil")
    def test_custom_size_and_params(self, mock_hdiutil, tmp_path: Path):
        image_path = tmp_path / "custom.sparseimage"
        mock_hdiutil.return_value = _completed()
        image_path.write_bytes(b"fake")

        create_sparse(image_path, size_mb=500, volume_name="BACKUP", fs_type="HFS+")

        args = mock_hdiutil.call_args[0][0]
        assert "500m" in args
        assert "BACKUP" in args
        assert "HFS+" in args

    @patch("btau.core.sparse._run_hdiutil")
    def test_appends_sparseimage_suffix(self, mock_hdiutil, tmp_path: Path):
        image_path = tmp_path / "nosuffix"
        expected_path = tmp_path / "nosuffix.sparseimage"
        mock_hdiutil.return_value = _completed()
        expected_path.write_bytes(b"fake")

        result = create_sparse(image_path)

        assert result.suffix == ".sparseimage"

    @patch("btau.core.sparse._run_hdiutil")
    def test_creates_parent_directories(self, mock_hdiutil, tmp_path: Path):
        image_path = tmp_path / "deep" / "nested" / "image.sparseimage"
        mock_hdiutil.return_value = _completed()
        image_path.parent.mkdir(parents=True, exist_ok=True)
        image_path.write_bytes(b"fake")

        create_sparse(image_path)

        assert image_path.parent.exists()

    @patch("btau.core.sparse._run_hdiutil")
    def test_raises_on_hdiutil_failure(self, mock_hdiutil, tmp_path: Path):
        mock_hdiutil.side_effect = subprocess.CalledProcessError(
            1, "hdiutil", stderr=b"disk full"
        )

        with pytest.raises(subprocess.CalledProcessError):
            create_sparse(tmp_path / "fail.sparseimage")


# ---------------------------------------------------------------------------
# attach
# ---------------------------------------------------------------------------

class TestAttach:
    """Tests for mounting sparseimages."""

    @patch("btau.core.sparse._run_hdiutil")
    def test_returns_mount_point(self, mock_hdiutil, tmp_path: Path):
        image_path = tmp_path / "test.sparseimage"
        mock_hdiutil.return_value = _completed(
            stdout=_make_attach_plist("/Volumes/900DEVELOPER")
        )

        mount = attach(image_path)

        assert mount == "/Volumes/900DEVELOPER"

    @patch("btau.core.sparse._run_hdiutil")
    def test_passes_correct_flags(self, mock_hdiutil, tmp_path: Path):
        image_path = tmp_path / "test.sparseimage"
        mock_hdiutil.return_value = _completed(
            stdout=_make_attach_plist("/Volumes/Test")
        )

        attach(image_path)

        args = mock_hdiutil.call_args[0][0]
        assert args[0] == "attach"
        assert "-plist" in args
        assert "-nobrowse" in args
        assert str(image_path) in args

    @patch("btau.core.sparse._run_hdiutil")
    def test_raises_on_no_mount_point(self, mock_hdiutil, tmp_path: Path):
        image_path = tmp_path / "test.sparseimage"
        # Return plist with no mount-point in entities
        mock_hdiutil.return_value = _completed(
            stdout=plistlib.dumps({"system-entities": [{"dev-entry": "/dev/disk9"}]})
        )

        with pytest.raises(RuntimeError, match="no mount-point found"):
            attach(image_path)

    @patch("btau.core.sparse._run_hdiutil")
    def test_raises_on_empty_entities(self, mock_hdiutil, tmp_path: Path):
        image_path = tmp_path / "test.sparseimage"
        mock_hdiutil.return_value = _completed(
            stdout=plistlib.dumps({"system-entities": []})
        )

        with pytest.raises(RuntimeError):
            attach(image_path)

    @patch("btau.core.sparse._run_hdiutil")
    def test_raises_on_hdiutil_failure(self, mock_hdiutil, tmp_path: Path):
        mock_hdiutil.side_effect = subprocess.CalledProcessError(
            1, "hdiutil", stderr=b"image not found"
        )

        with pytest.raises(subprocess.CalledProcessError):
            attach(tmp_path / "missing.sparseimage")


# ---------------------------------------------------------------------------
# detach
# ---------------------------------------------------------------------------

class TestDetach:
    """Tests for unmounting sparseimages."""

    @patch("btau.core.sparse._run_hdiutil")
    def test_returns_true_on_success(self, mock_hdiutil):
        mock_hdiutil.return_value = _completed()

        assert detach("/Volumes/900DEVELOPER") is True

    @patch("btau.core.sparse._run_hdiutil")
    def test_force_detach_on_first_failure(self, mock_hdiutil):
        """Falls back to force detach when normal detach fails."""
        mock_hdiutil.side_effect = [
            subprocess.CalledProcessError(1, "hdiutil", stderr=b"busy"),
            _completed(),  # force detach succeeds
        ]

        assert detach("/Volumes/Busy") is True
        assert mock_hdiutil.call_count == 2
        # Second call should include -force
        second_args = mock_hdiutil.call_args_list[1][0][0]
        assert "-force" in second_args

    @patch("btau.core.sparse._run_hdiutil")
    def test_returns_false_when_both_fail(self, mock_hdiutil):
        mock_hdiutil.side_effect = [
            subprocess.CalledProcessError(1, "hdiutil", stderr=b"busy"),
            subprocess.CalledProcessError(1, "hdiutil", stderr=b"still busy"),
        ]

        assert detach("/Volumes/Stuck") is False

    @patch("btau.core.sparse._run_hdiutil")
    def test_passes_mount_point_to_hdiutil(self, mock_hdiutil):
        mock_hdiutil.return_value = _completed()

        detach("/Volumes/TestVol")

        args = mock_hdiutil.call_args[0][0]
        assert args[0] == "detach"
        assert "/Volumes/TestVol" in args


# ---------------------------------------------------------------------------
# compact
# ---------------------------------------------------------------------------

class TestCompact:
    """Tests for sparseimage compaction."""

    @patch("btau.core.sparse.is_mounted", return_value=False)
    @patch("btau.core.sparse._run_hdiutil")
    def test_compact_success(self, mock_hdiutil, mock_mounted, tmp_path: Path):
        image = tmp_path / "test.sparseimage"
        mock_hdiutil.return_value = _completed()

        assert compact(image) is True
        args = mock_hdiutil.call_args[0][0]
        assert args[0] == "compact"

    @patch("btau.core.sparse.is_mounted", return_value=True)
    def test_refuses_if_mounted(self, mock_mounted, tmp_path: Path):
        image = tmp_path / "test.sparseimage"

        assert compact(image) is False

    @patch("btau.core.sparse.is_mounted", return_value=False)
    @patch("btau.core.sparse._run_hdiutil")
    def test_returns_false_on_failure(self, mock_hdiutil, mock_mounted, tmp_path: Path):
        mock_hdiutil.side_effect = subprocess.CalledProcessError(
            1, "hdiutil", stderr=b"error"
        )

        assert compact(tmp_path / "bad.sparseimage") is False


# ---------------------------------------------------------------------------
# get_info
# ---------------------------------------------------------------------------

class TestGetInfo:
    """Tests for sparseimage metadata retrieval."""

    @patch("btau.core.sparse._find_mount", return_value=(True, "/Volumes/900DEVELOPER"))
    @patch("btau.core.sparse._run_hdiutil")
    def test_returns_info_dict(self, mock_hdiutil, mock_mount, tmp_path: Path):
        image = tmp_path / "test.sparseimage"
        image.write_bytes(b"x" * 4096)
        mock_hdiutil.return_value = _completed(stdout=_make_imageinfo_plist("UDSP"))

        info = get_info(image)

        assert info["path"] == str(image)
        assert info["size_bytes"] == 4096
        assert info["mounted"] is True
        assert info["mount_point"] == "/Volumes/900DEVELOPER"
        assert info["format"] == "UDSP"

    @patch("btau.core.sparse._find_mount", return_value=(False, None))
    @patch("btau.core.sparse._run_hdiutil")
    def test_unmounted_image(self, mock_hdiutil, mock_mount, tmp_path: Path):
        image = tmp_path / "unmounted.sparseimage"
        image.write_bytes(b"x" * 1024)
        mock_hdiutil.return_value = _completed(stdout=_make_imageinfo_plist())

        info = get_info(image)

        assert info["mounted"] is False
        assert info["mount_point"] is None


# ---------------------------------------------------------------------------
# is_mounted
# ---------------------------------------------------------------------------

class TestIsMounted:
    """Tests for mount-status checking."""

    @patch("btau.core.sparse._run_hdiutil")
    def test_mounted_image_returns_true(self, mock_hdiutil, tmp_path: Path):
        image = tmp_path / "test.sparseimage"
        image.write_bytes(b"fake")

        # hdiutil info returns plist listing mounted images
        info_plist = _make_info_plist_images([
            {
                "image-path": str(image),
                "system-entities": [{"mount-point": "/Volumes/Test"}],
            },
        ])
        mock_hdiutil.return_value = _completed(stdout=info_plist)

        assert is_mounted(image) is True

    @patch("btau.core.sparse._run_hdiutil")
    def test_unmounted_image_returns_false(self, mock_hdiutil, tmp_path: Path):
        image = tmp_path / "test.sparseimage"
        image.write_bytes(b"fake")

        info_plist = _make_info_plist_images([
            {
                "image-path": "/some/other/image.sparseimage",
                "system-entities": [{"mount-point": "/Volumes/Other"}],
            },
        ])
        mock_hdiutil.return_value = _completed(stdout=info_plist)

        assert is_mounted(image) is False

    @patch("btau.core.sparse._run_hdiutil")
    def test_empty_images_list(self, mock_hdiutil, tmp_path: Path):
        image = tmp_path / "test.sparseimage"
        image.write_bytes(b"fake")

        mock_hdiutil.return_value = _completed(
            stdout=plistlib.dumps({"images": []})
        )

        assert is_mounted(image) is False

    @patch("btau.core.sparse._run_hdiutil")
    def test_hdiutil_failure_returns_false(self, mock_hdiutil, tmp_path: Path):
        image = tmp_path / "test.sparseimage"
        image.write_bytes(b"fake")

        mock_hdiutil.side_effect = subprocess.CalledProcessError(
            1, "hdiutil", stderr=b"error"
        )

        assert is_mounted(image) is False

    @patch("btau.core.sparse._run_hdiutil")
    def test_no_mount_point_in_entities(self, mock_hdiutil, tmp_path: Path):
        image = tmp_path / "test.sparseimage"
        image.write_bytes(b"fake")

        info_plist = _make_info_plist_images([
            {
                "image-path": str(image),
                "system-entities": [{"dev-entry": "/dev/disk9"}],
            },
        ])
        mock_hdiutil.return_value = _completed(stdout=info_plist)

        assert is_mounted(image) is False


# ---------------------------------------------------------------------------
# _run_hdiutil error handling
# ---------------------------------------------------------------------------

class TestRunHdiutil:
    """Tests for the subprocess wrapper itself."""

    @patch("subprocess.run")
    def test_filenotfound_propagated(self, mock_run):
        from btau.core.sparse import _run_hdiutil

        mock_run.side_effect = FileNotFoundError("hdiutil not found")

        with pytest.raises(FileNotFoundError):
            _run_hdiutil(["info"])

    @patch("subprocess.run")
    def test_calledprocesserror_propagated(self, mock_run):
        from btau.core.sparse import _run_hdiutil

        mock_run.side_effect = subprocess.CalledProcessError(
            1, "hdiutil", stderr=b"bad"
        )

        with pytest.raises(subprocess.CalledProcessError):
            _run_hdiutil(["create", "/fail"])

    @patch("subprocess.run")
    def test_timeout_passed_to_subprocess(self, mock_run):
        from btau.core.sparse import _run_hdiutil

        mock_run.return_value = _completed()

        _run_hdiutil(["info"], timeout=60)

        _, kwargs = mock_run.call_args
        assert kwargs["timeout"] == 60
