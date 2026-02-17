"""BTAU CLI -- Click-based command-line interface.

Entry point registered as ``btau`` in pyproject.toml.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

import click
import yaml

from btau.core.automove import AutoMoveEngine
from btau.core.backup import backup_project, backup_volume, list_backups, verify_backup
from btau.core.config import get_config, load_config, reset_config, save_config, set_config
from btau.core.devdrive import (
    build_forest,
    check_forest_health,
    create_project,
    list_projects,
    mount_local_to_sparse,
    mount_sparse_to_local,
    rebuild_forest,
)
from btau.core.manifest import (
    DEFAULT_MANIFEST_PATH,
    get_backup_age,
    load_manifest,
)
from btau.core.sparse import attach, compact, create_sparse, detach, get_info, is_mounted
from btau.core.volumes import find_devdrive_volumes, is_system_volume, list_volumes

logger = logging.getLogger("btau")

# ── Shared options ──────────────────────────────────────────────────────────

_DRY_RUN = click.option(
    "--dry-run", is_flag=True, default=False,
    help="Simulate the operation without making changes.",
)
_VERBOSE = click.option(
    "--verbose", "-v", is_flag=True, default=False,
    help="Enable verbose/debug output.",
)


def _setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(levelname)-8s %(name)s: %(message)s",
        stream=sys.stderr,
    )


def _echo_json(data: Any) -> None:
    """Pretty-print a dict/list as JSON to stdout."""
    click.echo(json.dumps(data, indent=2, default=str))


# ── Main group ──────────────────────────────────────────────────────────────


@click.group()
@click.version_option(package_name="yj-devdrive")
def main() -> None:
    """BTAU -- Backup, Transfer, Archive Utility for devdrive management."""


# ── discover ────────────────────────────────────────────────────────────────


@main.command()
@_VERBOSE
def discover(verbose: bool) -> None:
    """List mounted volumes and their 900DEVELOPER status."""
    _setup_logging(verbose)

    volumes = list_volumes()
    external = [v for v in volumes if not is_system_volume(v)]

    if not external:
        click.echo("No external volumes found.")
        return

    for vol in external:
        status = "devdrive" if vol["has_devdrive"] else "no devdrive"
        total_gb = vol["total_bytes"] / (1024 ** 3)
        free_gb = vol["free_bytes"] / (1024 ** 3)
        projects = vol.get("projects", [])

        click.echo(
            f"  {vol['name']:20s}  {total_gb:6.1f} GB total  "
            f"{free_gb:6.1f} GB free  [{status}]"
        )
        if projects:
            click.echo(f"    Projects ({len(projects)}): {', '.join(projects[:8])}")
            if len(projects) > 8:
                click.echo(f"    ... and {len(projects) - 8} more")


# ── backup ──────────────────────────────────────────────────────────────────


@main.command()
@click.argument("volume")
@click.option(
    "--target", "-t", type=click.Path(),
    help="Target sparseimage path (default: ~/.config/btau/backups/<volume>.sparseimage).",
)
@click.option("--full", "incremental", flag_value=False, default=True, help="Full (non-incremental) backup.")
@_DRY_RUN
@_VERBOSE
def backup(volume: str, target: str | None, incremental: bool, dry_run: bool, verbose: bool) -> None:
    """Back up a volume's 900DEVELOPER to a sparseimage."""
    _setup_logging(verbose)

    # Resolve the source.
    devdrive_vols = find_devdrive_volumes()
    matched = [v for v in devdrive_vols if v["name"] == volume]
    if not matched:
        click.echo(f"Error: Volume '{volume}' not found or has no 900DEVELOPER.", err=True)
        available = [v["name"] for v in devdrive_vols]
        if available:
            click.echo(f"Available: {', '.join(available)}", err=True)
        sys.exit(1)

    source = Path(matched[0]["devdrive_path"])

    if target is None:
        target_path = Path.home() / ".config" / "btau" / "backups" / f"{volume}.sparseimage"
    else:
        target_path = Path(target)

    click.echo(f"Backing up {source} -> {target_path}")
    if dry_run:
        click.echo("(dry run)")

    result = backup_volume(source, target_path, incremental=incremental, dry_run=dry_run)
    _echo_json(result)

    if not result.get("success"):
        sys.exit(1)


# ── migrate ─────────────────────────────────────────────────────────────────


