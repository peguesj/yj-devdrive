"""System detection as pure functions.

Ported from legacy/dtf.py SystemDetector class (lines 77-211).
Detects OS, privileges, installed tools, and disk usage.
"""

from __future__ import annotations

import getpass
import os
import platform
import socket
import subprocess
from pathlib import Path

from dtf.types import SystemInfo


def _check_command(cmd: list[str]) -> bool:
    """Check if a command is available and exits cleanly."""
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            timeout=10,
        )
        # Some tools return 1 for --version (e.g., java -version writes to stderr)
        return result.returncode in (0, 1)
    except (FileNotFoundError, subprocess.SubprocessError, OSError):
        return False


def detect_os() -> dict[str, str]:
    """Detect OS name, version, architecture, hostname, and username.

    Returns a dict with keys: os_name, os_version, cpu_arch, hostname, username.
    """
    os_name = platform.system().lower()
    os_version = platform.release()
    cpu_arch = platform.machine()
    hostname = socket.gethostname()
    username = getpass.getuser()

    # Get detailed OS version string
    if os_name == "darwin":
        try:
            result = subprocess.run(
                ["sw_vers", "-productVersion"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0:
                os_version = f"macOS {result.stdout.strip()}"
        except (FileNotFoundError, subprocess.SubprocessError, OSError):
            pass
    elif os_name == "linux":
        try:
            with open("/etc/os-release") as f:
                for line in f:
                    if line.startswith("PRETTY_NAME="):
                        os_version = line.split("=", 1)[1].strip().strip('"')
                        break
        except OSError:
            pass

    return {
        "os_name": os_name,
        "os_version": os_version,
        "cpu_arch": cpu_arch,
        "hostname": hostname,
        "username": username,
    }


def detect_privileges() -> dict[str, bool]:
    """Detect root status and sudo availability.

    Returns a dict with keys: is_root, has_sudo.
    """
    is_root = os.geteuid() == 0
    has_sudo = False

    if not is_root:
        try:
            # Check if user can sudo without password prompt
            result = subprocess.run(
                ["sudo", "-n", "true"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
            )
            has_sudo = result.returncode == 0

            if not has_sudo:
                # Check if user is in sudoers at all
                result = subprocess.run(
                    ["sudo", "-l"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                )
                has_sudo = result.returncode == 0
        except (FileNotFoundError, subprocess.SubprocessError, OSError):
            has_sudo = False

    return {"is_root": is_root, "has_sudo": has_sudo}


def detect_tools() -> dict[str, list[str]]:
    """Detect installed package managers and language runtimes.

    Returns a dict with keys: package_managers, runtimes.
    Each value is a list of tool name strings that were found on the system.
    """
    package_manager_checks: dict[str, list[str]] = {
        "brew": ["brew", "--version"],
        "apt": ["apt", "--version"],
        "yum": ["yum", "--version"],
        "dnf": ["dnf", "--version"],
        "pacman": ["pacman", "--version"],
        "snap": ["snap", "--version"],
        "flatpak": ["flatpak", "--version"],
        "npm": ["npm", "--version"],
        "yarn": ["yarn", "--version"],
        "pnpm": ["pnpm", "--version"],
        "pip": ["pip3", "--version"],
        "cargo": ["cargo", "--version"],
        "composer": ["composer", "--version"],
        "gem": ["gem", "--version"],
        "go": ["go", "version"],
        "pod": ["pod", "--version"],
        "poetry": ["poetry", "--version"],
        "conda": ["conda", "--version"],
        "asdf": ["asdf", "--version"],
        "nix": ["nix", "--version"],
    }

    runtime_checks: dict[str, list[str]] = {
        "python": ["python3", "--version"],
        "node": ["node", "--version"],
        "ruby": ["ruby", "--version"],
        "java": ["java", "-version"],
        "dotnet": ["dotnet", "--version"],
        "rust": ["rustc", "--version"],
        "go": ["go", "version"],
        "php": ["php", "--version"],
        "elixir": ["elixir", "--version"],
        "erlang": [
            "erl", "-eval",
            "erlang:display(erlang:system_info(otp_release)), halt().",
            "-noshell",
        ],
        "dart": ["dart", "--version"],
        "flutter": ["flutter", "--version"],
        "deno": ["deno", "--version"],
        "bun": ["bun", "--version"],
        "stack": ["stack", "--version"],
        "terraform": ["terraform", "--version"],
        "docker": ["docker", "--version"],
        "bazel": ["bazel", "--version"],
    }

    package_managers = [
        name for name, cmd in package_manager_checks.items() if _check_command(cmd)
    ]
    runtimes = [
        name for name, cmd in runtime_checks.items() if _check_command(cmd)
    ]

    return {
        "package_managers": package_managers,
        "runtimes": runtimes,
    }


def detect_disk() -> dict[str, int | float]:
    """Detect disk usage for the root filesystem via ``df``.

    Returns a dict with keys: disk_total_bytes, disk_free_bytes, disk_used_percent.
    """
    total = 0
    free = 0
    used_pct = 0.0

    try:
        # -k gives output in 1K blocks; parse the root (/) filesystem line.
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
                # df -k columns: Filesystem 1K-blocks Used Available Use% Mounted
                if len(parts) >= 5:
                    total = int(parts[1]) * 1024
                    free = int(parts[3]) * 1024
                    used_pct_str = parts[4].rstrip("%")
                    try:
                        used_pct = float(used_pct_str)
                    except ValueError:
                        used_pct = 0.0
    except (FileNotFoundError, subprocess.SubprocessError, OSError, ValueError):
        pass

    return {
        "disk_total_bytes": total,
        "disk_free_bytes": free,
        "disk_used_percent": used_pct,
    }


def get_system_info() -> SystemInfo:
    """Combine all detection functions into a frozen SystemInfo dataclass."""
    os_info = detect_os()
    priv_info = detect_privileges()
    tool_info = detect_tools()
    disk_info = detect_disk()

    return SystemInfo(
        os_name=os_info["os_name"],
        os_version=os_info["os_version"],
        cpu_arch=os_info["cpu_arch"],
        hostname=os_info["hostname"],
        username=os_info["username"],
        is_root=priv_info["is_root"],
        has_sudo=priv_info["has_sudo"],
        package_managers=tuple(tool_info["package_managers"]),
        runtimes=tuple(tool_info["runtimes"]),
        disk_total_bytes=disk_info["disk_total_bytes"],
        disk_free_bytes=disk_info["disk_free_bytes"],
        disk_used_percent=disk_info["disk_used_percent"],
    )
