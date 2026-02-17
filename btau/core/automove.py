"""Auto-move engine: relocates projects between local and sparse storage.

Decisions are based on configurable rules around project size, last-access
age, and disk pressure.  The engine produces a *plan* (list of proposed
moves) that can be inspected before execution.
"""

from __future__ import annotations

import logging
import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from btau.core.config import load_config
from btau.core.safety import preflight_check, verify_no_data_loss, write_breadcrumb, remove_breadcrumb
from btau.core.sync import rsync

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MoveProposal:
    """A proposed project move."""
    project_name: str
    source: Path
    destination: Path
    reason: str
    size_bytes: int
    days_since_access: float
    score: float  # composite priority score

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_name": self.project_name,
            "source": str(self.source),
            "destination": str(self.destination),
            "reason": self.reason,
            "size_gb": round(self.size_bytes / (1024 ** 3), 2),
            "days_since_access": round(self.days_since_access, 1),
            "score": round(self.score, 2),
        }


@dataclass
class AutoMoveEngine:
    """Evaluates rules and produces/executes move plans."""

    developer_dir: Path = field(default_factory=lambda: Path.home() / "Developer")
    sparse_mount: Path = field(default_factory=lambda: Path("/Volumes/900DEVELOPER"))
    size_threshold_gb: float = 5.0
    age_threshold_days: float = 30.0
    disk_pressure_threshold_gb: float = 10.0
    target_headroom_gb: float = 25.0
    anti_thrash_hours: float = 24.0

    @classmethod
    def from_config(cls, config: dict[str, Any] | None = None) -> AutoMoveEngine:
        """Build engine from BTAU config."""
        if config is None:
            config = load_config()
        am = config.get("auto_move", {})
        return cls(
            developer_dir=Path(config.get("developer_dir", str(Path.home() / "Developer"))),
            sparse_mount=Path(config.get("sparse_mount", "/Volumes/900DEVELOPER")),
            size_threshold_gb=am.get("size_threshold_gb", 5.0),
            age_threshold_days=am.get("age_threshold_days", 30.0),
            disk_pressure_threshold_gb=am.get("disk_pressure_threshold_gb", 10.0),
            target_headroom_gb=am.get("target_headroom_gb", 25.0),
            anti_thrash_hours=am.get("anti_thrash_hours", 24.0),
        )

    def evaluate_rules(self) -> list[MoveProposal]:
        """Evaluate all rules and return a sorted list of proposed moves.

        Does NOT execute anything -- purely informational.
        """
        proposals: list[MoveProposal] = []
        projects = self._scan_local_projects()

        if not projects:
            return proposals

        free_bytes = self._local_free_bytes()
        free_gb = free_bytes / (1024 ** 3)
        under_pressure = free_gb < self.disk_pressure_threshold_gb

        for proj in projects:
            name = proj["name"]
            path = proj["path"]
            size = proj["size_bytes"]
            age = proj["days_since_access"]

            # Skip projects with active git operations.
            if self._has_active_locks(path):
                logger.debug("Skipping %s: active lock files", name)
                continue

            # Skip recently moved projects (anti-thrash).
            if self._recently_moved(path):
                logger.debug("Skipping %s: anti-thrash cooldown", name)
                continue

            dest = self.sparse_mount / name
            size_gb = size / (1024 ** 3)
            score = size_gb * age  # composite: big + old = high priority

            reasons: list[str] = []

            if under_pressure:
                reasons.append(f"disk_pressure (free={free_gb:.1f}GB < {self.disk_pressure_threshold_gb}GB)")

            if size_gb >= self.size_threshold_gb:
                reasons.append(f"size ({size_gb:.1f}GB >= {self.size_threshold_gb}GB)")

            if age >= self.age_threshold_days:
                reasons.append(f"age ({age:.0f}d >= {self.age_threshold_days}d)")

            if reasons:
                proposals.append(MoveProposal(
                    project_name=name,
                    source=path,
                    destination=dest,
                    reason="; ".join(reasons),
                    size_bytes=size,
                    days_since_access=age,
                    score=score,
                ))

        # Sort by score descending (biggest + oldest first).
        proposals.sort(key=lambda p: p.score, reverse=True)

        # Under disk pressure: only include enough moves to reach headroom.
        if under_pressure:
            proposals = self._trim_to_headroom(proposals, free_bytes)

        return proposals

    def execute_plan(
        self, proposals: list[MoveProposal], dry_run: bool = False
    ) -> list[dict[str, Any]]:
        """Execute a list of move proposals with safety verification.

        Returns a results list with success/failure per project.
        """
        results: list[dict[str, Any]] = []

        for prop in proposals:
            result: dict[str, Any] = {"project": prop.project_name, "proposal": prop.to_dict()}

            if dry_run:
                result["status"] = "dry_run"
                results.append(result)
                continue

            try:
                # Preflight: ensure target has space.
                if not preflight_check(prop.source, prop.destination.parent, prop.size_bytes):
                    result["status"] = "error"
                    result["error"] = "Preflight failed: insufficient space on target"
                    results.append(result)
                    continue

                # Write breadcrumb before starting.
                write_breadcrumb(prop.source, "auto_move", prop.destination)

                # Rsync to destination.
                prop.destination.mkdir(parents=True, exist_ok=True)
                sync_result = rsync(prop.source, prop.destination)

                if not sync_result.get("success"):
                    result["status"] = "error"
                    result["error"] = f"rsync failed: {sync_result.get('error', 'unknown')}"
                    results.append(result)
                    continue

                # Verify no data loss.
                if not verify_no_data_loss(prop.source, prop.destination):
                    result["status"] = "error"
                    result["error"] = "Verification failed: data loss detected"
                    results.append(result)
                    continue

                # Replace original with symlink.
                shutil.rmtree(prop.source)
                prop.source.symlink_to(prop.destination)
                remove_breadcrumb(prop.source)

                # Write move timestamp for anti-thrash.
                self._record_move(prop.destination)

                result["status"] = "success"
                result["bytes_transferred"] = sync_result.get("bytes_transferred", 0)

            except Exception as exc:
                result["status"] = "error"
                result["error"] = str(exc)
                logger.error("Auto-move failed for %s: %s", prop.project_name, exc)

            results.append(result)

        return results

    # ── Internal helpers ───────────────────────────────────────────────────

    def _scan_local_projects(self) -> list[dict[str, Any]]:
        """Scan ~/Developer for real directories (not symlinks)."""
        projects: list[dict[str, Any]] = []
        if not self.developer_dir.is_dir():
            return projects

        for entry in self.developer_dir.iterdir():
            if entry.name.startswith("."):
                continue
            # Only consider real directories, not existing symlinks.
            if entry.is_symlink():
                continue
            if not entry.is_dir():
                continue

            try:
                size = _dir_size(entry)
                atime = _last_access_days(entry)
                projects.append({
                    "name": entry.name,
                    "path": entry,
                    "size_bytes": size,
                    "days_since_access": atime,
                })
            except OSError as exc:
                logger.warning("Cannot stat %s: %s", entry, exc)

        return projects

    def _local_free_bytes(self) -> int:
        """Free bytes on the filesystem containing developer_dir."""
        try:
            stat = os.statvfs(self.developer_dir)
            return stat.f_bavail * stat.f_frsize
        except OSError:
            return 0

    def _has_active_locks(self, path: Path) -> bool:
        """Check if a project has active git lock files."""
        git_dir = path / ".git"
        if not git_dir.is_dir():
            return False
        return (git_dir / "index.lock").exists() or (git_dir / "HEAD.lock").exists()

    def _recently_moved(self, path: Path) -> bool:
        """Check if a project was moved within anti_thrash_hours."""
        marker = path / ".btau_moved"
        if not marker.exists():
            return False
        try:
            age_hours = (time.time() - marker.stat().st_mtime) / 3600
            return age_hours < self.anti_thrash_hours
        except OSError:
            return False

    def _record_move(self, dest: Path) -> None:
        """Write a timestamp marker for anti-thrash tracking."""
        marker = dest / ".btau_moved"
        try:
            marker.write_text(str(time.time()))
        except OSError as exc:
            logger.warning("Cannot write move marker: %s", exc)

    def _trim_to_headroom(
        self, proposals: list[MoveProposal], current_free: int
    ) -> list[MoveProposal]:
        """Keep only enough proposals to restore target headroom."""
        target = int(self.target_headroom_gb * (1024 ** 3))
        if current_free >= target:
            return []

        needed = target - current_free
        selected: list[MoveProposal] = []
        accumulated = 0

        for prop in proposals:
            selected.append(prop)
            accumulated += prop.size_bytes
            if accumulated >= needed:
                break

        return selected


def _dir_size(path: Path) -> int:
    """Recursively compute directory size in bytes."""
    total = 0
    try:
        for entry in path.rglob("*"):
            if entry.is_file() and not entry.is_symlink():
                total += entry.stat().st_size
    except (OSError, PermissionError):
        pass
    return total


def _last_access_days(path: Path) -> float:
    """Days since the most recent file access in a directory tree."""
    now = time.time()
    most_recent = 0.0
    try:
        # Check the directory itself first.
        most_recent = path.stat().st_atime
        # Sample a few top-level files for a quick heuristic.
        for entry in path.iterdir():
            if entry.name.startswith("."):
                continue
            try:
                atime = entry.stat().st_atime
                if atime > most_recent:
                    most_recent = atime
            except OSError:
                continue
    except OSError:
        pass

    if most_recent == 0.0:
        return 999.0  # Unknown = treat as very old.

    return (now - most_recent) / 86400
