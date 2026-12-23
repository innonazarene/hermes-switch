#!/usr/bin/env python3
"""Hermes Switch - master ON/OFF for every Hermes cron job and AI workflow process.
Single source of truth: ~/.hermes/master_switch.json
  switch.py off     pause enabled cron jobs, SIGSTOP workflow processes, unload workflow LaunchAgents
  switch.py on      SIGCONT, resume exactly those jobs, reload agents, catch up missed runs (staggered)
  switch.py status  [--json]   human or JSON status (the app uses --json)
  switch.py scan    show what OFF would freeze right now (dry run)
Gate for scripts: ~/.hermes/scripts/lib/switch_gate.{sh,py}
"""
import json, os, re, signal, subprocess, sys, time, datetime as dt, fcntl
from concurrent.futures import ThreadPoolExecutor

HOME = os.path.expanduser('~')
H = HOME + '/.hermes'
STATE = H + '/master_switch.json'
LOG = H + '/logs/switch.log'
JOBS = H + '/cron/jobs.json'
HERMES = os.environ.get('HERMES_BIN') or next((p for p in (HOME + '/.local/bin/hermes', '/opt/homebrew/bin/hermes',
          H + '/hermes-agent/.hermes/bin/hermes') if os.path.exists(p)), 'hermes')
# ---- user config: ~/.hermes/switch_config.json (all keys optional) ----
#   keep_paused:   cron job ids the switch must never resume
#   roots:         folders whose processes count as "AI workflow" (frozen on OFF)
#   launch_agents: extra LaunchAgent labels to unload on OFF
#   keep_agents:   LaunchAgent labels never touched
#   exclude_regex: extra command-line pattern never frozen
CFG_PATH = H + '/switch_config.json'
try: CFG = json.load(open(CFG_PATH))
except Exception: CFG = {}
KEEP_PAUSED = set(CFG.get('keep_paused', []))
ROOTS = [os.path.expanduser(r) for r in CFG.get('roots', ['~/.hermes/scripts', '~/.hermes/cache/scratch'])]
# Never freeze: gateway, the switch itself, browsers, system.
EXCLUDE_RE = re.compile(r'hermes_cli|process_supervisor|Hermes Switch|switch\.py|switch\.sh|switch_gate|'
                        r'Brave Browser|Google Chrome|Hermes\.app|Hermes Helper|'
                        r'^/System/|^/usr/libexec/|^/usr/sbin/|^/sbin/|'
                        r'/\.hermes/hermes-agent/|hermes_kernel|sleep \d'
                        + ('|' + CFG['exclude_regex'] if CFG.get('exclude_regex') else ''), re.I)
LA_DIR = HOME + '/Library/LaunchAgents'
LA_EXTRA = set(CFG.get('launch_agents', []))
LA_KEEP = {'ai.hermes.gateway', 'com.hermes.switch'} | set(CFG.get('keep_agents', []))
CATCHUP_GAP = 25


def now(): return dt.datetime.now().astimezone()
def iso(): return now().isoformat(timespec='seconds')
def log(*a):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, 'a') as f: f.write(f"{now():%F %T} {' '.join(map(str, a))}\n")
    print(*a, flush=True)

def load():
    try: return json.load(open(STATE))
    except Exception: return {'on': True, 'changed_at': None, 'paused_jobs': [], 'frozen_pids': []}

def save(s):
    tmp = STATE + '.tmp'; json.dump(s, open(tmp, 'w'), indent=1); os.replace(tmp, STATE)

def lock():
    fd = open(H + '/.master_switch.lock', 'w'); fcntl.flock(fd, fcntl.LOCK_EX); return fd

def hermes(*args, timeout=90):
    r = subprocess.run([HERMES, 'cron', *args], capture_output=True, text=True, timeout=timeout)
    return r.returncode, (r.stdout + r.stderr).strip()

def jobs():
    d = json.load(open(JOBS)); return d['jobs'] if isinstance(d, dict) else d

# ---------------- process discovery ----------------
def ps_table():
    out = subprocess.run(['ps', '-axo', 'pid=,ppid=,stat=,command='], capture_output=True, text=True).stdout
    t = {}
    for line in out.splitlines():
        m = re.match(r'\s*(\d+)\s+(\d+)\s+(\S+)\s+(.*)', line)
        if m: t[int(m[1])] = {'ppid': int(m[2]), 'stat': m[3], 'cmd': m[4]}
    return t

