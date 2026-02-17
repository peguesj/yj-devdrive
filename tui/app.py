"""DTF curses TUI -- ported from ~/tools/dtf.py:1011-1165.

Sidebar + main + footer layout with category selection, progress bars,
and live log output. Rewired to use the core dtf pipeline.
"""

from __future__ import annotations

import curses
import threading
import time
from typing import TYPE_CHECKING

from dtf.types import (
    CategoryScanResult,
    CleanPlan,
    OutputFormat,
    ProgressInfo,
    Severity,
    ScanResult,
    format_size,
)

if TYPE_CHECKING:
    pass


class TUIState:
    """Mutable UI state container."""

    def __init__(self) -> None:
        self.categories: list[CategoryScanResult] = []
        self.selected: set[str] = set()
        self.cursor: int = 0
        self.log_lines: list[str] = []
        self.cleaning: bool = False
        self.progress = ProgressInfo()
        self.scan_result: ScanResult | None = None
        self.lock = threading.Lock()

    def log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        with self.lock:
            self.log_lines.append(f"[{ts}] {msg}")
            if len(self.log_lines) > 200:
                self.log_lines.pop(0)

    @property
    def total_selected_size(self) -> int:
        return sum(c.total_size_bytes for c in self.categories if c.category.name in self.selected)

    @property
    def total_selected_files(self) -> int:
        return sum(c.total_file_count for c in self.categories if c.category.name in self.selected)


def _init_colors() -> None:
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_RED, -1)
    curses.init_pair(2, curses.COLOR_GREEN, -1)
    curses.init_pair(3, curses.COLOR_YELLOW, -1)
    curses.init_pair(4, curses.COLOR_BLUE, -1)
    curses.init_pair(5, curses.COLOR_MAGENTA, -1)
    curses.init_pair(6, curses.COLOR_CYAN, -1)
    curses.init_pair(7, curses.COLOR_WHITE, -1)


def _severity_color(sev: Severity) -> int:
    return {Severity.safe: 2, Severity.cautious: 3, Severity.dangerous: 1}.get(sev, 7)


