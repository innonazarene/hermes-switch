#!/bin/bash
# Hermes Switch gate. In any script:  . ~/.hermes/scripts/lib/switch_gate.sh; switch_gate
# switch_gate        -> IF master switch is OFF: wait (poll 30 s) until ON, ELSE continue
# switch_gate_exit   -> IF OFF: exit 0
switch_is_on() {
  local f="$HOME/.hermes/master_switch.json"
  [ -f "$f" ] || return 0
  ! grep -qE '"on"[[:space:]]*:[[:space:]]*false' "$f"
}
switch_gate() { local t=0; while ! switch_is_on; do [ $t -eq 0 ] && echo "[switch] OFF - $(basename "$0") waiting" >&2; t=1; sleep 30; done; }
switch_gate_exit() { switch_is_on || { echo "[switch] OFF - exiting" >&2; exit 0; }; }
# executed directly (not sourced): act as a blocking gate
if [ "${BASH_SOURCE[0]}" = "$0" ]; then switch_gate; fi