def cwds():
    out = subprocess.run(['lsof', '-a', '-d', 'cwd', '-u', str(os.getuid()), '-Fpn'], capture_output=True, text=True).stdout
    res, pid = {}, None
    for line in out.splitlines():
        if line[:1] == 'p': pid = int(line[1:])
        elif line[:1] == 'n' and pid: res[pid] = line[1:]
    return res

def under_roots(s): return any(r in s for r in ROOTS)

def discover():
    t = ps_table(); cw = cwds(); me = os.getpid(); uid_pids = set(t)
    # my own ancestry (shell that called the switch, the app) is never frozen
    anc, p = set(), me
    while p in t and p not in anc: anc.add(p); p = t[p]['ppid']
    # the Hermes gateway process tree spine (launcher + its python chain) is never frozen
    spine = set()
    for pid, r in t.items():
        if 'hermes_cli' in r['cmd']:
            q = pid
            while q in t and q > 1: spine.add(q); q = t[q]['ppid']
    gw = {pid for pid, r in t.items() if t.get(r['ppid'], {}).get('cmd', '').find('hermes_cli') >= 0 or pid in spine}
    def bad(pid):
        r = t[pid]
        return pid in anc or pid in spine or pid <= 1 or EXCLUDE_RE.search(r['cmd']) or r['stat'].startswith('Z')
    seeds = {pid for pid, r in t.items() if (under_roots(r['cmd']) or under_roots(cw.get(pid, ''))) and not bad(pid)}
    # descendants of seeds (node/python/ffmpeg/mlx/caffeinate children ...)
    kids = {}
    for pid, r in t.items(): kids.setdefault(r['ppid'], []).append(pid)
    out, stack = set(), list(seeds)
    while stack:
        p = stack.pop()
        if p in out or bad(p): continue
        out.add(p); stack += kids.get(p, [])
    # caffeinate wrappers: "caffeinate -w <pid>" or caffeinate parents of frozen pids
    for pid, r in t.items():
        if pid in out or bad(pid) or 'caffeinate' not in r['cmd']: continue
        m = re.search(r'-w\s+(\d+)', r['cmd'])
        if (m and int(m[1]) in out) or any(k in out for k in kids.get(pid, [])): out.add(pid)
    return [{'pid': p, 'cmd': t[p]['cmd'][:160]} for p in sorted(out)], t

# ---------------- launch agents ----------------
def la_label(f): return os.path.basename(f)[:-6]
def workflow_agents():
    res = []
    for f in sorted(os.listdir(LA_DIR)) if os.path.isdir(LA_DIR) else []:
        if not f.endswith('.plist'): continue
        p = os.path.join(LA_DIR, f); lab = la_label(p)
        if lab in LA_KEEP: continue
        try: txt = subprocess.run(['plutil', '-convert', 'json', '-o', '-', p], capture_output=True, text=True).stdout
        except Exception: continue
        if lab in LA_EXTRA or under_roots(txt.replace('\\/', '/')): res.append(p)
    return res

def la_loaded(lab):
    return subprocess.run(['launchctl', 'print', f'gui/{os.getuid()}/{lab}'], capture_output=True).returncode == 0

# ---------------- OFF / ON ----------------
def off():
    fd = lock(); s = load()
    if not s.get('on', True): log('already OFF since', s.get('changed_at')); return
    s.update(on=False, changed_at=iso())           # gate flips first: new scripts wait immediately
    save(s); log('=== OFF requested')
    js = [j for j in jobs() if j.get('enabled') and j.get('state') == 'scheduled' and j['id'] not in KEEP_PAUSED]
    paused = []
    def p(j):
        rc, o = hermes('pause', j['id'])
        return j, rc, o
    with ThreadPoolExecutor(6) as ex:
        for j, rc, o in ex.map(p, js):
            if rc == 0: paused.append({'id': j['id'], 'name': j.get('name', '')[:60], 'next_run_at': j.get('next_run_at')})
            else: log('pause FAILED', j['id'], o[-200:])
    log(f'paused {len(paused)} cron jobs')
    procs, _ = discover(); frozen = []
    for pr in procs:
        try: os.kill(pr['pid'], signal.SIGSTOP); frozen.append(pr)
        except ProcessLookupError: pass
        except Exception as e: log('stop fail', pr['pid'], e)
    log(f'froze {len(frozen)} processes:', ' '.join(str(x['pid']) for x in frozen))
    agents = []
    for pl in ([] if os.environ.get('SWITCH_SKIP_AGENTS') else workflow_agents()):
        lab = la_label(pl)
        if la_loaded(lab):
            subprocess.run(['launchctl', 'bootout', f'gui/{os.getuid()}', pl], capture_output=True)
            agents.append(pl); log('unloaded LaunchAgent', lab)
    s.update(paused_jobs=paused, frozen_pids=frozen, unloaded_agents=agents)
    save(s); log('=== OFF done'); del fd

