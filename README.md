# Hermes Switch

A one-click master **ON/OFF switch** for [Hermes Agent](https://hermes-agent.nousresearch.com) automations on macOS.
Going into a meeting? Turn it OFF and every cron job and background AI workflow pauses. Turn it ON and everything
continues exactly where it stopped, and any job that missed its time while OFF catches up.


## What it does

**OFF**
1. Flips the switch file first, so any script that starts from now on waits at the gate.
2. Pauses every enabled Hermes cron job (`hermes cron pause`) and remembers which ones.
3. Freezes (SIGSTOP) every running workflow process under your configured `roots`, plus their children
   (node, python, ffmpeg, caffeinate...). They keep their memory and progress.
4. Unloads extra LaunchAgents you list in the config.

**ON**
1. Unfreezes (SIGCONT) the processes, so they carry on from the same step.
2. Resumes exactly the jobs it paused (jobs in `keep_paused` stay paused).
3. **Catch-up:** every job whose run was missed while OFF is triggered once (`hermes cron run`), 25 s apart,
   so several run in parallel without overloading the Mac.

Never touched: the Hermes gateway (you can still chat with your agent), browsers, system processes.

## The gate (the if-else in your scripts)

```bash
. ~/.hermes/scripts/lib/switch_gate.sh
switch_gate        # if OFF: wait until ON, else continue
switch_gate_exit   # if OFF: exit now
```
```python
import sys, os; sys.path.insert(0, os.path.expanduser('~/.hermes/scripts/lib'))
from switch_gate import wait_if_off, exit_if_off
for item in queue:
    wait_if_off()      # safe checkpoint between items
    process(item)
```
If the state file is missing or broken the gate lets work continue (fail-open).

## Install

Requires macOS 13+, Xcode command line tools (`swiftc`), Python 3, Hermes Agent.

```bash
git clone https://github.com/innonazarene/hermes-switch && cd hermes-switch
./install.sh
```

Then edit `~/.hermes/switch_config.json` (see `switch_config.example.json`) to list the folders your workflows
live in and any jobs that must stay paused.

## CLI

```bash
~/.hermes/scripts/switch.sh off | on | toggle | status [--json] | scan
```
`scan` is a dry run: it shows what OFF would freeze right now. Log: `~/.hermes/logs/switch.log`.

## Limits

- Cron jobs already mid-run inside the gateway can't be frozen without freezing the gateway; only their child
  processes are frozen.
- Freezing in the middle of a network upload may make that step time out after ON; scripts started with
  `timeout N` keep counting while frozen.
- Already-running scripts only pick up a newly added gate after a restart (SIGSTOP still pauses them).
- Posts already scheduled on external platforms still go out while OFF.

## License

MIT
