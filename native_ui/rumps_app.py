"""Unified DTF + BTAU native macOS menubar app using rumps.

Persistent menubar process showing cache totals and devdrive status.
Install: pip install rumps
Run: python3 -m native_ui.rumps_app
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

try:
    import rumps
except ImportError:
    raise SystemExit("rumps not installed. Run: pip install rumps")

from dtf.types import format_size


class DevDriveApp(rumps.App):
    """Combined DTF + BTAU menubar application."""

    def __init__(self) -> None:
        super().__init__(
            "DevDrive",
            icon=None,
            title="DD",
            quit_button="Quit DevDrive",
        )

        # DTF section
        self.dtf_header = rumps.MenuItem("--- DTF: Cache Cleanup ---", callback=None)
        self.dtf_total = rumps.MenuItem("Scanning...", callback=None)
        self.dtf_scan = rumps.MenuItem("Scan Now", callback=self.on_dtf_scan)
        self.dtf_clean_safe = rumps.MenuItem("Clean Safe Caches", callback=self.on_dtf_clean_safe)
        self.dtf_categories = rumps.MenuItem("Categories")

        # BTAU section
        self.btau_header = rumps.MenuItem("--- BTAU: DevDrive ---", callback=None)
        self.btau_volumes = rumps.MenuItem("Volumes")
        self.btau_mount = rumps.MenuItem("Mount DevDrive", callback=self.on_btau_mount)
        self.btau_status = rumps.MenuItem("Scanning...", callback=None)

        # Separators and structure
        self.menu = [
            self.dtf_header,
            self.dtf_total,
            None,  # separator
            self.dtf_scan,
            self.dtf_clean_safe,
            self.dtf_categories,
            None,
            self.btau_header,
            self.btau_status,
            None,
            self.btau_volumes,
            self.btau_mount,
        ]

        # Initial scan in background
        threading.Thread(target=self._initial_scan, daemon=True).start()

    def _initial_scan(self) -> None:
        self._refresh_dtf()
        self._refresh_btau()

    def _refresh_dtf(self) -> None:
        try:
            from dtf.pipeline import run_scan
            result = run_scan()

            self.dtf_total.title = f"Reclaimable: {format_size(result.total_size_bytes)}"
            self.title = f"DD {format_size(result.total_size_bytes)}"

            # Update categories submenu
            self.dtf_categories.clear()
            for cat in sorted(result.categories, key=lambda c: c.total_size_bytes, reverse=True):
                if cat.total_size_bytes > 0:
                    item = rumps.MenuItem(
                        f"{cat.category.name}: {format_size(cat.total_size_bytes)}",
                        callback=None,
                    )
                    self.dtf_categories.add(item)
        except Exception as e:
            self.dtf_total.title = f"Scan error: {e}"

    def _refresh_btau(self) -> None:
        try:
            from btau.core.volumes import find_devdrive_volumes
            volumes = find_devdrive_volumes()

            total_projects = sum(len(v.get("projects", [])) for v in volumes)
            self.btau_status.title = f"{len(volumes)} volumes, {total_projects} projects"

            self.btau_volumes.clear()
            for vol in volumes:
                free = format_size(vol.get("free_bytes", 0))
                total = format_size(vol.get("total_bytes", 0))
                projects = len(vol.get("projects", []))
                item = rumps.MenuItem(
                    f"{vol['name']}: {free} free / {total} ({projects} projects)",
                    callback=None,
                )
                self.btau_volumes.add(item)
        except Exception as e:
            self.btau_status.title = f"Volume scan error: {e}"

    def on_dtf_scan(self, _sender: rumps.MenuItem) -> None:
        threading.Thread(target=self._refresh_dtf, daemon=True).start()
        rumps.notification("DTF", "Scan started", "Scanning cache directories...")

    def on_dtf_clean_safe(self, _sender: rumps.MenuItem) -> None:
        def _clean() -> None:
            try:
                from dtf.pipeline import run_cleanup
                report = run_cleanup(max_severity_str="safe", dry_run=False)
                rumps.notification(
                    "DTF",
                    "Cleanup Complete",
                    f"Freed {format_size(report.total_bytes_freed)}",
                )
                self._refresh_dtf()
            except Exception as e:
                rumps.notification("DTF", "Cleanup Error", str(e))

        threading.Thread(target=_clean, daemon=True).start()

    def on_btau_mount(self, _sender: rumps.MenuItem) -> None:
        def _mount() -> None:
            try:
                from btau.core.sparse import create_sparse, attach
                from btau.core.devdrive import build_forest
                from btau.core.volumes import find_devdrive_volumes

                img_path = Path.home() / ".config" / "btau" / "900DEVELOPER.sparseimage"
                if not img_path.exists():
                    img_path.parent.mkdir(parents=True, exist_ok=True)
                    create_sparse(img_path)

                mount_point = attach(img_path)
                volumes = find_devdrive_volumes()
                result = build_forest(Path(mount_point), volumes)

                rumps.notification(
                    "BTAU",
                    "DevDrive Mounted",
                    f"Mounted at {mount_point} with {result.get('total_links', 0)} projects",
                )
                self._refresh_btau()
            except Exception as e:
                rumps.notification("BTAU", "Mount Error", str(e))

        threading.Thread(target=_mount, daemon=True).start()

    @rumps.timer(1800)  # Refresh every 30 minutes
    def periodic_refresh(self, _timer: rumps.Timer) -> None:
        threading.Thread(target=self._initial_scan, daemon=True).start()


def main() -> None:
    DevDriveApp().run()


if __name__ == "__main__":
    main()
