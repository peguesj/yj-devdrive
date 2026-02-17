"""Tests for btau.core.config."""

import pytest
from pathlib import Path

from btau.core.config import (
    _coerce_value,
    _deep_merge,
    defaults,
    get_config,
    load_config,
    reset_config,
    save_config,
    set_config,
)


class TestDefaults:
    def test_returns_dict(self) -> None:
        d = defaults()
        assert isinstance(d, dict)

    def test_mount_mode_default(self) -> None:
        assert defaults()["mount_mode"] == "sparse_to_local"

    def test_auto_move_defaults(self) -> None:
        am = defaults()["auto_move"]
        assert am["enabled"] is False
        assert am["size_threshold_gb"] == 5.0
        assert am["anti_thrash_hours"] == 24

    def test_app_defaults(self) -> None:
        app = defaults()["app"]
        assert app["menubar_extra"] is True
        assert app["open_at_login"] is False
        assert app["theme"] == "system"

    def test_returns_deep_copy(self) -> None:
        d1 = defaults()
        d2 = defaults()
        d1["mount_mode"] = "changed"
        assert d2["mount_mode"] == "sparse_to_local"


class TestDeepMerge:
    def test_flat_merge(self) -> None:
        result = _deep_merge({"a": 1}, {"b": 2})
        assert result == {"a": 1, "b": 2}

    def test_override(self) -> None:
        result = _deep_merge({"a": 1}, {"a": 2})
        assert result == {"a": 2}

    def test_nested_merge(self) -> None:
        result = _deep_merge(
            {"x": {"a": 1, "b": 2}},
            {"x": {"b": 3, "c": 4}},
        )
        assert result == {"x": {"a": 1, "b": 3, "c": 4}}


class TestCoerceValue:
    def test_bool_true(self) -> None:
        for v in ("true", "True", "yes", "on"):
            assert _coerce_value(v) is True

    def test_bool_false(self) -> None:
        for v in ("false", "False", "no", "off"):
            assert _coerce_value(v) is False

    def test_none(self) -> None:
        assert _coerce_value("none") is None
        assert _coerce_value("null") is None

    def test_int(self) -> None:
        assert _coerce_value("42") == 42

    def test_float(self) -> None:
        assert _coerce_value("3.14") == 3.14

    def test_string(self) -> None:
        assert _coerce_value("hello") == "hello"

    def test_passthrough_non_string(self) -> None:
        assert _coerce_value(42) == 42
        assert _coerce_value([1, 2]) == [1, 2]


class TestLoadSave:
    def test_load_missing_returns_defaults(self, tmp_path: Path) -> None:
        cfg = load_config(tmp_path / "nonexistent.yaml")
        assert cfg == defaults()

    def test_save_and_load_roundtrip(self, tmp_path: Path) -> None:
        path = tmp_path / "config.yaml"
        cfg = defaults()
        cfg["mount_mode"] = "local_to_sparse"
        save_config(cfg, path)
        loaded = load_config(path)
        assert loaded["mount_mode"] == "local_to_sparse"

    def test_partial_file_merged_with_defaults(self, tmp_path: Path) -> None:
        path = tmp_path / "config.yaml"
        path.write_text("mount_mode: local_to_sparse\n")
        loaded = load_config(path)
        assert loaded["mount_mode"] == "local_to_sparse"
        # Defaults for missing keys.
        assert loaded["auto_move"]["enabled"] is False


class TestGetSet:
    def test_get_top_level(self, tmp_path: Path) -> None:
        path = tmp_path / "config.yaml"
        save_config(defaults(), path)
        assert get_config("mount_mode", path=path) == "sparse_to_local"

    def test_get_nested(self, tmp_path: Path) -> None:
        path = tmp_path / "config.yaml"
        save_config(defaults(), path)
        assert get_config("auto_move.enabled", path=path) is False

    def test_get_missing_key_raises(self) -> None:
        with pytest.raises(KeyError):
            get_config("nonexistent.key", config=defaults())

    def test_set_top_level(self, tmp_path: Path) -> None:
        path = tmp_path / "config.yaml"
        save_config(defaults(), path)
        set_config("mount_mode", "local_to_sparse", path=path)
        assert get_config("mount_mode", path=path) == "local_to_sparse"

    def test_set_nested(self, tmp_path: Path) -> None:
        path = tmp_path / "config.yaml"
        save_config(defaults(), path)
        set_config("auto_move.size_threshold_gb", "10.0", path=path)
        assert get_config("auto_move.size_threshold_gb", path=path) == 10.0


class TestReset:
    def test_reset_restores_defaults(self, tmp_path: Path) -> None:
        path = tmp_path / "config.yaml"
        set_config("mount_mode", "local_to_sparse", path=path)
        reset_config(path)
        assert get_config("mount_mode", path=path) == "sparse_to_local"
