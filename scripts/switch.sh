#!/bin/bash
# Hermes Switch CLI: switch.sh on|off|toggle|status [--json]|scan
export PATH="/usr/local/bin:/opt/homebrew/bin:$HOME/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
exec /usr/bin/python3 "$HOME/.hermes/scripts/switch.py" "$@"
