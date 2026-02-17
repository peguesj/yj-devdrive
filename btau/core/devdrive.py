"""Symlink-forest builder for the unified 900DEVELOPER mount.

The devdrive strategy:
    A small sparseimage is mounted at /Volumes/900DEVELOPER/ and populated
    with symlinks that point to the *real* project directories scattered
    across multiple physical volumes.  This gives a single, unified view
    of every project regardless of which drive it lives on.
"""

from __future__ import annotations

import logging
import os
from collections import defaultdict
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def build_forest(mount_point: Path, volumes: list[dict[str, Any]]) -> dict[str, Any]:
    """Create symlinks inside *mount_point* for every project across *volumes*.

    Parameters
    ----------
    mount_point:
        The root of the unified devdrive (e.g. ``/Volumes/900DEVELOPER``).
    volumes:
        List of volume dicts as returned by :func:`btau.core.volumes.list_volumes`.
        Each must contain ``name``, ``devdrive_path``, and ``projects``.

    Returns
    -------
    dict
        Summary with keys: ``created``, ``skipped``, ``conflicts``, ``errors``.
    """
    mount_point = Path(mount_point)
    if not mount_point.is_dir():
        raise FileNotFoundError(f"Mount point does not exist: {mount_point}")

    # Gather all (project_name, source_path, volume_name) tuples.
    all_projects = _collect_projects(volumes)
    resolved = resolve_conflicts(all_projects)

    created: list[str] = []
    skipped: list[str] = []
    errors: list[str] = []

    for proj in resolved:
        link_name = proj["link_name"]
        source = Path(proj["source_path"])
        link_path = mount_point / link_name

        if link_path.is_symlink() or link_path.exists():
            existing_target = link_path.resolve() if link_path.is_symlink() else None
            if existing_target == source.resolve():
                skipped.append(link_name)
                continue
            # Remove stale symlink
            try:
                link_path.unlink()
            except OSError as exc:
                errors.append(f"Cannot remove stale link {link_name}: {exc}")
                continue

        try:
            link_path.symlink_to(source)
            created.append(link_name)
            logger.info("Linked %s -> %s", link_name, source)
        except OSError as exc:
            errors.append(f"Failed to create {link_name}: {exc}")

    return {
        "created": created,
        "skipped": skipped,
        "conflicts": [p for p in resolved if p.get("conflict")],
        "errors": errors,
    }


