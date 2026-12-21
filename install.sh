#!/usr/bin/env bash
# Project Gaia Global Command Installer
# Installs 'gaia' CLI command globally on Termux, Linux, and macOS.

set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "⚡ Installing Project Gaia CLI globally..."

chmod +x "$DIR/start.sh" "$DIR/gaia" 2>/dev/null || true

INSTALLED=0

# Termux environment
if [ -n "$PREFIX" ] && [ -d "$PREFIX/bin" ]; then
    ln -sf "$DIR/start.sh" "$PREFIX/bin/gaia"
    chmod +x "$PREFIX/bin/gaia"
    INSTALLED=1
fi

# Standard Linux/macOS user bin
if [ -d "$HOME/.local/bin" ]; then
    ln -sf "$DIR/start.sh" "$HOME/.local/bin/gaia" 2>/dev/null || true
    chmod +x "$HOME/.local/bin/gaia" 2>/dev/null || true
    INSTALLED=1
elif [ -w "/usr/local/bin" ]; then
    ln -sf "$DIR/start.sh" "/usr/local/bin/gaia" 2>/dev/null || true
    chmod +x "/usr/local/bin/gaia" 2>/dev/null || true
    INSTALLED=1
fi

# Add alias to ~/.bashrc for Termux as an extra guarantee
if [ -f "$HOME/.bashrc" ]; then
    if ! grep -q "alias gaia=" "$HOME/.bashrc" 2>/dev/null; then
        echo "alias gaia=\"$DIR/start.sh\"" >> "$HOME/.bashrc"
    fi
fi

echo "============================================================"
echo "  [✓] Project Gaia CLI (keyword: gaia) successfully installed!"
echo "  You can now run directly from anywhere:"
echo "      gaia            (starts Project Gaia Gateway)"
echo "      gaia status"
echo "      gaia limits"
echo "============================================================"
