"""DTF Textual rich TUI -- CSS-styled terminal UI with mouse support."""

from __future__ import annotations

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import (
    Footer,
    Header,
    Label,
    Log,
    ProgressBar,
    Static,
    Tree,
)
from textual.worker import Worker, get_current_worker

from dtf.types import (
    CategoryScanResult,
    ScanResult,
    Severity,
    format_size,
)


class CategoryTree(Tree[CategoryScanResult]):
    """Tree widget showing categories and their paths with sizes."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__("Cache Categories", *args, **kwargs)
        self.guide_depth = 3

    def populate(self, scan: ScanResult) -> None:
        self.clear()
        self.root.expand()

        for cat_result in sorted(scan.categories, key=lambda c: c.total_size_bytes, reverse=True):
            cat = cat_result.category
            if cat_result.total_size_bytes == 0:
                continue

            sev = cat.severity.value.upper()
            label = f"[{sev}] {cat.name} ({format_size(cat_result.total_size_bytes)})"
            node = self.root.add(label, data=cat_result, expand=False)

            for mp in sorted(cat_result.measured_paths, key=lambda m: m.size_bytes, reverse=True):
                if mp.size_bytes > 0:
                    node.add_leaf(f"{mp.path} ({format_size(mp.size_bytes)})")


class DTFApp(App[None]):
    """DTF Textual TUI application."""

    TITLE = "DTF - Delete Temp Files"
    CSS_PATH = "styles.tcss"

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("r", "rescan", "Rescan"),
        Binding("c", "clean_safe", "Clean Safe"),
        Binding("C", "clean_cautious", "Clean Cautious"),
        Binding("d", "dry_run", "Dry Run"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.scan_result: ScanResult | None = None

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal():
            with Vertical(id="sidebar"):
                yield Static("Scanning...", id="status-label")
                yield Static("", id="disk-info")
            with Vertical(id="main"):
                yield CategoryTree(id="scan-tree")
                yield ProgressBar(id="progress-bar", show_eta=False)
                yield Log(id="log-panel", highlight=True, max_lines=500)
        yield Footer()

    def on_mount(self) -> None:
        self.run_scan()

    def run_scan(self) -> None:
        self.run_worker(self._scan_worker, name="scan", exclusive=True)

    async def _scan_worker(self) -> None:
        log = self.query_one("#log-panel", Log)
        status = self.query_one("#status-label", Static)
        disk = self.query_one("#disk-info", Static)
        tree = self.query_one("#scan-tree", CategoryTree)
        progress = self.query_one("#progress-bar", ProgressBar)

        status.update("Scanning...")
        log.write_line("Starting scan...")
        progress.update(total=100, progress=10)

        from dtf.pipeline import run_scan
        from dtf.system import get_system_info

        info = get_system_info()
        disk.update(
            f"Disk: {format_size(info.disk_free_bytes)} free\n"
            f"{info.os_version} ({info.cpu_arch})\n"
            f"{len(info.runtimes)} runtimes detected"
        )

        progress.update(progress=30)
        result = run_scan()
        self.scan_result = result

        progress.update(progress=80)
        tree.populate(result)
        tree.root.expand()

        status.update(
            f"Found: {format_size(result.total_size_bytes)}\n"
            f"{result.total_file_count} files"
        )
        progress.update(progress=100)

        log.write_line(f"Scan complete: {format_size(result.total_size_bytes)} reclaimable")
        for cat in sorted(result.categories, key=lambda c: c.total_size_bytes, reverse=True):
            if cat.total_size_bytes > 0:
                log.write_line(f"  {cat.category.name}: {format_size(cat.total_size_bytes)}")

    def action_rescan(self) -> None:
        self.run_scan()

    def action_dry_run(self) -> None:
        self._run_clean(dry_run=True, max_severity=Severity.safe)

    def action_clean_safe(self) -> None:
        self._run_clean(dry_run=False, max_severity=Severity.safe)

    def action_clean_cautious(self) -> None:
        self._run_clean(dry_run=False, max_severity=Severity.cautious)

    def _run_clean(self, dry_run: bool, max_severity: Severity) -> None:
        self.run_worker(
            lambda: self._clean_worker(dry_run, max_severity),
            name="clean",
            exclusive=True,
        )

    async def _clean_worker(self, dry_run: bool, max_severity: Severity) -> None:
        log = self.query_one("#log-panel", Log)
        progress = self.query_one("#progress-bar", ProgressBar)
        status = self.query_one("#status-label", Static)

        mode = "DRY RUN" if dry_run else "LIVE"
        log.write_line(f"[{mode}] Cleaning (max severity: {max_severity.value})...")
        progress.update(total=100, progress=0)

        from dtf.pipeline import run_cleanup

        report = run_cleanup(
            scan_result=self.scan_result,
            max_severity=max_severity,
            dry_run=dry_run,
        )

        progress.update(progress=100)

        verb = "Would free" if dry_run else "Freed"
        log.write_line(f"[{mode}] {verb}: {format_size(report.total_bytes_freed)}")
        if report.total_errors > 0:
            log.write_line(f"Errors: {report.total_errors}")

        for r in report.results:
            if r.bytes_freed > 0:
                log.write_line(f"  {r.category_name}: {format_size(r.bytes_freed)}")
            for err in r.errors:
                log.write_line(f"  ERROR: {err}")

        status.update(f"{verb}: {format_size(report.total_bytes_freed)}")

        # Rescan after cleanup
        if not dry_run:
            self.run_scan()


if __name__ == "__main__":
    DTFApp().run()
