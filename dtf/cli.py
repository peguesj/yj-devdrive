"""DTF CLI entrypoint -- invoked by cli/dtf or python3 -m dtf.cli."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from dtf.types import OutputFormat, Severity, format_size


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dtf",
        description="DTF - Delete Temp Files: comprehensive developer cache cleanup",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
examples:
  dtf scan                  Scan and show reclaimable cache sizes
  dtf scan --json           Output scan results as JSON
  dtf clean --dry-run       Show what would be deleted
  dtf clean --force         Actually delete (safe severity only by default)
  dtf clean --force --severity cautious   Include cautious caches
  dtf status                Show disk and cache overview
  dtf --tui                 Launch curses TUI
  dtf --textual             Launch Textual rich TUI
""",
    )
    parser.add_argument("--version", action="version", version="%(prog)s 1.0.0")
    parser.add_argument("--tui", action="store_true", help="Launch curses TUI")
    parser.add_argument("--textual", action="store_true", help="Launch Textual rich TUI")
    parser.add_argument("--apm", action="store_true", help="Report results to CCEM APM")

    sub = parser.add_subparsers(dest="command")

    # --- scan ---
    scan_p = sub.add_parser("scan", help="Scan cache directories and report sizes")
    scan_p.add_argument("--json", action="store_true", dest="json_output", help="JSON output")
    scan_p.add_argument("--severity", choices=["safe", "cautious", "dangerous"],
                        default="dangerous", help="Max severity to include (default: all)")
    scan_p.add_argument("--tags", nargs="*", help="Filter by tags")

    # --- clean ---
    clean_p = sub.add_parser("clean", help="Clean selected caches")
    clean_p.add_argument("--dry-run", action="store_true", default=True, dest="dry_run",
                         help="Show what would be deleted (default)")
    clean_p.add_argument("--force", action="store_true", help="Actually delete files")
    clean_p.add_argument("--severity", choices=["safe", "cautious", "dangerous"],
                         default="safe", help="Max severity to clean (default: safe)")
    clean_p.add_argument("--json", action="store_true", dest="json_output", help="JSON output")
    clean_p.add_argument("--categories", nargs="*", help="Only clean these categories")
    clean_p.add_argument("--workers", type=int, default=8, help="Max parallel workers")

    # --- status ---
    sub.add_parser("status", help="Show disk and cache overview")

    return parser


def cmd_scan(args: argparse.Namespace) -> int:
    from dtf.pipeline import run_scan
    from dtf.reporter import format_human, format_json

    scan_result = run_scan()

    if args.json_output:
        print(format_json(scan_result))
    else:
        print(format_human(scan_result))

    if hasattr(args, "apm") and args.apm:
        from dtf.apm import report_scan
        report_scan(scan_result)

    return 0


def cmd_clean(args: argparse.Namespace) -> int:
    from dtf.pipeline import run_scan, run_cleanup
    from dtf.reporter import format_human, format_json
    from dtf.types import Severity

    dry_run = not args.force
    max_severity = Severity[args.severity]
    selected = set(args.categories) if args.categories else None

    scan_result = run_scan()
    report = run_cleanup(
        scan_result=scan_result,
        selected=selected,
        max_severity=max_severity,
        dry_run=dry_run,
        max_workers=args.workers,
    )

    if args.json_output:
        print(format_json(report))
    else:
        print(format_human(report))

    return 0


def cmd_status(_args: argparse.Namespace) -> int:
    from dtf.pipeline import run_scan
    from dtf.system import get_system_info
    from dtf.types import format_size

    info = get_system_info()
    print(f"System: {info.os_version} ({info.cpu_arch})")
    print(f"User:   {info.username}")
    print(f"Disk:   {format_size(info.disk_free_bytes)} free of {format_size(info.disk_total_bytes)} "
          f"({info.disk_used_percent:.1f}% used)")
    print(f"Tools:  {len(info.package_managers)} package managers, {len(info.runtimes)} runtimes")
    print()

    scan = run_scan()
    print(f"Reclaimable: {format_size(scan.total_size_bytes)} across {scan.total_file_count} files")
    print()

    for cat in sorted(scan.categories, key=lambda c: c.total_size_bytes, reverse=True):
        if cat.total_size_bytes > 0:
            sev = cat.category.severity.value.upper()
            print(f"  [{sev:>9}] {cat.category.name:<25} {format_size(cat.total_size_bytes):>10} "
                  f"({cat.total_file_count} files)")

    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    # TUI modes
    if args.tui:
        from tui.app import run_tui
        return run_tui()

    if args.textual:
        from textual_ui.dtf_app import DTFApp
        app = DTFApp()
        app.run()
        return 0

    # Subcommands
    if args.command == "scan":
        return cmd_scan(args)
    elif args.command == "clean":
        return cmd_clean(args)
    elif args.command == "status":
        return cmd_status(args)
    else:
        parser.print_help()
        return 0


if __name__ == "__main__":
    sys.exit(main())
