#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# <xbar.title>DevDrive Status</xbar.title>
# <xbar.version>1.0.0</xbar.version>
# <xbar.author>Jeremiah Pegues</xbar.author>
# <xbar.author.github>peguesj</xbar.author.github>
# <xbar.desc>Shows devdrive volume status, project counts, and backup ages</xbar.desc>
# <xbar.image>https://github.com/peguesj/yj-devdrive</xbar.image>
# <xbar.abouturl>https://github.com/peguesj/yj-devdrive</xbar.abouturl>

import sys
from pathlib import Path

DEVDRIVE_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DEVDRIVE_ROOT))


def main() -> None:
    try:
        from btau.core.volumes import find_devdrive_volumes
        from btau.core.manifest import load_manifest, get_backup_age
        from dtf.types import format_size

        volumes = find_devdrive_volumes()
        total_projects = sum(len(v.get("projects", [])) for v in volumes)

        # Menubar line
        print(f"DD: {len(volumes)}V {total_projects}P | size=12")
        print("---")

        manifest_path = Path.home() / ".config" / "btau" / "manifest.json"
        manifest = load_manifest(manifest_path) if manifest_path.exists() else {}

        for vol in volumes:
            name = vol.get("name", "Unknown")
            free = format_size(vol.get("free_bytes", 0))
            total = format_size(vol.get("total_bytes", 0))
            projects = len(vol.get("projects", []))
            used_pct = 0
            if vol.get("total_bytes", 0) > 0:
                used_pct = (vol["total_bytes"] - vol.get("free_bytes", 0)) / vol["total_bytes"] * 100

            # Color code by usage
            color = "green" if used_pct < 70 else ("orange" if used_pct < 90 else "red")

            print(f"{name} | color={color}")
            print(f"--{free} free of {total} ({used_pct:.0f}% used)")
            print(f"--{projects} projects")

            # Backup age
            age = get_backup_age(manifest, name)
            if age is not None:
                age_str = f"{age:.0f}h ago" if age < 48 else f"{age / 24:.0f}d ago"
                age_color = "green" if age < 24 else ("orange" if age < 72 else "red")
                print(f"--Last backup: {age_str} | color={age_color}")
            else:
                print("--Last backup: Never | color=red")

            for proj in vol.get("projects", []):
                print(f"--  {proj.get('name', '?')}")

        print("---")
        cli_path = DEVDRIVE_ROOT / "cli"
        print(f"Mount DevDrive | terminal=true bash={cli_path / 'devdrive'} param1=mount")
        print(f"Rebuild Forest | terminal=true bash={cli_path / 'devdrive'} param1=rebuild")
        print(f"DevDrive Status | terminal=true bash={cli_path / 'devdrive'} param1=status")
        print("---")
        print(f"Discover Volumes | terminal=true bash={cli_path / 'btau'} param1=discover")

    except Exception as e:
        print(f"DD: err | color=red")
        print("---")
        print(f"Error: {e}")


if __name__ == "__main__":
    main()
