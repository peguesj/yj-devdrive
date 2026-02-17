#!/usr/bin/env python3
"""
DTF - Delete Temp Files
A comprehensive development cache cleaner with TUI interface
"""

import curses
import os
import shutil
import subprocess
import argparse
import time
import logging
import syslog
import socket
from pathlib import Path
from typing import List, Tuple, Dict, Optional
from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor, as_completed
import signal
import sys
from datetime import datetime
from enum import Enum
import threading
import platform
import getpass
import pwd

class LogLevel(Enum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"

class LogContext(Enum):
    SCAN = "SCAN"
    CLEAN = "CLEAN"
    INIT = "INIT"
    UI = "UI"
    COMMAND = "COMMAND"
    PATH = "PATH"

@dataclass
class SystemInfo:
    os_name: str = ""
    os_version: str = ""
    cpu_arch: str = ""
    hostname: str = ""
    username: str = ""
    is_root: bool = False
    has_sudo: bool = False
    package_managers: List[str] = field(default_factory=list)
    runtimes: List[str] = field(default_factory=list)

@dataclass
class ProgressInfo:
    current: int = 0
    total: int = 0
    percentage: float = 0.0
    current_item: str = ""
    category: str = ""
    operation: str = ""

@dataclass
class CacheCategory:
    name: str
    description: str
    paths: List[str]
    commands: List[str]
    color: int
    selected: bool = True
    size: int = 0
    file_count: int = 0
    cleaning_progress: ProgressInfo = field(default_factory=ProgressInfo)

class SystemDetector:
    """Detect system information and available tools"""
    
    def __init__(self):
        self.info = SystemInfo()
        self.detect_system()
        self.detect_privileges()
        self.detect_tools()
    
    def detect_system(self):
        """Detect OS, version, and CPU architecture"""
        self.info.os_name = platform.system().lower()
        self.info.os_version = platform.release()
        self.info.cpu_arch = platform.machine()
        self.info.hostname = socket.gethostname()
        self.info.username = getpass.getuser()
        
        # Get detailed OS info
        if self.info.os_name == "darwin":
            try:
                result = subprocess.run(["sw_vers", "-productVersion"], 
                                      capture_output=True, text=True)
                if result.returncode == 0:
                    self.info.os_version = f"macOS {result.stdout.strip()}"
            except:
                pass
        elif self.info.os_name == "linux":
            try:
                with open("/etc/os-release") as f:
                    for line in f:
                        if line.startswith("PRETTY_NAME="):
                            self.info.os_version = line.split("=")[1].strip().strip('"')
                            break
            except:
                pass
    
    def detect_privileges(self):
        """Check if running as root or has sudo access"""
        self.info.is_root = os.geteuid() == 0
        
        if not self.info.is_root:
            try:
                # Check if user can sudo without password
                result = subprocess.run(["sudo", "-n", "true"], 
                                      capture_output=True, stderr=subprocess.DEVNULL)
                self.info.has_sudo = result.returncode == 0
                
                if not self.info.has_sudo:
                    # Check if user is in sudoers at all
                    result = subprocess.run(["sudo", "-l"], 
                                          capture_output=True, stderr=subprocess.DEVNULL)
                    self.info.has_sudo = result.returncode == 0
            except:
                self.info.has_sudo = False
    
    def detect_tools(self):
        """Detect installed package managers and runtimes"""
        # Package managers
        package_managers = {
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
        
        for name, cmd in package_managers.items():
            if self._check_command(cmd):
                self.info.package_managers.append(name)
        
        # Runtimes
        runtimes = {
            "python": ["python3", "--version"],
            "node": ["node", "--version"],
            "ruby": ["ruby", "--version"],
            "java": ["java", "-version"],
            "dotnet": ["dotnet", "--version"],
            "rust": ["rustc", "--version"],
            "go": ["go", "version"],
            "php": ["php", "--version"],
            "elixir": ["elixir", "--version"],
            "erlang": ["erl", "-eval", "erlang:display(erlang:system_info(otp_release)), halt().", "-noshell"],
            "dart": ["dart", "--version"],
            "flutter": ["flutter", "--version"],
            "deno": ["deno", "--version"],
            "bun": ["bun", "--version"],
            "stack": ["stack", "--version"],
            "terraform": ["terraform", "--version"],
            "docker": ["docker", "--version"],
            "bazel": ["bazel", "--version"],
        }
        
        for name, cmd in runtimes.items():
            if self._check_command(cmd):
                self.info.runtimes.append(name)
    
    def _check_command(self, cmd: List[str]) -> bool:
        """Check if a command is available"""
        try:
            result = subprocess.run(cmd, capture_output=True)
            return result.returncode == 0 or result.returncode == 1  # Some tools return 1 for version
        except (FileNotFoundError, subprocess.SubprocessError):
            return False
    
    def request_sudo(self, reason: str = "perform cleanup operations") -> bool:
        """Request sudo privileges if needed"""
        if self.info.is_root:
            return True
        
        if not self.info.has_sudo:
            print(f"⚠️  This operation requires elevated privileges to {reason}")
            print("Please run with sudo: sudo python3 dtf.py")
            return False
        
        print(f"🔐 Requesting sudo privileges to {reason}...")
        try:
            result = subprocess.run(["sudo", "-v"], capture_output=True)
            return result.returncode == 0
        except:
            return False

class DTFLogger:
    def __init__(self, namespace: str = "DTF", log_file: Optional[str] = None):
        self.namespace = namespace
        self.hostname = socket.gethostname()
        self.pid = os.getpid()
        self.log_file = log_file or f"/tmp/dtf_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
        
        # Setup file logging
        logging.basicConfig(
            level=logging.DEBUG,
            format='%(message)s',
            handlers=[
                logging.FileHandler(self.log_file),
                logging.StreamHandler(sys.stdout) if os.getenv("DTF_DEBUG") else logging.NullHandler()
            ]
        )
        self.logger = logging.getLogger(self.namespace)
        
    def format_syslog(self, level: LogLevel, context: LogContext, scope: str, 
                      message: str, progress: Optional[ProgressInfo] = None) -> str:
        """Format message in syslog RFC 5424 format with extended fields"""
        timestamp = datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%S.%fZ')
        facility = 16  # Local0
        severity = {
            LogLevel.DEBUG: 7,
            LogLevel.INFO: 6,
            LogLevel.WARNING: 4,
            LogLevel.ERROR: 3,
            LogLevel.CRITICAL: 2
        }.get(level, 6)
        
        priority = facility * 8 + severity
        
        # Build structured data
        structured_data = f"[{self.namespace}@32473 context=\"{context.value}\" scope=\"{scope}\""
        
        if progress:
            structured_data += f' progress="{progress.current}/{progress.total}"'
            structured_data += f' percentage="{progress.percentage:.1f}"'
            if progress.current_item:
                structured_data += f' item="{progress.current_item[:50]}"'
            if progress.category:
                structured_data += f' category="{progress.category}"'
            if progress.operation:
                structured_data += f' operation="{progress.operation}"'
        
        structured_data += "]"
        
        # RFC 5424 format
        return f"<{priority}>1 {timestamp} {self.hostname} {self.namespace} {self.pid} - {structured_data} {message}"
    
    def log(self, level: LogLevel, context: LogContext, scope: str, 
            message: str, progress: Optional[ProgressInfo] = None):
        """Log a message with context and optional progress"""
        formatted = self.format_syslog(level, context, scope, message, progress)
        self.logger.log(
            getattr(logging, level.value, logging.INFO),
            formatted
        )
        return formatted

class DTF:
    def __init__(self, dry_run=False, force=False, auto=False, log_file=None):
        self.dry_run = dry_run
        self.force = force
        self.auto = auto
        self.home = Path.home()
        self.cwd = Path.cwd()
        self.system = SystemDetector()
        self.logger = DTFLogger(log_file=log_file)
        self.categories = self._init_categories()
        self.current_selection = 0
        self.log_messages = []
        self.cleaning_in_progress = False
        self.stats = {"total_size": 0, "total_files": 0}
        self.global_progress = ProgressInfo()
        self.progress_lock = threading.Lock()
        
        self.logger.log(LogLevel.INFO, LogContext.INIT, "main", 
                       f"DTF initialized - dry_run={dry_run}, force={force}, auto={auto}")
        self.logger.log(LogLevel.INFO, LogContext.INIT, "system", 
                       f"System: {self.system.info.os_version} ({self.system.info.cpu_arch}) - User: {self.system.info.username}")
        self.logger.log(LogLevel.INFO, LogContext.INIT, "tools", 
                       f"Package managers: {', '.join(self.system.info.package_managers)}")
        self.logger.log(LogLevel.INFO, LogContext.INIT, "runtimes", 
                       f"Runtimes: {', '.join(self.system.info.runtimes)}")
        
    def _init_categories(self) -> List[CacheCategory]:
        """Initialize cache categories with their cleanup paths and commands"""
        categories = []
        
        # Python caches
        categories.extend([
            CacheCategory(
                "Python",
                "Python caches (__pycache__, *.pyc, *.pyo, pip)",
                [
                    f"{self.cwd}/**/__pycache__",
                    f"{self.cwd}/**/*.pyc",
                    f"{self.cwd}/**/*.pyo",
                    f"{self.cwd}/**/*.pyd",
                    f"{self.cwd}/**/.pytest_cache",
                    f"{self.cwd}/**/.mypy_cache",
                    f"{self.cwd}/**/.ruff_cache",
                    f"{self.cwd}/**/.coverage",
                    f"{self.cwd}/**/.tox",
                    f"{self.cwd}/**/.nox",
                    f"{self.cwd}/**/htmlcov",
                    f"{self.cwd}/**/.eggs",
                    f"{self.cwd}/**/*.egg-info",
                    f"{self.home}/.cache/pip",
                    f"{self.home}/Library/Caches/pip",
                    f"{self.home}/Library/Caches/pip-tools",
                ],
                ["pip cache purge"],
                curses.COLOR_YELLOW
            ),
            CacheCategory(
                "Node/NPM",
                "Node modules and npm/yarn/pnpm caches",
                [
                    f"{self.cwd}/**/node_modules",
                    f"{self.cwd}/**/.parcel-cache",
                    f"{self.cwd}/**/.vite",
                    f"{self.cwd}/**/.turbo",
                    f"{self.home}/.npm",
                    f"{self.home}/.cache/yarn",
                    f"{self.home}/Library/Caches/yarn",
                ],
                ["npm cache clean --force", "yarn cache clean", "pnpm store prune"],
                curses.COLOR_GREEN
            ),
            CacheCategory(
                "Build Artifacts",
                "Build, dist, and target directories",
                [
                    f"{self.cwd}/**/dist",
                    f"{self.cwd}/**/build",
                    f"{self.cwd}/**/target",
                    f"{self.cwd}/**/.next",
                    f"{self.cwd}/**/.nuxt",
                    f"{self.cwd}/**/.cache",
                    f"{self.cwd}/**/.output",
                ],
                [],
                curses.COLOR_BLUE
            ),
            CacheCategory(
                "Rust/Cargo",
                "Rust compilation and cargo caches",
                [
                    f"{self.home}/.cargo/registry/cache",
                    f"{self.home}/.cargo/registry/index",
                    f"{self.home}/.cargo/git",
                    f"{self.cwd}/**/target",
                ],
                ["cargo clean"],
                curses.COLOR_RED
            ),
            CacheCategory(
                "Go",
                "Go module and build caches",
                [
                    f"{self.home}/go/pkg/mod/cache",
                ],
                ["go clean -cache -modcache -testcache"],
                curses.COLOR_CYAN
            ),
            CacheCategory(
                "Java/JVM",
                "Maven, Gradle, and JVM caches",
                [
                    f"{self.home}/.m2/repository",
                    f"{self.home}/.gradle/caches",
                    f"{self.cwd}/**/.gradle",
                    f"{self.cwd}/**/gradle-cache",
                ],
                [],
                curses.COLOR_MAGENTA
            ),
            CacheCategory(
                "Ruby",
                "Ruby gem and bundler caches",
                [
                    f"{self.home}/.bundle/cache",
                    f"{self.home}/.gem",
                ],
                ["bundle clean --force"],
                curses.COLOR_RED
            ),
            CacheCategory(
                "Docker",
                "Docker images, containers, and volumes",
                [],
                ["docker system prune -af --volumes"],
                curses.COLOR_BLUE
            ),
            CacheCategory(
                "IDE",
                "IDE and editor caches",
                [
                    f"{self.home}/Library/Caches/JetBrains",
                    f"{self.home}/Library/Caches/Code",
                    f"{self.home}/.vscode/extensions/.cache",
                    f"{self.cwd}/**/.idea",
                    f"{self.cwd}/**/.vscode",
                    f"{self.cwd}/**/.eslintcache",
                    f"{self.cwd}/**/.stylelintcache",
                    f"{self.cwd}/**/.sass-cache",
                ],
                [],
                curses.COLOR_CYAN
            ),
            CacheCategory(
                "System",
                "OS-specific temp files and caches",
                [
                    f"{self.cwd}/**/.DS_Store",
                    f"{self.cwd}/**/*.log",
                    f"{self.cwd}/**/*.tmp",
                    f"{self.cwd}/**/*.temp",
                    f"{self.cwd}/**/*.swp",
                    f"{self.cwd}/**/*.swo",
                    f"{self.cwd}/**/*~",
                    "/tmp/pip-*",
                    "/tmp/npm-*",
                    "/tmp/yarn-*",
                ],
                ["brew cleanup --prune=all"] if sys.platform == "darwin" else [],
                curses.COLOR_WHITE
            ),
            CacheCategory(
                "IaC",
                "Infrastructure as Code caches",
                [
                    f"{self.cwd}/**/.terraform",
                    f"{self.cwd}/**/.serverless",
                    f"{self.cwd}/**/.pulumi",
                ],
                [],
                curses.COLOR_MAGENTA
            ),
            CacheCategory(
                "Pre-commit",
                "Pre-commit and git hook caches",
                [
                    f"{self.home}/.cache/pre-commit",
                    f"{self.home}/Library/Caches/pre-commit",
                ],
                [],
                curses.COLOR_YELLOW
            ),
        ])
        
        # Add runtime-specific categories based on detected tools
        
        # asdf version manager
        if "asdf" in self.system.info.package_managers:
            categories.append(CacheCategory(
                "asdf",
                "asdf version manager caches and shims",
                [
                    f"{self.home}/.asdf/shims",
                    f"{self.home}/.asdf/tmp",
                    f"{self.home}/.asdf/downloads",
                ],
                ["asdf plugin-list | xargs -I {} asdf plugin-remove {}"],
                curses.COLOR_MAGENTA
            ))
        
        # Elixir/Phoenix/Erlang
        if "elixir" in self.system.info.runtimes or "erlang" in self.system.info.runtimes:
            categories.append(CacheCategory(
                "Elixir/Phoenix",
                "Elixir, Phoenix, and Erlang build artifacts",
                [
                    f"{self.cwd}/**/_build",
                    f"{self.cwd}/**/deps",
                    f"{self.cwd}/**/.elixir_ls",
                    f"{self.cwd}/**/erl_crash.dump",
                    f"{self.cwd}/**/.fetch",
                    f"{self.cwd}/**/priv/static/cache_manifest.json",
                    f"{self.home}/.hex",
                    f"{self.home}/.mix",
                ],
                ["mix deps.clean --all", "mix clean"],
                curses.COLOR_MAGENTA
            ))
        
        # Conda/Anaconda
        if "conda" in self.system.info.package_managers:
            categories.append(CacheCategory(
                "Conda",
                "Conda/Anaconda package and environment caches",
                [
                    f"{self.home}/.conda/pkgs",
                    f"{self.home}/anaconda3/pkgs",
                    f"{self.home}/miniconda3/pkgs",
                    f"{self.home}/.conda/envs/*/conda-meta",
                ],
                ["conda clean --all --yes"],
                curses.COLOR_GREEN
            ))
        
        # PHP/Composer
        if "php" in self.system.info.runtimes or "composer" in self.system.info.package_managers:
            categories.append(CacheCategory(
                "PHP/Composer",
                "PHP Composer dependencies and caches",
                [
                    f"{self.cwd}/**/vendor",
                    f"{self.home}/.composer/cache",
                    f"{self.home}/.cache/composer",
                ],
                ["composer clear-cache"],
                curses.COLOR_BLUE
            ))
        
        # CocoaPods (iOS/macOS development)
        if "pod" in self.system.info.package_managers or self.system.info.os_name == "darwin":
            categories.append(CacheCategory(
                "CocoaPods",
                "iOS/macOS CocoaPods dependencies",
                [
                    f"{self.cwd}/**/Pods",
                    f"{self.cwd}/**/Podfile.lock",
                    f"{self.home}/Library/Caches/CocoaPods",
                ],
                ["pod cache clean --all"],
                curses.COLOR_RED
            ))
        
        # Flutter/Dart
        if "flutter" in self.system.info.runtimes or "dart" in self.system.info.runtimes:
            categories.append(CacheCategory(
                "Flutter/Dart",
                "Flutter and Dart build artifacts",
                [
                    f"{self.cwd}/**/.dart_tool",
                    f"{self.cwd}/**/build",
                    f"{self.cwd}/**/.packages",
                    f"{self.cwd}/**/.flutter-plugins",
                    f"{self.cwd}/**/.flutter-plugins-dependencies",
                    f"{self.home}/.pub-cache",
                ],
                ["flutter clean", "dart pub cache clean"],
                curses.COLOR_CYAN
            ))
        
        # Gradle/Android
        if "java" in self.system.info.runtimes or Path(f"{self.home}/Library/Android").exists():
            categories.append(CacheCategory(
                "Android/Gradle",
                "Android and Gradle build caches",
                [
                    f"{self.cwd}/**/.gradle",
                    f"{self.cwd}/**/build",
                    f"{self.home}/.gradle/caches",
                    f"{self.home}/.gradle/wrapper",
                    f"{self.home}/Library/Android/sdk/.temp",
                    f"{self.home}/.android/cache",
                    f"{self.home}/.android/build-cache",
                ],
                ["gradle clean", "gradle cleanBuildCache"],
                curses.COLOR_GREEN
            ))
        
        # Bazel
        if "bazel" in self.system.info.runtimes:
            categories.append(CacheCategory(
                "Bazel",
                "Bazel build artifacts and caches",
                [
                    f"{self.cwd}/**/bazel-*",
                    f"{self.home}/.cache/bazel",
                ],
                ["bazel clean --expunge"],
                curses.COLOR_YELLOW
            ))
        
        # Haskell Stack/Cabal
        if "stack" in self.system.info.runtimes:
            categories.append(CacheCategory(
                "Haskell",
                "Stack and Cabal build artifacts",
                [
                    f"{self.cwd}/**/.stack-work",
                    f"{self.cwd}/**/dist-newstyle",
                    f"{self.home}/.stack",
                    f"{self.home}/.cabal/packages",
                    f"{self.home}/.cabal/store",
                ],
                ["stack clean", "cabal clean"],
                curses.COLOR_MAGENTA
            ))
        
        # Deno
        if "deno" in self.system.info.runtimes:
            categories.append(CacheCategory(
                "Deno",
                "Deno cache and compiled files",
                [
                    f"{self.home}/.deno",
                    f"{self.home}/.cache/deno",
                    f"{os.getenv('DENO_DIR', f'{self.home}/.cache/deno')}",
                ],
                ["deno cache --reload"],
                curses.COLOR_BLUE
            ))
        
        # Bun
        if "bun" in self.system.info.runtimes:
            categories.append(CacheCategory(
                "Bun",
                "Bun package cache and temp files",
                [
                    f"{self.home}/.bun/install/cache",
                    f"{self.cwd}/**/node_modules",
                    f"{self.cwd}/**/.bun",
                ],
                ["bun pm cache rm"],
                curses.COLOR_YELLOW
            ))
        
        # Poetry (Python)
        if "poetry" in self.system.info.package_managers:
            categories.append(CacheCategory(
                "Poetry",
                "Poetry virtual environments and caches",
                [
                    f"{self.home}/Library/Caches/pypoetry",
                    f"{self.home}/.cache/pypoetry",
                    f"{self.cwd}/**/.venv",
                ],
                ["poetry cache clear --all pypi"],
                curses.COLOR_BLUE
            ))
        
        # Terraform
        if "terraform" in self.system.info.runtimes:
            categories.append(CacheCategory(
                "Terraform",
                "Terraform plugins and state backups",
                [
                    f"{self.cwd}/**/.terraform",
                    f"{self.cwd}/**/.terraform.lock.hcl",
                    f"{self.cwd}/**/terraform.tfstate.backup",
                    f"{self.cwd}/**/*.tfstate.*.backup",
                    f"{self.home}/.terraform.d/plugin-cache",
                ],
                [],
                curses.COLOR_MAGENTA
            ))
        
        # Nix
        if "nix" in self.system.info.package_managers:
            categories.append(CacheCategory(
                "Nix",
                "Nix store garbage and result symlinks",
                [
                    f"{self.cwd}/**/result",
                    f"{self.cwd}/**/result-*",
                ],
                ["nix-collect-garbage -d"],
                curses.COLOR_CYAN
            ))
        
        return categories
    
    def get_size(self, path: Path) -> Tuple[int, int]:
        """Get size and file count for a path"""
        total_size = 0
        file_count = 0
        
        try:
            if path.is_file():
                return path.stat().st_size, 1
            elif path.is_dir():
                for item in path.rglob("*"):
                    if item.is_file():
                        try:
                            total_size += item.stat().st_size
                            file_count += 1
                        except:
                            pass
        except:
            pass
            
        return total_size, file_count
    
    def scan_caches(self):
        """Scan all cache directories to calculate sizes"""
        self.log("Scanning cache directories...")
        self.logger.log(LogLevel.INFO, LogContext.SCAN, "start", "Starting cache scan")
        
        total_categories = len(self.categories)
        
        for idx, category in enumerate(self.categories, 1):
            progress = ProgressInfo(
                current=idx,
                total=total_categories,
                percentage=(idx / total_categories) * 100,
                category=category.name,
                operation="scanning"
            )
            
            self.logger.log(LogLevel.DEBUG, LogContext.SCAN, f"category.{category.name}", 
                          f"Scanning category [{idx}/{total_categories}]", progress)
            
            category.size = 0
            category.file_count = 0
            path_count = len(category.paths)
            
            for path_idx, path_pattern in enumerate(category.paths, 1):
                path_progress = ProgressInfo(
                    current=path_idx,
                    total=path_count,
                    percentage=(path_idx / path_count) * 100,
                    current_item=path_pattern,
                    category=category.name,
                    operation="scanning_path"
                )
                
                # Handle glob patterns
                if "*" in path_pattern:
                    base = path_pattern.split("*")[0]
                    if Path(base).exists():
                        for path in Path("/").glob(path_pattern.lstrip("/")):
                            size, count = self.get_size(path)
                            category.size += size
                            category.file_count += count
                            self.logger.log(LogLevel.DEBUG, LogContext.SCAN, f"path.{category.name}", 
                                          f"Found {self.format_size(size)} in {count} files at {path}", path_progress)
                else:
                    path = Path(path_pattern)
                    if path.exists():
                        size, count = self.get_size(path)
                        category.size += size
                        category.file_count += count
                        self.logger.log(LogLevel.DEBUG, LogContext.SCAN, f"path.{category.name}", 
                                      f"Found {self.format_size(size)} in {count} files at {path}", path_progress)
            
            self.logger.log(LogLevel.INFO, LogContext.SCAN, f"category.{category.name}", 
                          f"Category total: {self.format_size(category.size)} in {category.file_count} files", progress)
        
        self.stats["total_size"] = sum(cat.size for cat in self.categories if cat.selected)
        self.stats["total_files"] = sum(cat.file_count for cat in self.categories if cat.selected)
        
        self.logger.log(LogLevel.INFO, LogContext.SCAN, "complete", 
                       f"Scan complete: {self.format_size(self.stats['total_size'])} in {self.stats['total_files']} files")
    
    def format_size(self, size: int) -> str:
        """Format size in human-readable format"""
        for unit in ["B", "KB", "MB", "GB", "TB"]:
            if size < 1024.0:
                return f"{size:.1f} {unit}"
            size /= 1024.0
        return f"{size:.1f} PB"
    
    def log(self, message: str, level: LogLevel = LogLevel.INFO):
        """Add message to log for UI display"""
        timestamp = time.strftime("%H:%M:%S")
        
        # Add progress info if available
        with self.progress_lock:
            if self.global_progress.total > 0:
                progress_str = f"[{self.global_progress.current}/{self.global_progress.total}] {self.global_progress.percentage:.1f}% "
                self.log_messages.append(f"[{timestamp}] {progress_str}{message}")
            else:
                self.log_messages.append(f"[{timestamp}] {message}")
        
        if len(self.log_messages) > 100:
            self.log_messages.pop(0)
    
    def clean_path_with_sudo(self, path: str, category: str = "") -> bool:
        """Clean a path that requires sudo privileges"""
        if not self.system.request_sudo(f"clean {path}"):
            return False
        
        try:
            if self.dry_run:
                self.log(f"[DRY RUN] Would delete with sudo: {path}")
                return True
            
            path_obj = Path(path)
            if path_obj.exists():
                if path_obj.is_file():
                    subprocess.run(["sudo", "rm", "-f", str(path_obj)], check=True)
                elif path_obj.is_dir():
                    subprocess.run(["sudo", "rm", "-rf", str(path_obj)], check=True)
                self.log(f"Deleted with sudo: {path}")
                return True
        except subprocess.CalledProcessError as e:
            self.log(f"Error cleaning with sudo {path}: {e}")
            return False
        return False
    
    def clean_path(self, path: str, category: str = "", progress: Optional[ProgressInfo] = None) -> bool:
        """Clean a single path with detailed logging"""
        path_obj = Path(path)
        
        try:
            if "*" in path:
                # Handle glob patterns
                base = path.split("*")[0]
                if Path(base).exists():
                    paths_to_clean = list(Path("/").glob(path.lstrip("/")))
                    total_paths = len(paths_to_clean)
                    
                    for idx, p in enumerate(paths_to_clean, 1):
                        item_progress = ProgressInfo(
                            current=idx,
                            total=total_paths,
                            percentage=(idx / total_paths) * 100,
                            current_item=str(p),
                            category=category,
                            operation="deleting_glob"
                        )
                        
                        if self.dry_run:
                            self.log(f"[DRY RUN] Would delete: {p}")
                            self.logger.log(LogLevel.INFO, LogContext.PATH, f"dryrun.{category}", 
                                          f"Would delete: {p}", item_progress)
                        else:
                            if p.is_file():
                                p.unlink()
                            elif p.is_dir():
                                shutil.rmtree(p, ignore_errors=True)
                            self.log(f"Deleted: {p}")
                            self.logger.log(LogLevel.INFO, LogContext.PATH, f"delete.{category}", 
                                          f"Deleted: {p}", item_progress)
            else:
                if path_obj.exists():
                    if self.dry_run:
                        self.log(f"[DRY RUN] Would delete: {path_obj}")
                        self.logger.log(LogLevel.INFO, LogContext.PATH, f"dryrun.{category}", 
                                      f"Would delete: {path_obj}", progress)
                    else:
                        if path_obj.is_file():
                            path_obj.unlink()
                        elif path_obj.is_dir():
                            shutil.rmtree(path_obj, ignore_errors=True)
                        self.log(f"Deleted: {path_obj}")
                        self.logger.log(LogLevel.INFO, LogContext.PATH, f"delete.{category}", 
                                      f"Deleted: {path_obj}", progress)
            return True
        except Exception as e:
            self.log(f"Error cleaning {path}: {e}", LogLevel.ERROR)
            self.logger.log(LogLevel.ERROR, LogContext.PATH, f"error.{category}", 
                          f"Failed to clean {path}: {e}", progress)
            return False
    
    def run_command(self, command: str, category: str = "", progress: Optional[ProgressInfo] = None) -> bool:
        """Run a cleanup command with detailed logging"""
        try:
            if self.dry_run:
                self.log(f"[DRY RUN] Would run: {command}")
                self.logger.log(LogLevel.INFO, LogContext.COMMAND, f"dryrun.{category}", 
                              f"Would execute: {command}", progress)
            else:
                self.logger.log(LogLevel.DEBUG, LogContext.COMMAND, f"exec.{category}", 
                              f"Executing: {command}", progress)
                result = subprocess.run(command, shell=True, capture_output=True, text=True)
                if result.returncode == 0:
                    self.log(f"Executed: {command}")
                    self.logger.log(LogLevel.INFO, LogContext.COMMAND, f"success.{category}", 
                                  f"Successfully executed: {command}", progress)
                else:
                    self.log(f"Command failed: {command}")
                    self.logger.log(LogLevel.ERROR, LogContext.COMMAND, f"failed.{category}", 
                                  f"Command failed (exit {result.returncode}): {command}\nError: {result.stderr}", progress)
                    return False
            return True
        except Exception as e:
            self.log(f"Error running {command}: {e}")
            self.logger.log(LogLevel.ERROR, LogContext.COMMAND, f"error.{category}", 
                          f"Exception running {command}: {e}", progress)
            return False
    
    def clean_category(self, category: CacheCategory):
        """Clean all paths and run commands for a category with detailed progress"""
        if not category.selected:
            return
        
        self.log(f"Cleaning {category.name}...")
        self.logger.log(LogLevel.INFO, LogContext.CLEAN, f"start.{category.name}", 
                       f"Starting cleanup of {category.name}")
        
        total_operations = len(category.paths) + len(category.commands)
        current_op = 0
        
        # Update category progress
        category.cleaning_progress.total = total_operations
        category.cleaning_progress.category = category.name
        
        # Clean paths
        for path_idx, path in enumerate(category.paths, 1):
            current_op += 1
            progress = ProgressInfo(
                current=current_op,
                total=total_operations,
                percentage=(current_op / total_operations) * 100,
                current_item=path,
                category=category.name,
                operation=f"cleaning_path_{path_idx}"
            )
            
            category.cleaning_progress = progress
            
            # Update global progress
            with self.progress_lock:
                self.global_progress = progress
            
            self.logger.log(LogLevel.DEBUG, LogContext.CLEAN, f"path.{category.name}", 
                          f"Cleaning path [{path_idx}/{len(category.paths)}]: {path}", progress)
            self.clean_path(path, category.name, progress)
        
        # Run commands
        for cmd_idx, command in enumerate(category.commands, 1):
            current_op += 1
            progress = ProgressInfo(
                current=current_op,
                total=total_operations,
                percentage=(current_op / total_operations) * 100,
                current_item=command,
                category=category.name,
                operation=f"running_command_{cmd_idx}"
            )
            
            category.cleaning_progress = progress
            
            # Update global progress
            with self.progress_lock:
                self.global_progress = progress
            
            self.logger.log(LogLevel.DEBUG, LogContext.CLEAN, f"command.{category.name}", 
                          f"Running command [{cmd_idx}/{len(category.commands)}]: {command}", progress)
            self.run_command(command, category.name, progress)
        
        self.log(f"Finished cleaning {category.name}")
        self.logger.log(LogLevel.INFO, LogContext.CLEAN, f"complete.{category.name}", 
                       f"Completed cleanup of {category.name}")
    
    def clean_all(self):
        """Clean all selected categories with detailed progress tracking"""
        self.cleaning_in_progress = True
        self.logger.log(LogLevel.INFO, LogContext.CLEAN, "start", "Starting cleanup operation")
        
        self.scan_caches()
        
        selected_categories = [cat for cat in self.categories if cat.selected]
        total_categories = len(selected_categories)
        
        self.logger.log(LogLevel.INFO, LogContext.CLEAN, "overview", 
                       f"Cleaning {total_categories} categories with {self.stats['total_files']} files totaling {self.format_size(self.stats['total_size'])}")
        
        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = {}
            for idx, category in enumerate(selected_categories, 1):
                progress = ProgressInfo(
                    current=idx,
                    total=total_categories,
                    percentage=(idx / total_categories) * 100,
                    category=category.name,
                    operation="submitting_task"
                )
                self.logger.log(LogLevel.DEBUG, LogContext.CLEAN, "submit", 
                              f"Submitting cleanup task [{idx}/{total_categories}]: {category.name}", progress)
                futures[executor.submit(self.clean_category, category)] = category
            
            completed = 0
            for future in as_completed(futures):
                completed += 1
                category = futures[future]
                progress = ProgressInfo(
                    current=completed,
                    total=total_categories,
                    percentage=(completed / total_categories) * 100,
                    category=category.name,
                    operation="completed"
                )
                
                try:
                    future.result()
                    self.logger.log(LogLevel.INFO, LogContext.CLEAN, "task_complete", 
                                  f"Category cleaned [{completed}/{total_categories}]: {category.name}", progress)
                except Exception as e:
                    self.log(f"Error: {e}", LogLevel.ERROR)
                    self.logger.log(LogLevel.ERROR, LogContext.CLEAN, "task_error", 
                                  f"Failed to clean {category.name}: {e}", progress)
        
        self.cleaning_in_progress = False
        self.log("Cleanup completed!")
        self.logger.log(LogLevel.INFO, LogContext.CLEAN, "complete", "Cleanup operation completed successfully")
        
        # Rescan to update sizes
        self.scan_caches()
    
    def draw_header(self, stdscr, height, width):
        """Draw header with title and stats"""
        header = "🗑️  DTF - Delete Temp Files  🗑️"
        mode = "[DRY RUN]" if self.dry_run else "[LIVE]"
        stats = f"Selected: {self.format_size(self.stats['total_size'])} ({self.stats['total_files']} files)"
        
        stdscr.attron(curses.color_pair(5))
        stdscr.addstr(0, (width - len(header)) // 2, header)
        stdscr.addstr(0, width - len(mode) - 1, mode)
        stdscr.addstr(1, (width - len(stats)) // 2, stats)
        stdscr.attroff(curses.color_pair(5))
        
        stdscr.addstr(2, 0, "─" * width)
    
    def draw_sidebar(self, stdscr, height, width):
        """Draw sidebar with category list"""
        sidebar_width = 30
        content_start = 3
        content_height = height - 6
        
        # Draw sidebar border
        for i in range(content_start, height - 3):
            stdscr.addstr(i, sidebar_width, "│")
        
        # Draw categories
        for i, category in enumerate(self.categories):
            if i >= content_height:
                break
                
            y = content_start + i
            
            # Highlight current selection
            if i == self.current_selection:
                stdscr.attron(curses.A_REVERSE)
            
            # Draw checkbox and name
            checkbox = "[X]" if category.selected else "[ ]"
            name = category.name[:sidebar_width - 5]
            size = self.format_size(category.size)
            
            stdscr.attron(curses.color_pair(self.categories.index(category) % 7 + 1))
            line = f"{checkbox} {name}"
            stdscr.addstr(y, 1, line[:sidebar_width - 1])
            
            # Add size on the right
            if category.size > 0:
                size_str = f"({size})"
                if len(line) + len(size_str) + 2 < sidebar_width:
                    stdscr.addstr(y, sidebar_width - len(size_str) - 1, size_str)
            
            stdscr.attroff(curses.color_pair(self.categories.index(category) % 7 + 1))
            
            if i == self.current_selection:
                stdscr.attroff(curses.A_REVERSE)
        
        return sidebar_width + 1
    
    def draw_main(self, stdscr, height, width, main_x):
        """Draw main content area with logs and live progress"""
        content_start = 3
        content_height = height - 6
        main_width = width - main_x - 1
        
        # Draw description for selected category
        if 0 <= self.current_selection < len(self.categories):
            category = self.categories[self.current_selection]
            stdscr.attron(curses.color_pair(self.current_selection % 7 + 1))
            stdscr.addstr(content_start, main_x, f"► {category.name}")
            stdscr.attroff(curses.color_pair(self.current_selection % 7 + 1))
            stdscr.addstr(content_start + 1, main_x, category.description[:main_width])
            
            # Show category-specific progress if cleaning
            if category.cleaning_progress.total > 0:
                prog = category.cleaning_progress
                progress_str = f"Progress: [{prog.current}/{prog.total}] {prog.percentage:.1f}% - {prog.operation}"
                stdscr.attron(curses.color_pair(2))
                stdscr.addstr(content_start + 2, main_x, progress_str[:main_width - 1])
                stdscr.attroff(curses.color_pair(2))
            else:
                stdscr.addstr(content_start + 2, main_x, "─" * (main_width - 1))
        
        # Draw global progress bar if cleaning
        if self.cleaning_in_progress and self.global_progress.total > 0:
            prog = self.global_progress
            bar_y = content_start + 3
            bar_width = main_width - 20
            filled = int(bar_width * (prog.percentage / 100))
            bar = "[" + "=" * filled + " " * (bar_width - filled) + "]"
            progress_text = f"{bar} {prog.percentage:.1f}% [{prog.current}/{prog.total}]"
            
            stdscr.attron(curses.color_pair(5) | curses.A_BOLD)
            stdscr.addstr(bar_y, main_x, progress_text[:main_width - 1])
            stdscr.attroff(curses.color_pair(5) | curses.A_BOLD)
            log_start = content_start + 5
        else:
            log_start = content_start + 4
        
        # Draw log messages
        visible_logs = self.log_messages[-(content_height - (log_start - content_start)):]
        
        for i, message in enumerate(visible_logs):
            if log_start + i >= height - 3:
                break
            
            # Color code log messages
            if "[DRY RUN]" in message:
                stdscr.attron(curses.color_pair(3))
            elif "Error" in message:
                stdscr.attron(curses.color_pair(1))
            elif "Deleted" in message or "Executed" in message:
                stdscr.attron(curses.color_pair(2))
            elif any(x in message for x in ["[", "]", "%"]):  # Progress indicators
                stdscr.attron(curses.color_pair(6))
            else:
                stdscr.attron(curses.color_pair(7))
            
            stdscr.addstr(log_start + i, main_x, message[:main_width - 1])
            stdscr.attroff(curses.color_pair(1) | curses.color_pair(2) | curses.color_pair(3) | curses.color_pair(6) | curses.color_pair(7))
    
    def draw_footer(self, stdscr, height, width):
        """Draw footer with controls"""
        footer_y = height - 4
        stdscr.addstr(footer_y, 0, "─" * width)
        
        # Show system info
        system_info = f"{self.system.info.os_version} | {self.system.info.cpu_arch} | User: {self.system.info.username}"
        if self.system.info.is_root:
            system_info += " [ROOT]"
        elif self.system.info.has_sudo:
            system_info += " [SUDO]"
        stdscr.attron(curses.color_pair(7))
        stdscr.addstr(footer_y + 1, 2, system_info[:width - 4])
        stdscr.attroff(curses.color_pair(7))
        
        controls = [
            ("↑↓", "Navigate"),
            ("Space", "Toggle"),
            ("a", "Select All"),
            ("n", "Select None"),
            ("r", "Refresh"),
            ("Enter", "Clean"),
            ("q", "Quit"),
        ]
        
        control_str = "  ".join([f"{key}: {action}" for key, action in controls])
        stdscr.attron(curses.color_pair(5))
        stdscr.addstr(footer_y + 2, (width - len(control_str)) // 2, control_str[:width])
        stdscr.attroff(curses.color_pair(5))
        
        if self.cleaning_in_progress:
            status = "⚡ CLEANING IN PROGRESS... ⚡"
            stdscr.attron(curses.color_pair(3) | curses.A_BLINK)
            stdscr.addstr(footer_y + 3, (width - len(status)) // 2, status)
            stdscr.attroff(curses.color_pair(3) | curses.A_BLINK)
    
    def run_tui(self, stdscr):
        """Run the TUI interface"""
        curses.curs_set(0)
        stdscr.nodelay(True)
        stdscr.timeout(100)
        
        # Initialize colors
        curses.start_color()
        curses.init_pair(1, curses.COLOR_RED, curses.COLOR_BLACK)
        curses.init_pair(2, curses.COLOR_GREEN, curses.COLOR_BLACK)
        curses.init_pair(3, curses.COLOR_YELLOW, curses.COLOR_BLACK)
        curses.init_pair(4, curses.COLOR_BLUE, curses.COLOR_BLACK)
        curses.init_pair(5, curses.COLOR_MAGENTA, curses.COLOR_BLACK)
        curses.init_pair(6, curses.COLOR_CYAN, curses.COLOR_BLACK)
        curses.init_pair(7, curses.COLOR_WHITE, curses.COLOR_BLACK)
        
        # Initial scan
        self.scan_caches()
        
        while True:
            height, width = stdscr.getmaxyx()
            stdscr.clear()
            
            # Draw UI components
            self.draw_header(stdscr, height, width)
            main_x = self.draw_sidebar(stdscr, height, width)
            self.draw_main(stdscr, height, width, main_x)
            self.draw_footer(stdscr, height, width)
            
            stdscr.refresh()
            
            # Handle input
            try:
                key = stdscr.getch()
                
                if key == ord('q'):
                    break
                elif key == curses.KEY_UP:
                    self.current_selection = max(0, self.current_selection - 1)
                elif key == curses.KEY_DOWN:
                    self.current_selection = min(len(self.categories) - 1, self.current_selection + 1)
                elif key == ord(' '):
                    if 0 <= self.current_selection < len(self.categories):
                        cat = self.categories[self.current_selection]
                        cat.selected = not cat.selected
                        self.scan_caches()
                elif key == ord('a'):
                    for cat in self.categories:
                        cat.selected = True
                    self.scan_caches()
                elif key == ord('n'):
                    for cat in self.categories:
                        cat.selected = False
                    self.scan_caches()
                elif key == ord('r'):
                    self.scan_caches()
                elif key == ord('\n') and not self.cleaning_in_progress:
                    if self.force or self.confirm_clean(stdscr):
                        self.clean_all()
            except:
                pass
    
    def confirm_clean(self, stdscr) -> bool:
        """Show confirmation dialog"""
        height, width = stdscr.getmaxyx()
        
        if self.dry_run:
            return True
        
        msg = "Are you sure you want to clean selected caches? (y/N)"
        stdscr.attron(curses.color_pair(3))
        stdscr.addstr(height // 2, (width - len(msg)) // 2, msg)
        stdscr.attroff(curses.color_pair(3))
        stdscr.refresh()
        
        stdscr.nodelay(False)
        key = stdscr.getch()
        stdscr.nodelay(True)
        
        return key in [ord('y'), ord('Y')]
    
    def run_auto(self):
        """Run in automatic mode"""
        print("🚀 DTF - Running in AUTO mode")
        print("-" * 60)
        print(f"System: {self.system.info.os_version} ({self.system.info.cpu_arch})")
        print(f"User: {self.system.info.username} {'[ROOT]' if self.system.info.is_root else '[SUDO]' if self.system.info.has_sudo else ''}")
        print(f"Tools: {len(self.system.info.package_managers)} package managers, {len(self.system.info.runtimes)} runtimes detected")
        print("-" * 60)
        
        self.scan_caches()
        
        print(f"Found {self.format_size(self.stats['total_size'])} in {self.stats['total_files']} files")
        print("-" * 50)
        
        for category in self.categories:
            if category.size > 0:
                print(f"  {category.name}: {self.format_size(category.size)} ({category.file_count} files)")
        
        print("-" * 50)
        
        if not self.dry_run and not self.force:
            response = input("Proceed with cleanup? (y/N): ")
            if response.lower() != 'y':
                print("Cleanup cancelled.")
                return
        
        self.clean_all()
        
        print("-" * 50)
        print("✅ Cleanup completed!")
        
        # Print summary
        self.scan_caches()
        print(f"Freed approximately {self.format_size(self.stats['total_size'])}")

def signal_handler(sig, frame):
    """Handle Ctrl+C gracefully"""
    print("\n\n👋 DTF - Cleanup interrupted!")
    sys.exit(0)

def main():
    signal.signal(signal.SIGINT, signal_handler)
    
    parser = argparse.ArgumentParser(
        description="DTF - Delete Temp Files: Comprehensive development cache cleaner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  dtf                  # Run interactive TUI
  dtf --auto           # Run automatic cleanup with confirmation
  dtf --auto --force   # Run automatic cleanup without confirmation
  dtf --dry-run        # Show what would be deleted without deleting
  dtf --auto --dry-run # Automatic dry run to see what would be cleaned
  dtf --log /tmp/dtf.log  # Specify custom log file location
  
Environment Variables:
  DTF_DEBUG=1          # Enable debug output to stdout
        """
    )
    
    parser.add_argument(
        "--auto", "-a",
        action="store_true",
        help="Run in automatic mode (no TUI)"
    )
    
    parser.add_argument(
        "--force", "-f",
        action="store_true",
        help="Skip confirmation prompts"
    )
    
    parser.add_argument(
        "--dry-run", "-d",
        action="store_true",
        help="Show what would be deleted without actually deleting"
    )
    
    parser.add_argument(
        "--log", "-l",
        type=str,
        help="Path to log file (default: /tmp/dtf_TIMESTAMP.log)"
    )
    
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable verbose logging to stdout"
    )
    
    args = parser.parse_args()
    
    # Set debug env var if verbose
    if args.verbose:
        os.environ["DTF_DEBUG"] = "1"
    
    dtf = DTF(dry_run=args.dry_run, force=args.force, auto=args.auto, log_file=args.log)
    
    # Print log file location
    print(f"📝 Logging to: {dtf.logger.log_file}")
    
    if args.auto:
        dtf.run_auto()
    else:
        curses.wrapper(dtf.run_tui)

if __name__ == "__main__":
    main()