def on(catchup=True):
    fd = lock(); s = load()
    if s.get('on', True): log('already ON'); return
    log('=== ON requested (off since', s.get('changed_at'), ')')
    t = ps_table(); cont = 0
    for pr in reversed(s.get('frozen_pids', [])):
        pid = pr['pid'] if isinstance(pr, dict) else pr
        if pid in t:
            try: os.kill(pid, signal.SIGCONT); cont += 1
            except Exception: pass
    log(f'resumed {cont} processes')
    off_at = now(); due = []
    def r(j):
        rc, o = hermes('resume', j['id']); return j, rc, o
    pj = [j for j in s.get('paused_jobs', []) if j['id'] not in KEEP_PAUSED]
    with ThreadPoolExecutor(6) as ex:
        for j, rc, o in ex.map(r, pj):
            if rc != 0: log('resume FAILED', j['id'], o[-200:]); continue
            try: missed = j.get('next_run_at') and dt.datetime.fromisoformat(j['next_run_at']) <= off_at
            except Exception: missed = False
            if missed: due.append(j)
    log(f'resumed {len(pj)} cron jobs; {len(due)} missed a run while OFF')
    for pl in s.get('unloaded_agents', []):
        subprocess.run(['launchctl', 'bootstrap', f'gui/{os.getuid()}', pl], capture_output=True); log('reloaded', la_label(pl))
    save({'on': True, 'changed_at': iso(), 'paused_jobs': [], 'frozen_pids': [], 'unloaded_agents': [],
          'catchup': [j['id'] for j in due]})
    del fd
    if catchup and due:   # detached, staggered so several run in parallel without hammering the Mac
        subprocess.Popen([sys.executable, __file__, '_catchup', *[j['id'] for j in due]], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log(f'catch-up scheduled for {len(due)} jobs, {CATCHUP_GAP}s apart')
    log('=== ON done')

def _catchup(ids):
    for i, jid in enumerate(ids):
        if i: time.sleep(CATCHUP_GAP)
        if not load().get('on', True): log('catch-up aborted: switch OFF again'); return
        rc, o = hermes('run', jid, timeout=120); log('catch-up run', jid, 'rc', rc, o.splitlines()[-1][:120] if o else '')
    s = load(); s.pop('catchup', None); save(s)

def status(as_json=False):
    s = load(); t = ps_table()
    fz = []
    for pr in s.get('frozen_pids', []):
        pid = pr['pid'] if isinstance(pr, dict) else pr
        if pid in t: fz.append({'pid': pid, 'stat': t[pid]['stat'], 'cmd': (pr.get('cmd') if isinstance(pr, dict) else t[pid]['cmd'])[:120]})
    out = {'on': s.get('on', True), 'changed_at': s.get('changed_at'), 'paused_jobs': s.get('paused_jobs', []),
           'frozen': fz, 'unloaded_agents': [la_label(p) for p in s.get('unloaded_agents', [])], 'catchup': s.get('catchup', [])}
    if s.get('on', True):
        procs, _ = discover(); out['workflow_processes'] = procs
    if as_json: print(json.dumps(out)); return
    print(f"Hermes Switch: {'ON' if out['on'] else 'OFF'} since {out['changed_at']}")
    print(f"paused jobs: {len(out['paused_jobs'])}  frozen live: {len(fz)}  unloaded agents: {out['unloaded_agents']}")
    for f in fz: print(f"  {f['pid']:>6} {f['stat']:<5} {f['cmd']}")
    for p in out.get('workflow_processes', []): print(f"  running {p['pid']:>6} {p['cmd']}")
    if out['catchup']: print('catch-up pending:', out['catchup'])

if __name__ == '__main__':
    a = sys.argv[1:] or ['status']
    if a[0] == 'off': off()
    elif a[0] == 'on': on(catchup='--no-catchup' not in a)
    elif a[0] == 'toggle': (off if load().get('on', True) else on)()
    elif a[0] == 'status': status('--json' in a)
    elif a[0] == 'scan':
        for p in discover()[0]: print(p['pid'], p['cmd'])
        print('agents:', [la_label(p) for p in workflow_agents()])
    elif a[0] == '_catchup': _catchup(a[1:])
    else: print(__doc__)