@main.command()
@click.argument("path", type=click.Path(exists=True))
@click.option("--target", "-t", type=click.Path(), help="Destination directory for the project.")
@_DRY_RUN
@_VERBOSE
def migrate(path: str, target: str | None, dry_run: bool, verbose: bool) -> None:
    """Migrate a project directory to the devdrive."""
    _setup_logging(verbose)

    project_path = Path(path).resolve()
    if target is None:
        target_dir = Path.home() / ".config" / "btau" / "migrations"
    else:
        target_dir = Path(target)

    click.echo(f"Migrating {project_path} -> {target_dir}")
    if dry_run:
        click.echo("(dry run)")

    result = backup_project(project_path, target_dir, dry_run=dry_run)
    _echo_json(result)

    if not result.get("success"):
        sys.exit(1)


# ── status ──────────────────────────────────────────────────────────────────


@main.command()
@_VERBOSE
def status(verbose: bool) -> None:
    """Show backup ages, space usage, and devdrive health."""
    _setup_logging(verbose)

    manifest = load_manifest()
    volumes = manifest.get("volumes", {})

    click.echo("=== Backup Status ===")
    if not volumes:
        click.echo("  No backups recorded yet.")
    else:
        for name, entry in sorted(volumes.items()):
            age = get_backup_age(manifest, name)
            age_str = f"{age:.1f} hours ago" if age is not None else "never"
            click.echo(f"  {name:20s}  last backup: {age_str}")
            if entry.get("backup_path"):
                click.echo(f"    -> {entry['backup_path']}")

    # Devdrive health (if available).
    click.echo("\n=== Devdrive Volumes ===")
    try:
        devdrive_vols = find_devdrive_volumes()
        if devdrive_vols:
            for vol in devdrive_vols:
                free_gb = vol["free_bytes"] / (1024 ** 3)
                n_proj = len(vol.get("projects", []))
                click.echo(f"  {vol['name']:20s}  {free_gb:.1f} GB free  {n_proj} projects")
        else:
            click.echo("  No devdrive volumes mounted.")
    except Exception as exc:
        click.echo(f"  Could not scan volumes: {exc}", err=True)

    # Sparseimage status.
    click.echo("\n=== Backups ===")
    backup_dir = Path.home() / ".config" / "btau" / "backups"
    backups = list_backups(backup_dir)
    if backups:
        for b in backups:
            size_mb = b["size_bytes"] / (1024 ** 2)
            click.echo(f"  {b['name']:30s}  {size_mb:8.1f} MB  {b['age_hours']:.1f}h old")
    else:
        click.echo("  No backups found.")


# ── restore ─────────────────────────────────────────────────────────────────


@main.command()
@click.argument("backup_id")
@click.option("--target", "-t", type=click.Path(), required=True, help="Restore destination.")
@_DRY_RUN
@_VERBOSE
def restore(backup_id: str, target: str, dry_run: bool, verbose: bool) -> None:
    """Restore a project or volume from a backup."""
    _setup_logging(verbose)

    # Look for the backup in standard locations.
    backup_dir = Path.home() / ".config" / "btau" / "backups"
    candidates = [
        backup_dir / backup_id,
        backup_dir / f"{backup_id}.sparseimage",
        Path(backup_id),
    ]

    backup_path: Path | None = None
    for candidate in candidates:
        if candidate.exists():
            backup_path = candidate
            break

    if backup_path is None:
        click.echo(f"Error: Backup '{backup_id}' not found.", err=True)
        available = list_backups(backup_dir)
        if available:
            click.echo("Available backups:", err=True)
            for b in available:
                click.echo(f"  {b['name']}", err=True)
        sys.exit(1)

    target_path = Path(target)
    click.echo(f"Restoring {backup_path} -> {target_path}")

    # If it's a sparseimage, attach first.
    source: Path
    mounted = False
    if backup_path.suffix == ".sparseimage":
        try:
            mount_point = attach(backup_path)
            source = Path(mount_point)
            mounted = True
        except Exception as exc:
            click.echo(f"Error: Could not mount backup: {exc}", err=True)
            sys.exit(1)
    else:
        source = backup_path

    from btau.core.sync import rsync as do_rsync

    result = do_rsync(source, target_path, dry_run=dry_run)
    _echo_json(result)

    if mounted:
        detach(str(source))

    if not result.get("success"):
        sys.exit(1)


# ── mount (devdrive subgroup) ──────────────────────────────────────────────


