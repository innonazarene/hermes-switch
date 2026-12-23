#!/bin/bash
set -e
cd "$(dirname "$0")"
APP="$HOME/Applications/Hermes Switch.app"
rm -rf "$APP"; mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
swiftc -O -framework Cocoa -o "$APP/Contents/MacOS/HermesSwitch" main.swift
cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>Hermes Switch</string>
<key>CFBundleIdentifier</key><string>com.hermes.switch</string>
<key>CFBundleExecutable</key><string>HermesSwitch</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>1.0</string>
<key>LSUIElement</key><true/>
<key>LSMinimumSystemVersion</key><string>13.0</string>
</dict></plist>
EOF
plutil -lint "$APP/Contents/Info.plist"
codesign --force --sign - --identifier com.hermes.switch "$APP"
xattr -dr com.apple.quarantine "$APP" 2>/dev/null || true
echo built "$APP"
