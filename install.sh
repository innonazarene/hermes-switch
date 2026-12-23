#!/bin/bash
# Install Hermes Switch: CLI + gate into ~/.hermes/scripts, build the menu-bar app, start it at login.
set -e
cd "$(dirname "$0")"
mkdir -p ~/.hermes/scripts/lib ~/.hermes/logs
cp scripts/switch.py scripts/switch.sh ~/.hermes/scripts/
cp scripts/lib/switch_gate.py scripts/lib/switch_gate.sh ~/.hermes/scripts/lib/
chmod +x ~/.hermes/scripts/switch.sh ~/.hermes/scripts/lib/switch_gate.sh
[ -f ~/.hermes/switch_config.json ] || cp switch_config.example.json ~/.hermes/switch_config.json
bash app/build.sh
PL=~/Library/LaunchAgents/com.hermes.switch.plist
cat > "$PL" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.hermes.switch</string>
<key>ProgramArguments</key><array><string>$HOME/Applications/Hermes Switch.app/Contents/MacOS/HermesSwitch</string></array>
<key>RunAtLoad</key><true/>
</dict></plist>
EOF
launchctl bootstrap gui/$(id -u) "$PL" 2>/dev/null || true
echo "Installed. Edit ~/.hermes/switch_config.json, then use the menu-bar dot or ~/.hermes/scripts/switch.sh on|off|status"