@main.command()
@click.option(
    "--image", "-i", type=click.Path(),
    default=str(Path.home() / ".config" / "btau" / "devdrive.sparseimage"),
    help="Sparseimage path for the unified mount.",
)
@_DRY_RUN
@_VERBOSE
def mount(image: str, dry_run: bool, verbose: bool) -> None:
    """Build and mount the unified 900DEVELOPER symlink forest."""
    _setup_logging(verbose)

    image_path = Path(image)

    # Create the image if needed.
    if not image_path.exists():
        click.echo(f"Creating devdrive image at {image_path}")
        if not dry_run:
            create_sparse(image_path, size_mb=10, volume_name="900DEVELOPER")
        else:
            click.echo("(dry run -- skipping create)")
            return

    # Attach.
    if not is_mounted(image_path):
        click.echo(f"Mounting {image_path}")
        if not dry_run:
            mount_point = attach(image_path)
        else:
            click.echo("(dry run -- skipping mount)")
            return
    else:
        info = get_info(image_path)
        mount_point = info.get("mount_point", "")
        click.echo(f"Already mounted at {mount_point}")

    # Dispatch based on mount_mode config.
    cfg = load_config()
    mode = cfg.get("mount_mode", "sparse_to_local")
    dev_dir = Path(cfg.get("developer_dir", str(Path.home() / "Developer")))

    if mode == "local_to_sparse":
        click.echo(f"Mode: local_to_sparse (~/Developer -> {mount_point})")
        if not dry_run:
            result = mount_local_to_sparse(dev_dir, Path(mount_point), dry_run=False)
            click.echo(
                f"  Migrated: {len(result['migrated'])}  "
                f"Skipped: {len(result['skipped'])}  "
                f"Errors: {len(result['errors'])}"
            )
        else:
            result = mount_local_to_sparse(dev_dir, Path(mount_point), dry_run=True)
            click.echo(f"(dry run) Would migrate: {len(result['migrated'])} projects")
    elif mode == "sparse_to_local":
        click.echo(f"Mode: sparse_to_local ({mount_point} -> ~/Developer)")
        if not dry_run:
            result = mount_sparse_to_local(Path(mount_point), dev_dir)
            click.echo(
                f"  Created: {len(result['created'])}  "
                f"Skipped: {len(result['skipped'])}  "
                f"Conflicts: {len(result['conflicts'])}  "
                f"Errors: {len(result['errors'])}"
            )
        else:
            click.echo("(dry run -- skipping sparse_to_local)")
    else:
        # Default: build forest as before.
        click.echo("Building symlink forest...")
        devdrive_vols = find_devdrive_volumes()
        if not dry_run:
            result = build_forest(Path(mount_point), devdrive_vols)
            click.echo(
                f"  Created: {len(result['created'])}  "
                f"Skipped: {len(result['skipped'])}  "
                f"Errors: {len(result['errors'])}"
            )
            if result["errors"]:
                for err in result["errors"]:
                    click.echo(f"  ERROR: {err}", err=True)
        else:
            click.echo("(dry run -- skipping forest build)")


# ── unmount ─────────────────────────────────────────────────────────────────


@main.command()
@click.option(
    "--image", "-i", type=click.Path(),
    default=str(Path.home() / ".config" / "btau" / "devdrive.sparseimage"),
    help="Sparseimage path for the unified mount.",
)
@_VERBOSE
def unmount(image: str, verbose: bool) -> None:
    """Unmount the unified 900DEVELOPER devdrive."""
    _setup_logging(verbose)
    image_path = Path(image)

    if not is_mounted(image_path):
        click.echo("Devdrive is not currently mounted.")
        return

    info = get_info(image_path)
    mp = info.get("mount_point", "")
    if mp and detach(mp):
        click.echo(f"Unmounted {mp}")
    else:
        click.echo("Failed to unmount devdrive.", err=True)
        sys.exit(1)

    # Optionally compact.
    click.echo("Compacting image...")
    if compact(image_path):
        click.echo("Compacted successfully.")
    else:
        click.echo("Compact skipped or failed.")


# ── rebuild ─────────────────────────────────────────────────────────────────


@main.command()
@click.option(
    "--mount-point", "-m", type=click.Path(),
    default="/Volumes/900DEVELOPER",
    help="Mount point of the devdrive.",
)
@_DRY_RUN
@_VERBOSE
def rebuild(mount_point: str, dry_run: bool, verbose: bool) -> None:
    """Rescan volumes and rebuild the symlink forest."""
    _setup_logging(verbose)

    mp = Path(mount_point)
    if not mp.is_dir():
        click.echo(f"Error: {mp} is not mounted.", err=True)
        sys.exit(1)

    if dry_run:
        click.echo("(dry run) Would rebuild symlink forest at %s" % mp)
        health = check_forest_health(mp)
        click.echo(f"  Current health: {len(health['healthy'])} healthy, "
                    f"{len(health['broken'])} broken")
        return

    result = rebuild_forest(mp)
    click.echo(
        f"Rebuild complete:  "
        f"Created: {len(result['created'])}  "
        f"Pruned: {len(result.get('pruned', []))}  "
        f"Errors: {len(result['errors'])}"
    )

    # Show final health.
    health = check_forest_health(mp)
    projects = list_projects(mp)
    click.echo(f"  Total projects: {len(projects)}  "
               f"Healthy: {len(health['healthy'])}  "
               f"Broken: {len(health['broken'])}")


