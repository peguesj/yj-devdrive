#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# <xbar.title>DTF Cache Status</xbar.title>
# <xbar.version>1.0.0</xbar.version>
# <xbar.author>Jeremiah Pegues</xbar.author>
# <xbar.author.github>peguesj</xbar.author.github>
# <xbar.desc>Shows reclaimable developer cache sizes with cleanup actions</xbar.desc>
# <xbar.image>https://github.com/peguesj/yj-devdrive</xbar.image>
# <xbar.abouturl>https://github.com/peguesj/yj-devdrive</xbar.abouturl>
# <xbar.var>string(DTF_SEVERITY="safe"): Max cleanup severity (safe/cautious/dangerous)</xbar.var>

import os
import sys
import json
import subprocess
from pathlib import Path

# Ensure yj-devdrive is importable
DEVDRIVE_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DEVDRIVE_ROOT))


def get_disk_free() -> str:
    """Get free disk space for root volume."""
    try:
        result = subprocess.run(["df", "-g", "/"], capture_output=True, text=True)
        line = result.stdout.strip().split("\n")[-1]
        parts = line.split()
        return f"{parts[3]}G"
    except Exception:
        return "?"


def main() -> None:
    try:
        from dtf.pipeline import run_scan
        from dtf.types import format_size

        result = run_scan()
        total = format_size(result.total_size_bytes)
        disk_free = get_disk_free()

        # Menubar line
        print(f"DTF: {total} | size=12")
        print("---")
        print(f"Disk Free: {disk_free}")
        print(f"Reclaimable: {total}")
        print(f"Files: {result.total_file_count}")
        print("---")

        # Per-category breakdown
        for cat in sorted(result.categories, key=lambda c: c.total_size_bytes, reverse=True):
            if cat.total_size_bytes > 0:
                sev = cat.category.severity.value
                size = format_size(cat.total_size_bytes)
                print(f"[{sev}] {cat.category.name}: {size}")

        print("---")
        severity = os.environ.get("DTF_SEVERITY", "safe")

        # Action items
        cli_path = DEVDRIVE_ROOT / "cli" / "dtf"
        print(f"Scan | terminal=true bash={cli_path} param1=scan")
        print(f"Clean Safe (dry run) | terminal=true bash={cli_path} param1=clean param2=--dry-run")
        print(f"Clean Safe (live) | terminal=true bash={cli_path} param1=clean param2=--force param3=--severity param4={severity}")
        print(f"Status | terminal=true bash={cli_path} param1=status")
        print("---")
        print("Open Terminal | terminal=true bash=/bin/zsh")

    except Exception as e:
        print(f"DTF: err | color=red")
        print("---")
        print(f"Error: {e}")
        print(f"Path: {DEVDRIVE_ROOT}")


if __name__ == "__main__":
    main()
