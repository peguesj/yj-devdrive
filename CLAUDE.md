# YJ DevDrive - Project Instructions

## Overview
DTF + BTAU unified tool ecosystem for developer cache cleanup and external volume management.

## Project Structure
- `dtf/` - DTF core engine (types, registry, discovery, planner, executor, reporter, pipeline)
- `btau/` - BTAU core engine (volumes, sparse, devdrive, backup, sync, manifest, safety)
- `cli/` - Bash CLI entrypoints (dtf, btau, devdrive)
- `tui/` - Curses TUI
- `textual_ui/` - Textual rich TUI
- `native_ui/` - rumps menubar + PyObjC/AppKit window app
- `menubar/` - xbar plugins
- `hooks/` - Claude Code hooks
- `services/` - Automator Quick Actions
- `tests/` - pytest test suite
- `legacy/` - Archived original tools (dtf.py, dtf.d, dtf.sh)

## Architecture
- **Functional core**: types, registry, discovery, planner, reporter are pure (no side effects)
- **Side-effect boundary**: executor.py is the only module that deletes files or runs commands
- **YAML-driven categories**: 26 category files in dtf/categories/ validated against _schema.json
- **7 delivery surfaces**: CLI, curses TUI, Textual TUI, xbar, rumps, PyObjC, Claude hooks + Automator

## Key Commands
```bash
dtf scan                    # Scan cache sizes
dtf clean --force           # Clean safe caches
dtf status                  # Disk overview
dtf --tui                   # Curses TUI
dtf --textual               # Textual TUI
btau discover               # List volumes
devdrive mount              # Mount unified 900DEVELOPER
python3 -m pytest tests/ -v # Run tests
```

## Dev Server Port
N/A (CLI tool, no server)

## Dependencies
- Python 3.11+
- click, textual, pyyaml, jsonschema (core)
- rumps (optional: native menubar)
- pyobjc-framework-Cocoa (optional: native window)
- pytest, pytest-mock (dev)
