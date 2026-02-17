#!/usr/bin/env bash
# =============================================================================
# install.sh - Unified installer for yj-devdrive (DTF + BTAU)
# =============================================================================
set -uo pipefail

DEVDRIVE_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN_DIR="$HOME/bin"
XBAR_DIR="$HOME/Library/Application Support/xbar/plugins"
SERVICES_DIR="$HOME/Library/Services"
CONFIG_DIR="$HOME/.config/btau"

echo "========================================"
echo "  yj-devdrive installer"
echo "  DTF + BTAU Unified Tool Ecosystem"
echo "========================================"
echo ""

# 1. Install Python package in editable mode
echo "[1/6] Installing Python package..."
cd "$DEVDRIVE_ROOT"
pip3 install -e . 2>/dev/null || pip install -e . 2>/dev/null || {
    echo "  WARN: pip install failed. Continuing with PYTHONPATH mode."
}

# 2. Symlink CLI scripts to ~/bin/
echo "[2/6] Symlinking CLI scripts to $BIN_DIR..."
mkdir -p "$BIN_DIR"
for script in dtf btau devdrive; do
    src="${DEVDRIVE_ROOT}/cli/${script}"
    dst="${BIN_DIR}/${script}"
    if [ -L "$dst" ] || [ -e "$dst" ]; then
        echo "  Replacing existing $dst"
        rm -f "$dst"
    fi
    ln -sf "$src" "$dst"
    chmod +x "$src"
    echo "  $dst -> $src"
done

# 3. Install zsh completions
echo "[3/6] Installing zsh completions..."
ZSH_COMP_DIR="${ZDOTDIR:-$HOME}/.zsh/completions"
mkdir -p "$ZSH_COMP_DIR"
for comp in dtf-completion.zsh btau-completion.zsh; do
    src="${DEVDRIVE_ROOT}/cli/${comp}"
    name="_${comp%-completion.zsh}"
    dst="${ZSH_COMP_DIR}/${name}"
    ln -sf "$src" "$dst"
    echo "  $dst -> $src"
done
echo "  Add to .zshrc if not present: fpath=(~/.zsh/completions \$fpath)"

# 4. Symlink xbar plugins
echo "[4/6] Symlinking xbar plugins..."
if [ -d "$XBAR_DIR" ] || command -v xbar >/dev/null 2>&1; then
    mkdir -p "$XBAR_DIR"
    for plugin in "$DEVDRIVE_ROOT"/menubar/*.py; do
        name=$(basename "$plugin")
        dst="${XBAR_DIR}/${name}"
        ln -sf "$plugin" "$dst"
        chmod +x "$plugin"
        echo "  $dst -> $plugin"
    done
else
    echo "  SKIP: xbar not found. Install xbar to enable menubar plugins."
fi

# 5. Install Automator services
echo "[5/6] Installing Automator services..."
mkdir -p "$SERVICES_DIR"
for workflow in "$DEVDRIVE_ROOT"/services/*.workflow; do
    name=$(basename "$workflow")
    echo "  Installing $name..."
    cp -R "$workflow" "$SERVICES_DIR/$name"
done

# 6. Make hooks executable + create config dir
echo "[6/6] Setting up hooks and config..."
chmod +x "$DEVDRIVE_ROOT"/hooks/*.sh 2>/dev/null || true
chmod +x "$DEVDRIVE_ROOT"/menubar/*.py 2>/dev/null || true
chmod +x "$DEVDRIVE_ROOT"/services/install-services.sh 2>/dev/null || true
mkdir -p "$CONFIG_DIR"

echo ""
echo "========================================"
echo "  Installation complete!"
echo "========================================"
echo ""
echo "  CLI commands available:"
echo "    dtf scan          - Scan cache directories"
echo "    dtf clean --force - Clean caches"
echo "    dtf status        - Disk overview"
echo "    dtf --tui         - Interactive TUI"
echo "    btau discover     - List volumes"
echo "    devdrive mount    - Mount unified devdrive"
echo ""
echo "  To install Claude Code hooks:"
echo "    bash $DEVDRIVE_ROOT/hooks/install-hooks.sh"
echo ""
echo "  Ensure ~/bin is in PATH:"
echo "    export PATH=\"\$HOME/bin:\$PATH\""
echo ""