def _collect_projects(volumes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build a flat list of project entries from volume dicts."""
    projects: list[dict[str, Any]] = []
    for vol in volumes:
        ddpath = vol.get("devdrive_path")
        if not ddpath:
            continue
        vol_name = vol["name"]
        for proj_name in vol.get("projects", []):
            projects.append({
                "name": proj_name,
                "volume": vol_name,
                "source_path": str(Path(ddpath) / proj_name),
            })
    return projects


def resolve_conflicts(projects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Handle duplicate project names across volumes.

    If a project name appears on more than one volume, each instance gets
    a ``project@volume`` link name.  Unique names keep their original name.

    Each returned dict gains ``link_name`` and ``conflict`` (bool) keys.
    """
    name_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for proj in projects:
        name_map[proj["name"]].append(proj)

    resolved: list[dict[str, Any]] = []
    for name, entries in name_map.items():
        if len(entries) == 1:
            entry = dict(entries[0])
            entry["link_name"] = name
            entry["conflict"] = False
            resolved.append(entry)
        else:
            for entry in entries:
                tagged = dict(entry)
                tagged["link_name"] = f"{name}@{entry['volume']}"
                tagged["conflict"] = True
                resolved.append(tagged)

    return sorted(resolved, key=lambda p: p["link_name"])


def rebuild_forest(mount_point: Path) -> dict[str, Any]:
    """Remove dead symlinks in *mount_point* and rebuild from live volumes.

    This is a convenience wrapper that calls
    :func:`btau.core.volumes.find_devdrive_volumes` then :func:`build_forest`.
    """
    from btau.core.volumes import find_devdrive_volumes

    mount_point = Path(mount_point)

    # Prune broken symlinks first.
    pruned: list[str] = []
    if mount_point.is_dir():
        for entry in mount_point.iterdir():
            if entry.is_symlink() and not entry.exists():
                entry.unlink()
                pruned.append(entry.name)
                logger.info("Pruned broken symlink: %s", entry.name)

    volumes = find_devdrive_volumes()
    result = build_forest(mount_point, volumes)
    result["pruned"] = pruned
    return result


def check_forest_health(mount_point: Path) -> dict[str, Any]:
    """Audit the symlink forest for broken links or missing targets.

    Returns
    -------
    dict
        ``healthy`` (list[str]), ``broken`` (list[str]),
        ``not_symlink`` (list[str]), ``total`` (int).
    """
    mount_point = Path(mount_point)
    healthy: list[str] = []
    broken: list[str] = []
    not_symlink: list[str] = []

    if not mount_point.is_dir():
        return {"healthy": [], "broken": [], "not_symlink": [], "total": 0}

    for entry in sorted(mount_point.iterdir()):
        if entry.name.startswith("."):
            continue
        if entry.is_symlink():
            if entry.exists():
                healthy.append(entry.name)
            else:
                broken.append(entry.name)
        else:
            not_symlink.append(entry.name)

    return {
        "healthy": healthy,
        "broken": broken,
        "not_symlink": not_symlink,
        "total": len(healthy) + len(broken) + len(not_symlink),
    }


def pick_volume(
    target_volume: str | None = None,
    volumes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Pick the best volume for a new project.

    Priority:
        1. *target_volume* argument (explicit name)
        2. ``DEVDRIVE_VOL`` environment variable
        3. Volume with the most ``free_bytes``

    Parameters
    ----------
    target_volume:
        Force a specific volume by name.  Overrides env var and auto-select.
    volumes:
        Pre-fetched volume list.  When ``None``,
        :func:`btau.core.volumes.find_devdrive_volumes` is called.

    Returns
    -------
    dict
        The chosen volume dict (same schema as ``find_devdrive_volumes()``).

    Raises
    ------
    ValueError
        If no suitable devdrive volume can be found, or *target_volume*
        does not match any mounted volume.
    """
    from btau.core.volumes import find_devdrive_volumes

    if volumes is None:
        volumes = find_devdrive_volumes()

    if not volumes:
        raise ValueError("No devdrive volumes are currently mounted")

    # 1. Explicit target_volume argument.
    preferred = target_volume or os.environ.get("DEVDRIVE_VOL")

    if preferred:
        for vol in volumes:
            if vol["name"] == preferred:
                return vol
        available = [v["name"] for v in volumes]
        raise ValueError(
            f"Volume '{preferred}' not found among devdrive volumes: {', '.join(available)}"
        )

    # 2. Auto-select: volume with the most free space.
    return max(volumes, key=lambda v: v.get("free_bytes", 0))


def create_project(
    name: str,
    target_volume: str | None = None,
    developer_dir: Path = Path.home() / "Developer",
    forest_mount: Path = Path("/Volumes/900DEVELOPER"),
) -> dict[str, Any]:
    """Create a new project on a devdrive volume with symlinks.

    Steps:
        1. Pick the target volume via :func:`pick_volume`.
        2. Create ``<volume>/900DEVELOPER/<name>/`` on the real volume.
        3. Create symlink ``~/Developer/<name>`` pointing to the real path.
        4. Create symlink ``/Volumes/900DEVELOPER/<name>`` pointing to the
           real path (only when *forest_mount* is a mounted directory).
        5. Return a summary dict.

    Parameters
    ----------
    name:
        The project directory name (e.g. ``"my-app"``).
    target_volume:
        Force a specific volume by name (passed through to :func:`pick_volume`).
    developer_dir:
        The local developer directory for the convenience symlink.
    forest_mount:
        The unified devdrive mount point for the forest symlink.

    Returns
    -------
    dict
        Keys: ``volume``, ``real_path``, ``dev_link``, ``forest_link``,
        ``free_gb``.

    Raises
    ------
    FileExistsError
        If the project already exists on the target volume, or if a
        conflicting path exists at the developer symlink location.
    """
    vol = pick_volume(target_volume=target_volume)

    devdrive_path = Path(vol["devdrive_path"])
    real_path = devdrive_path / name

    if real_path.exists():
        raise FileExistsError(f"Project already exists: {real_path}")

    dev_link = developer_dir / name
    if dev_link.exists() or dev_link.is_symlink():
        raise FileExistsError(f"Path already exists: {dev_link}")

    # 1. Create the real project directory on the volume.
    real_path.mkdir(parents=True)
    logger.info("Created project directory: %s", real_path)

    # 2. Symlink in ~/Developer.
    developer_dir.mkdir(parents=True, exist_ok=True)
    dev_link.symlink_to(real_path)
    logger.info("Linked %s -> %s", dev_link, real_path)

    # 3. Symlink in the forest mount (if available).
    forest_link: str | None = None
    if forest_mount.is_dir():
        fl = forest_mount / name
        if not fl.exists() and not fl.is_symlink():
            fl.symlink_to(real_path)
            forest_link = str(fl)
            logger.info("Linked %s -> %s", fl, real_path)

    free_gb = vol.get("free_bytes", 0) / (1024 ** 3)

    return {
        "volume": vol["name"],
        "real_path": str(real_path),
        "dev_link": str(dev_link),
        "forest_link": forest_link,
        "free_gb": round(free_gb, 1),
    }


def list_projects(mount_point: Path) -> list[dict[str, Any]]:
    """List all projects visible in the symlink forest with source info.

    Returns a list of dicts: ``name``, ``source_path``, ``source_volume``,
    ``is_symlink``, ``alive``.
    """
    mount_point = Path(mount_point)
    projects: list[dict[str, Any]] = []

    if not mount_point.is_dir():
        return projects

    for entry in sorted(mount_point.iterdir()):
        if entry.name.startswith("."):
            continue
        info: dict[str, Any] = {
            "name": entry.name,
            "is_symlink": entry.is_symlink(),
            "alive": entry.exists(),
        }
        if entry.is_symlink():
            target = os.readlink(entry)
            info["source_path"] = target
            # Derive the volume name from the mount path, e.g.
            # /Volumes/LNDA/900DEVELOPER/project -> "LNDA"
            parts = Path(target).parts
            if len(parts) >= 3 and parts[0] == "/" and parts[1] == "Volumes":
                info["source_volume"] = parts[2]
            else:
                info["source_volume"] = None
        else:
            info["source_path"] = str(entry)
            info["source_volume"] = None

        projects.append(info)

    return projects
