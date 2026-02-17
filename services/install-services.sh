#!/usr/bin/env bash
# Install Automator Quick Actions to ~/Library/Services/
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
TARGET_DIR="$HOME/Library/Services"

mkdir -p "$TARGET_DIR"

for workflow in "$SCRIPT_DIR"/*.workflow; do
    name=$(basename "$workflow")
    echo "Installing $name..."
    cp -R "$workflow" "$TARGET_DIR/$name"
done

echo "Automator services installed to $TARGET_DIR"
echo "They should now appear in Finder > right-click > Quick Actions"
