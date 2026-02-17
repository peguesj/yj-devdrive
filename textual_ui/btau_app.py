"""BTAU Textual rich TUI -- volume dashboard and migration wizard."""

from __future__ import annotations

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import (
    DataTable,
    Footer,
    Header,
    Label,
    Log,
    ProgressBar,
    Static,
)

from dtf.types import format_size


class VolumeCard(Static):
    """A card widget representing a volume."""

    def __init__(self, vol: dict, **kwargs) -> None:
        self.vol = vol
        super().__init__(**kwargs)

    def compose(self) -> ComposeResult:
        v = self.vol
        name = v.get("name", "Unknown")
        total = v.get("total_bytes", 0)
        free = v.get("free_bytes", 0)
        used_pct = ((total - free) / total * 100) if total > 0 else 0
        devdrive = "900DEVELOPER" if v.get("has_devdrive") else "No DevDrive"
        projects = v.get("projects", [])

        health = "healthy" if used_pct < 70 else ("warning" if used_pct < 90 else "critical")
        self.add_class(f"volume-card {health}")

        yield Label(f"{name} [{devdrive}]")
        yield Label(f"{format_size(free)} free of {format_size(total)} ({used_pct:.0f}% used)")
        yield Label(f"{len(projects)} projects")


class BTAUApp(App[None]):
    """BTAU Textual TUI application."""

    TITLE = "BTAU - DevDrive Manager"
    CSS_PATH = "styles.tcss"

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("r", "rescan", "Rescan Volumes"),
        Binding("m", "mount_devdrive", "Mount DevDrive"),
        Binding("b", "backup", "Backup"),
    ]

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal():
            with Vertical(id="sidebar"):
                yield Static("Volumes", id="vol-header")
                yield VerticalScroll(id="volume-list")
            with Vertical(id="main"):
                yield DataTable(id="project-table")
                yield ProgressBar(id="progress-bar", show_eta=False)
                yield Log(id="log-panel", highlight=True, max_lines=500)
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#project-table", DataTable)
        table.add_columns("Project", "Volume", "Size", "Last Backup")
        self.refresh_volumes()

    def refresh_volumes(self) -> None:
        self.run_worker(self._scan_volumes, name="scan-volumes", exclusive=True)

    async def _scan_volumes(self) -> None:
        log = self.query_one("#log-panel", Log)
        log.write_line("Scanning volumes...")

        try:
            from btau.core.volumes import find_devdrive_volumes
            volumes = find_devdrive_volumes()
        except Exception as e:
            log.write_line(f"Error scanning volumes: {e}")
            return

        vol_list = self.query_one("#volume-list", VerticalScroll)
        await vol_list.remove_children()

        for vol in volumes:
            card = VolumeCard(vol)
            await vol_list.mount(card)

        table = self.query_one("#project-table", DataTable)
        table.clear()
        for vol in volumes:
            for proj in vol.get("projects", []):
                table.add_row(
                    proj.get("name", "?"),
                    vol.get("name", "?"),
                    format_size(proj.get("size_bytes", 0)),
                    proj.get("last_backup", "Never"),
                )

        log.write_line(f"Found {len(volumes)} volumes with devdrives")

    def action_rescan(self) -> None:
        self.refresh_volumes()

    def action_mount_devdrive(self) -> None:
        self.run_worker(self._mount_devdrive, name="mount", exclusive=True)

    async def _mount_devdrive(self) -> None:
        log = self.query_one("#log-panel", Log)
        progress = self.query_one("#progress-bar", ProgressBar)

        log.write_line("Mounting unified DevDrive...")
        progress.update(total=100, progress=10)

        try:
            from btau.core.devdrive import build_forest
            from btau.core.volumes import find_devdrive_volumes
            from btau.core.sparse import create_sparse, attach

            volumes = find_devdrive_volumes()
            progress.update(progress=40)

            from pathlib import Path
            img_path = Path.home() / ".config" / "btau" / "900DEVELOPER.sparseimage"
            if not img_path.exists():
                img_path.parent.mkdir(parents=True, exist_ok=True)
                create_sparse(img_path)

            mount_point = attach(img_path)
            progress.update(progress=70)

            result = build_forest(Path(mount_point), volumes)
            progress.update(progress=100)

            log.write_line(f"DevDrive mounted at {mount_point}")
            log.write_line(f"  {result.get('total_links', 0)} symlinks created")
        except Exception as e:
            log.write_line(f"Error mounting devdrive: {e}")

    def action_backup(self) -> None:
        log = self.query_one("#log-panel", Log)
        log.write_line("Select a volume to back up (use CLI for now: btau backup <volume>)")


if __name__ == "__main__":
    BTAUApp().run()