def _draw_header(win: curses.window, width: int, state: TUIState) -> None:
    title = "DTF - Delete Temp Files"
    stats = f"Selected: {format_size(state.total_selected_size)} ({state.total_selected_files} files)"
    win.attron(curses.color_pair(5) | curses.A_BOLD)
    win.addnstr(0, max(0, (width - len(title)) // 2), title, width)
    win.attroff(curses.color_pair(5) | curses.A_BOLD)
    win.addnstr(1, max(0, (width - len(stats)) // 2), stats, width)
    win.addnstr(2, 0, "\u2500" * width, width)


def _draw_sidebar(win: curses.window, height: int, state: TUIState) -> int:
    sidebar_w = 34
    start_y = 3
    max_rows = height - 6

    for i in range(start_y, height - 3):
        try:
            win.addch(i, sidebar_w, "\u2502")
        except curses.error:
            pass

    for idx, cat_result in enumerate(state.categories):
        if idx >= max_rows:
            break
        y = start_y + idx
        cat = cat_result.category
        is_selected = cat.name in state.selected
        checkbox = "[X]" if is_selected else "[ ]"
        name = cat.name[:sidebar_w - 16]
        size_str = format_size(cat_result.total_size_bytes) if cat_result.total_size_bytes > 0 else ""

        if idx == state.cursor:
            win.attron(curses.A_REVERSE)

        color = _severity_color(cat.severity)
        win.attron(curses.color_pair(color))
        line = f"{checkbox} {name}"
        win.addnstr(y, 1, line, sidebar_w - 1)

        if size_str:
            pos = sidebar_w - len(size_str) - 2
            if pos > len(line) + 1:
                win.addnstr(y, pos, size_str, sidebar_w - pos)

        win.attroff(curses.color_pair(color))
        if idx == state.cursor:
            win.attroff(curses.A_REVERSE)

    return sidebar_w + 1


def _draw_main(win: curses.window, height: int, width: int, main_x: int, state: TUIState) -> None:
    start_y = 3
    main_w = width - main_x - 1

    if 0 <= state.cursor < len(state.categories):
        cat_result = state.categories[state.cursor]
        cat = cat_result.category

        color = _severity_color(cat.severity)
        win.attron(curses.color_pair(color) | curses.A_BOLD)
        win.addnstr(start_y, main_x, f"> {cat.name}", main_w)
        win.attroff(curses.color_pair(color) | curses.A_BOLD)

        win.addnstr(start_y + 1, main_x, cat.description[:main_w], main_w)
        sev_label = f"Severity: {cat.severity.value} | Tags: {', '.join(cat.tags) if cat.tags else 'none'}"
        win.addnstr(start_y + 2, main_x, sev_label[:main_w], main_w)
        win.addnstr(start_y + 3, main_x, "\u2500" * (main_w - 1), main_w)

    # Progress bar
    log_start = start_y + 4
    if state.cleaning and state.progress.total > 0:
        p = state.progress
        bar_w = max(10, main_w - 25)
        filled = int(bar_w * (p.percentage / 100))
        bar = "[" + "=" * filled + " " * (bar_w - filled) + "]"
        ptext = f"{bar} {p.percentage:.0f}% [{p.current}/{p.total}]"
        win.attron(curses.color_pair(5) | curses.A_BOLD)
        win.addnstr(log_start, main_x, ptext[:main_w], main_w)
        win.attroff(curses.color_pair(5) | curses.A_BOLD)
        log_start += 2

    # Log messages
    max_log = height - 6 - (log_start - start_y)
    visible = state.log_lines[-max_log:] if max_log > 0 else []
    for i, line in enumerate(visible):
        y = log_start + i
        if y >= height - 3:
            break
        if "[DRY RUN]" in line:
            win.attron(curses.color_pair(3))
        elif "Error" in line:
            win.attron(curses.color_pair(1))
        elif "Deleted" in line or "Freed" in line:
            win.attron(curses.color_pair(2))
        else:
            win.attron(curses.color_pair(7))
        win.addnstr(y, main_x, line[:main_w], main_w)
        win.attroff(curses.color_pair(1) | curses.color_pair(2) | curses.color_pair(3) | curses.color_pair(7))


def _draw_footer(win: curses.window, height: int, width: int, state: TUIState) -> None:
    y = height - 3
    win.addnstr(y, 0, "\u2500" * width, width)

    controls = "  UP/DOWN:Navigate  SPACE:Toggle  a:All  n:None  r:Rescan  ENTER:Clean  q:Quit"
    win.attron(curses.color_pair(6))
    win.addnstr(y + 1, max(0, (width - len(controls)) // 2), controls[:width], width)
    win.attroff(curses.color_pair(6))

    if state.cleaning:
        status = "CLEANING IN PROGRESS..."
        win.attron(curses.color_pair(3) | curses.A_BOLD)
        win.addnstr(y + 2, max(0, (width - len(status)) // 2), status, width)
        win.attroff(curses.color_pair(3) | curses.A_BOLD)


def _do_scan(state: TUIState) -> None:
    from dtf.pipeline import run_scan

    state.log("Scanning cache directories...")
    result = run_scan()
    state.scan_result = result
    state.categories = list(result.categories)
    if not state.selected:
        state.selected = {c.category.name for c in state.categories}
    state.log(f"Found {format_size(result.total_size_bytes)} in {result.total_file_count} files")


def _do_clean(state: TUIState, dry_run: bool = True) -> None:
    from dtf.pipeline import run_cleanup

    state.cleaning = True
    state.log(f"{'[DRY RUN] ' if dry_run else ''}Starting cleanup...")

    try:
        report = run_cleanup(
            scan_result=state.scan_result,
            selected=state.selected,
            max_severity=Severity.cautious,
            dry_run=dry_run,
        )
        mode = "[DRY RUN] Would free" if dry_run else "Freed"
        state.log(f"{mode} {format_size(report.total_bytes_freed)}")
        if report.total_errors > 0:
            state.log(f"Errors: {report.total_errors}")
    except Exception as e:
        state.log(f"Error during cleanup: {e}")
    finally:
        state.cleaning = False
        _do_scan(state)


def _main_loop(stdscr: curses.window) -> int:
    curses.curs_set(0)
    stdscr.nodelay(True)
    stdscr.timeout(100)
    _init_colors()

    state = TUIState()
    _do_scan(state)

    while True:
        height, width = stdscr.getmaxyx()
        if height < 10 or width < 40:
            stdscr.clear()
            stdscr.addnstr(0, 0, "Terminal too small", width)
            stdscr.refresh()
            time.sleep(0.1)
            continue

        stdscr.erase()
        _draw_header(stdscr, width, state)
        main_x = _draw_sidebar(stdscr, height, state)
        _draw_main(stdscr, height, width, main_x, state)
        _draw_footer(stdscr, height, width, state)
        stdscr.refresh()

        try:
            key = stdscr.getch()
        except curses.error:
            continue

        if key == ord("q"):
            break
        elif key == curses.KEY_UP:
            state.cursor = max(0, state.cursor - 1)
        elif key == curses.KEY_DOWN:
            state.cursor = min(len(state.categories) - 1, state.cursor + 1)
        elif key == ord(" "):
            if 0 <= state.cursor < len(state.categories):
                name = state.categories[state.cursor].category.name
                if name in state.selected:
                    state.selected.discard(name)
                else:
                    state.selected.add(name)
        elif key == ord("a"):
            state.selected = {c.category.name for c in state.categories}
        elif key == ord("n"):
            state.selected.clear()
        elif key == ord("r"):
            _do_scan(state)
        elif key == ord("\n") and not state.cleaning:
            # Confirm
            stdscr.nodelay(False)
            msg = "Clean selected caches? (y=live, d=dry-run, n=cancel) "
            stdscr.addnstr(height // 2, max(0, (width - len(msg)) // 2), msg, width)
            stdscr.refresh()
            confirm = stdscr.getch()
            stdscr.nodelay(True)

            if confirm in (ord("y"), ord("Y")):
                t = threading.Thread(target=_do_clean, args=(state, False), daemon=True)
                t.start()
            elif confirm in (ord("d"), ord("D")):
                t = threading.Thread(target=_do_clean, args=(state, True), daemon=True)
                t.start()

    return 0


def run_tui() -> int:
    """Entry point for the curses TUI."""
    return curses.wrapper(_main_loop)


if __name__ == "__main__":
    run_tui()