# ── new ────────────────────────────────────────────────────────────────────


@main.command()
@click.argument("name")
@click.option("--vol", default=None, help="Force specific volume (e.g. HAOS).")
@_VERBOSE
def new(name: str, vol: str | None, verbose: bool) -> None:
    """Create a new project on the best available devdrive volume."""
    _setup_logging(verbose)

    try:
        result = create_project(name, target_volume=vol)
    except (ValueError, FileExistsError) as exc:
        click.echo(f"Error: {exc}", err=True)
        sys.exit(1)

    click.echo(f"Project '{name}' created on {result['volume']}")
    click.echo(f"  Real path:    {result['real_path']}")
    click.echo(f"  ~/Developer:  {result['dev_link']}")
    if result["forest_link"]:
        click.echo(f"  Forest link:  {result['forest_link']}")
    click.echo(f"  Free space:   {result['free_gb']} GB remaining")


# ── shell ──────────────────────────────────────────────────────────────────


@main.command()
@_VERBOSE
def shell(verbose: bool) -> None:
    """Start an interactive shell with devdrive-aware mkdir."""
    _setup_logging(verbose)

    # Locate the shell integration script relative to this file.
    cli_dir = Path(__file__).resolve().parent.parent / "cli"
    shell_script = cli_dir / "devdrive-shell.zsh"

    if not shell_script.exists():
        click.echo(f"Error: Shell integration not found at {shell_script}", err=True)
        sys.exit(1)

    # Set PYTHONPATH so the sourced script can import btau.
    project_root = Path(__file__).resolve().parent.parent
    env = {**os.environ}
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{project_root}:{existing}" if existing else str(project_root)

    click.echo("Entering devdrive shell (type 'exit' to return)...")
    os.execve(
        "/bin/zsh",
        ["/bin/zsh", "-i", "-c", f"source {shell_script}; exec /bin/zsh -i"],
        env,
    )


# ── config ─────────────────────────────────────────────────────────────────


@main.group()
def config() -> None:
    """Manage BTAU configuration."""


@config.command("get")
@click.argument("key")
def config_get(key: str) -> None:
    """Get a config value by dot-path key."""
    try:
        value = get_config(key)
        click.echo(value)
    except KeyError as exc:
        click.echo(str(exc), err=True)
        sys.exit(1)


@config.command("set")
@click.argument("key")
@click.argument("value")
def config_set(key: str, value: str) -> None:
    """Set a config value by dot-path key."""
    set_config(key, value)
    click.echo(f"{key} = {get_config(key)}")


@config.command("show")
def config_show() -> None:
    """Print the full configuration as YAML."""
    cfg = load_config()
    click.echo(yaml.dump(cfg, default_flow_style=False, sort_keys=False))


@config.command("reset")
def config_reset() -> None:
    """Reset configuration to defaults."""
    reset_config()
    click.echo("Configuration reset to defaults.")


# ── auto-move ──────────────────────────────────────────────────────────────


@main.command("auto-move")
@_DRY_RUN
@click.option("--force", is_flag=True, default=False, help="Execute the plan without confirmation.")
@_VERBOSE
def auto_move(dry_run: bool, force: bool, verbose: bool) -> None:
    """Evaluate and execute auto-move rules for project migration."""
    _setup_logging(verbose)

    cfg = load_config()
    if not cfg.get("auto_move", {}).get("enabled") and not force:
        click.echo("Auto-move is disabled. Enable with: btau config set auto_move.enabled true")
        return

    engine = AutoMoveEngine.from_config(cfg)
    proposals = engine.evaluate_rules()

    if not proposals:
        click.echo("No projects need to be moved.")
        return

    click.echo(f"Auto-move plan ({len(proposals)} projects):")
    for p in proposals:
        d = p.to_dict()
        click.echo(f"  {d['project_name']:30s}  {d['size_gb']:6.1f} GB  "
                    f"{d['days_since_access']:5.0f}d old  score={d['score']:.1f}")
        click.echo(f"    {d['reason']}")

    if dry_run:
        click.echo("\n(dry run -- no changes made)")
        return

    if not force:
        click.confirm("Execute this plan?", abort=True)

    results = engine.execute_plan(proposals)
    for r in results:
        status = r["status"]
        name = r["project"]
        if status == "success":
            click.echo(f"  [OK]    {name}")
        else:
            click.echo(f"  [FAIL]  {name}: {r.get('error', 'unknown')}", err=True)


if __name__ == "__main__":
    main()
