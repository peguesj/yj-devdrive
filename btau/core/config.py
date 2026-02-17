"""Persistent YAML configuration for BTAU/DevDrive.

Stores mounting modes, auto-move rules, and app preferences at
``~/.config/btau/config.yaml``.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

from btau.core.safety import atomic_write

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "btau" / "config.yaml"

_DEFAULTS: dict[str, Any] = {
    "mount_mode": "sparse_to_local",
    "developer_dir": str(Path.home() / "Developer"),
    "sparse_mount": "/Volumes/900DEVELOPER",
    "default_volume": None,
    "auto_move": {
        "enabled": False,
        "size_threshold_gb": 5.0,
        "age_threshold_days": 30,
        "disk_pressure_threshold_gb": 10.0,
        "target_headroom_gb": 25.0,
        "anti_thrash_hours": 24,
        "rules": [],
    },
    "app": {
        "menubar_extra": True,
        "open_at_login": False,
        "finder_services": True,
        "theme": "system",
        "icon_style": "color",
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge *override* into a copy of *base*."""
    result = dict(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def defaults() -> dict[str, Any]:
    """Return a deep copy of the default configuration."""
    import copy
    return copy.deepcopy(_DEFAULTS)


def load_config(path: Path | None = None) -> dict[str, Any]:
    """Load config from disk, merging with defaults for missing keys."""
    path = path or DEFAULT_CONFIG_PATH
    if not path.exists():
        return defaults()
    try:
        with open(path) as f:
            data = yaml.safe_load(f) or {}
        return _deep_merge(defaults(), data)
    except (yaml.YAMLError, OSError) as exc:
        logger.warning("Failed to load config from %s: %s", path, exc)
        return defaults()


def save_config(config: dict[str, Any], path: Path | None = None) -> None:
    """Atomically write config to disk as YAML."""
    path = path or DEFAULT_CONFIG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    content = yaml.dump(config, default_flow_style=False, sort_keys=False)
    atomic_write(path, content)
    logger.info("Config saved to %s", path)


def get_config(key: str, config: dict[str, Any] | None = None, path: Path | None = None) -> Any:
    """Get a config value using dot-path notation (e.g. ``'auto_move.enabled'``)."""
    if config is None:
        config = load_config(path)
    parts = key.split(".")
    current: Any = config
    for part in parts:
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            raise KeyError(f"Config key not found: {key}")
    return current


def set_config(key: str, value: Any, path: Path | None = None) -> dict[str, Any]:
    """Set a config value using dot-path notation and save to disk.

    Returns the updated full config.
    """
    config = load_config(path)
    parts = key.split(".")
    current = config
    for part in parts[:-1]:
        if part not in current or not isinstance(current[part], dict):
            current[part] = {}
        current = current[part]
    current[parts[-1]] = _coerce_value(value)
    save_config(config, path)
    return config


def _coerce_value(value: Any) -> Any:
    """Coerce string values from CLI to appropriate Python types."""
    if not isinstance(value, str):
        return value
    low = value.lower()
    if low in ("true", "yes", "on"):
        return True
    if low in ("false", "no", "off"):
        return False
    if low == "none" or low == "null":
        return None
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        pass
    return value


def reset_config(path: Path | None = None) -> dict[str, Any]:
    """Reset config to defaults and save."""
    config = defaults()
    save_config(config, path)
    return config
