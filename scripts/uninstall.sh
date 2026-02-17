#!/usr/bin/env bash
# =============================================================================
# uninstall.sh - Remove yj-devdrive CLI, plugins, and services
# =============================================================================
set -uo pipefail

BIN_DIR="$HOME/bin"
XBAR_DIR="$HOME/Library/Application Support/xbar/plugins"
SERVICES_DIR="$HOME/Library/Services"

echo "Uninstalling yj-devdrive..."

# Remove CLI symlinks
for script in dtf btau devdrive; do
    dst="${BIN_DIR}/${script}"
    if [ -L "$dst" ]; then
        rm -f "$dst"
        echo "  Removed $dst"
    fi
done

# Remove zsh completions
ZSH_COMP_DIR="${ZDOTDIR:-$HOME}/.zsh/completions"
for name in _dtf _btau; do
    dst="${ZSH_COMP_DIR}/${name}"
    if [ -L "$dst" ]; then
        rm -f "$dst"
        echo "  Removed $dst"
    fi
done

# Remove xbar plugins
for plugin in dtf-menubar.30m.py devdrive-status.5m.py; do
    dst="${XBAR_DIR}/${plugin}"
    if [ -L "$dst" ] || [ -f "$dst" ]; then
        rm -f "$dst"
        echo "  Removed $dst"
    fi
done

# Remove Automator services
for service in "DTF Cleanup" "Back Up to DevDrive" "Migrate to DevDrive"; do
    dst="${SERVICES_DIR}/${service}.workflow"
    if [ -d "$dst" ]; then
        rm -rf "$dst"
        echo "  Removed $dst"
    fi
done

# Uninstall pip package
pip3 uninstall -y yj-devdrive 2>/dev/null || true

echo ""
echo "Uninstall complete."
echo "Note: ~/.config/btau/ and the yj-devdrive source directory were NOT removed."
echo "To remove hooks from Claude Code, edit ~/.claude/settings.json manually."
