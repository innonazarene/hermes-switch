"""Hermes Switch gate. Usage in any workflow script:
    import sys, os; sys.path.insert(0, os.path.expanduser('~/.hermes/scripts/lib'))
    from switch_gate import wait_if_off; wait_if_off()   # blocks while the master switch is OFF
"""
import json, os, sys, time
STATE = os.path.expanduser('~/.hermes/master_switch.json')

def is_on():
    try:
        return bool(json.load(open(STATE)).get('on', True))
    except Exception:
        return True  # missing/corrupt file never blocks work

def wait_if_off(poll=30, label=None):
    """IF switch is OFF: wait (poll every 30 s) until ON. Safe checkpoint between items."""
    told = False
    while not is_on():
        if not told:
            print(f"[switch] OFF - {label or os.path.basename(sys.argv[0])} waiting at checkpoint", file=sys.stderr, flush=True)
            told = True
        time.sleep(poll)

def exit_if_off(code=0):
    if not is_on():
        print('[switch] OFF - exiting', file=sys.stderr); sys.exit(code)

if __name__ == '__main__':
    (exit_if_off if '--exit' in sys.argv else wait_if_off)()
