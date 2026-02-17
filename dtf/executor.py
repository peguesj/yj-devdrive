"""Side-effect boundary: delete files, run commands, execute cleanup plans.

This is the ONLY module that mutates the filesystem.  Every other module in
the dtf package produces pure, frozen data structures.
"""

from __future__ import annotations

import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from dtf.types import (
    CleanCommand,
    CleanPlan,
    CleanPlanItem,
    CleanReport,
    CleanResult,
)


def delete_path(path: Path, dry_run: bool = True) -> tuple[bool, int, str]:
    """Delete a single file or directory tree.

    Args:
        path: Filesystem path to remove.
        dry_run: If True, measure but do not actually delete.

    Returns:
        Tuple of (success, bytes_freed, error_message).
        On dry_run, bytes_freed is the measured size that *would* be freed.
    """
    bytes_freed = 0
    try:
        if not path.exists():
            return True, 0, ""

        # Measure before deleting
        if path.is_file() or path.is_symlink():
            try:
                bytes_freed = path.stat().st_size
            except OSError:
                pass
        elif path.is_dir():
            for item in path.rglob("*"):
                if item.is_file():
                    try:
                        bytes_freed += item.stat().st_size
                    except OSError:
                        pass

        if dry_run:
            return True, bytes_freed, ""

        # Actually delete
        if path.is_file() or path.is_symlink():
            path.unlink()
        elif path.is_dir():
            shutil.rmtree(path, ignore_errors=True)

        return True, bytes_freed, ""

    except PermissionError as exc:
        return False, 0, f"Permission denied: {exc}"
    except OSError as exc:
        return False, 0, f"OS error: {exc}"


def run_command(cmd: CleanCommand, dry_run: bool = True) -> tuple[bool, str]:
    """Run a single cleanup command.

    If ``cmd.check_command`` is set, verifies the tool exists first.

    Args:
        cmd: The CleanCommand to execute.
        dry_run: If True, do not actually execute.

    Returns:
        Tuple of (success, output_or_error_message).
    """
    # Check prerequisite command
    if cmd.check_command:
        try:
            result = subprocess.run(
                cmd.check_command,
                shell=True,
                capture_output=True,
                timeout=10,
            )
            if result.returncode != 0:
                return False, f"Check command failed: {cmd.check_command}"
        except (subprocess.SubprocessError, OSError) as exc:
            return False, f"Check command error: {exc}"

    if dry_run:
        return True, f"[DRY RUN] Would execute: {cmd.command}"

    try:
        result = subprocess.run(
            cmd.command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=300,
        )
        if result.returncode == 0:
            return True, result.stdout.strip() if result.stdout else ""
        else:
            err = result.stderr.strip() if result.stderr else f"exit code {result.returncode}"
            return False, f"Command failed: {err}"
    except subprocess.TimeoutExpired:
        return False, f"Command timed out after 300s: {cmd.command}"
    except (subprocess.SubprocessError, OSError) as exc:
        return False, f"Command error: {exc}"


def _execute_item(item: CleanPlanItem, dry_run: bool) -> CleanResult:
    """Execute a single plan item (one category's worth of cleanup).

    Args:
        item: A CleanPlanItem describing paths and commands.
        dry_run: If True, simulate only.

    Returns:
        A frozen CleanResult.
    """
    start = time.monotonic()
    deleted_paths: list[Path] = []
    executed_cmds: list[str] = []
    errors: list[str] = []
    total_freed = 0

    # Delete paths
    for mp in item.paths_to_delete:
        success, freed, err = delete_path(mp.path, dry_run=dry_run)
        if success:
            deleted_paths.append(mp.path)
            total_freed += freed
        if err:
            errors.append(err)

    # Run commands
    for cmd in item.commands_to_run:
        success, msg = run_command(cmd, dry_run=dry_run)
        if success:
            executed_cmds.append(cmd.command)
        else:
            errors.append(msg)

    elapsed = time.monotonic() - start

    return CleanResult(
        category_name=item.category_name,
        paths_deleted=tuple(deleted_paths),
        commands_executed=tuple(executed_cmds),
        bytes_freed=total_freed,
        errors=tuple(errors),
        duration_seconds=round(elapsed, 3),
    )


def execute_plan(
    plan: CleanPlan,
    max_workers: int = 8,
) -> CleanReport:
    """Execute a complete cleanup plan using a thread pool.

    Ported from legacy/dtf.py clean_all() (line 969).

    Args:
        plan: The CleanPlan produced by planner.create_plan().
        max_workers: Maximum concurrent threads for cleanup tasks.

    Returns:
        A frozen CleanReport with per-category results and totals.
    """
    start = time.monotonic()
    results: list[CleanResult] = []
    total_freed = 0
    total_errors = 0

    # Measure disk free before (best-effort)
    disk_free_before = _get_disk_free()

    if not plan.items:
        return CleanReport(
            results=(),
            total_bytes_freed=0,
            total_errors=0,
            duration_seconds=0.0,
            dry_run=plan.dry_run,
            disk_free_before=disk_free_before,
            disk_free_after=disk_free_before,
        )

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(_execute_item, item, plan.dry_run): item
            for item in plan.items
        }

        for future in as_completed(futures):
            try:
                result = future.result()
                results.append(result)
                total_freed += result.bytes_freed
                total_errors += len(result.errors)
            except Exception as exc:
                item = futures[future]
                results.append(
                    CleanResult(
                        category_name=item.category_name,
                        errors=(f"Unhandled exception: {exc}",),
                    )
                )
                total_errors += 1

    elapsed = time.monotonic() - start
    disk_free_after = _get_disk_free()

    return CleanReport(
        results=tuple(results),
        total_bytes_freed=total_freed,
        total_errors=total_errors,
        duration_seconds=round(elapsed, 3),
        dry_run=plan.dry_run,
        disk_free_before=disk_free_before,
        disk_free_after=disk_free_after,
    )


def _get_disk_free() -> int:
    """Best-effort disk free bytes for /."""
    try:
        result = subprocess.run(
            ["df", "-k", "/"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            lines = result.stdout.strip().splitlines()
            if len(lines) >= 2:
                parts = lines[1].split()
                if len(parts) >= 4:
                    return int(parts[3]) * 1024
    except (subprocess.SubprocessError, OSError, ValueError):
        pass
    return 0
