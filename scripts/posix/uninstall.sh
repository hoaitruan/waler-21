#!/usr/bin/env bash
set -euo pipefail

rm -f "$HOME/Library/LaunchAgents/com.waler21.app.plist" "$HOME/Library/LaunchAgents/com.snaptext.app.plist" 2>/dev/null || true
rm -f "$HOME/.config/autostart/waler21.desktop" "$HOME/.config/autostart/snaptext.desktop" 2>/dev/null || true
echo "Removed any user autostart entries. waler.21 folder is self-contained and can be deleted."
