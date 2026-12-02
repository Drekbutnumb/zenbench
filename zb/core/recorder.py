"""Recorder: sessions, buffered samples, events, markers, app CPU. No GTK.

Several sessions may be open at once (a work session and a benchmark run inside it); each live sample is
appended to every open session. The buffer is written in one transaction every `commit_s` seconds and at stop.
"""
import os, glob, time
from zb.core.metrics import to_row, to_legacy, summarize
from zb.core.events import EventDetector


def app_name(scope):
    """app-gnome-org.gnome.Terminal-1234.scope -> org.gnome.Terminal"""
    n = os.path.basename(scope)
    for suf in ('.scope', '.service', '.slice'):
        if n.endswith(suf):
            n = n[:-len(suf)]
    if n.startswith('app-'):
        n = n[4:]
        for pre in ('gnome-', 'flatpak-', 'snap.'):
            if n.startswith(pre):
                n = n[len(pre):]
                break
    parts = n.rsplit('-', 1)
    if len(parts) == 2 and parts[1].isdigit():
        n = parts[0]
    n = n.replace('\\x2d', '-')
    return n[:40] or '?'


class Recorder:
    def __init__(self, store, commit_s=30, root=''):
        self.store = store
        self.commit_s = commit_s
        self.root = root
        self.open = {}               # sid -> {'kind','t0','buf','n','last_commit','name', 'cpu0', 'cpu', 'mem'}
        self.detector = EventDetector()
        self.recent = []             # last 50 events (all), newest last
        self.listeners = []          # callables(event)
        self.app_t = 0.0

    # ---------------- sessions
    def start(self, kind, name='', **kw):
        t0 = time.time()
        sid = self.store.new_session(kind=kind, name=name, t_start=t0, samples_res='full', **kw)
        self.open[sid] = {'kind': kind, 't0': t0, 'buf': [], 'n': 0, 'last_commit': time.monotonic(), 'name': name,
                          'cpu0': None, 'cpu': {}, 'last': None, 'w': [], 'tc': []}
        if kind != 'bench':
            self.app_sample(sid, first=True)
        self.event('session_start' if kind != 'bench' else 'bench_start', 0,
                   f"{'Session' if kind != 'bench' else 'Benchmark'} started: {name or kind}", sid=sid)
        return sid

    def stop(self, sid, **kw):
        S = self.open.pop(sid, None)
        if S is None:
            return None
        self.event('session_end' if S['kind'] != 'bench' else 'bench_end', 0,
                   f"{'Session' if S['kind'] != 'bench' else 'Benchmark'} ended: {S['name'] or S['kind']}", sid=sid,
                   keep_open=True)
        self._commit(sid, S)
        if S['kind'] != 'bench':
            self.app_sample(sid, S=S)
        t1 = time.time()
        sm = summarize(self.store.samples(sid))
        self.store.update_session(sid, t_end=t1, duration_s=t1 - S['t0'], summary=sm, **kw)
        return sm

    def stop_all(self):
        for sid in list(self.open):
            self.stop(sid)

    def active(self, kind=None):
        return [sid for sid, S in self.open.items() if kind is None or S['kind'] == kind]

    # ---------------- samples
    def push(self, s, ac=None, helper_ok=None):
        """called for every processed live sample (also when nothing is recorded: event detection)"""
        for e in self.detector.feed(s, ac, helper_ok):
            self.event(e['kind'], e['severity'], e['text'], e.get('data'))
        if not self.open:
            return
        now = time.time()
        row = to_row(s)
        mono = time.monotonic()
        for sid, S in self.open.items():
            S['buf'].append((round(now - S['t0'], 3), row))
            S['n'] += 1
            S['last'] = row
            if row['w'] is not None:
                S['w'].append(row['w'])
            if row['tc'] is not None:
                S['tc'].append(row['tc'])
            if mono - S['last_commit'] >= self.commit_s:
                self._commit(sid, S)
        if mono - self.app_t >= 30:
            self.app_t = mono
            for sid, S in self.open.items():
                if S['kind'] != 'bench':
                    self.app_sample(sid, S=S)

    def _commit(self, sid, S):
        S['last_commit'] = time.monotonic()
        buf, S['buf'] = S['buf'], []
        evs = S.pop('ev', [])
        self.store.add_samples(sid, buf)
        self.store.add_events(evs)

    def flush(self):
        for sid, S in self.open.items():
            self._commit(sid, S)

    def rows(self, sid):
        """legacy row shape (for stats_text and friends)"""
        S = self.open.get(sid)
        rows = self.store.samples(sid)
        if S:
            rows += [dict(d, t=t) for t, d in S['buf']]
        return [to_legacy(r) for r in rows]

    def live_stats(self, sid):
        S = self.open.get(sid)
        if not S:
            return None
        w, tc = S['w'], S['tc']
        return {'elapsed': time.time() - S['t0'], 'n': S['n'], 'avg_w': sum(w) / len(w) if w else None,
                'max_w': max(w) if w else None, 'max_tc': max(tc) if tc else None}

    # ---------------- events
    def event(self, kind, severity=0, text='', data=None, sid=None, keep_open=False):
        now = time.time()
        if sid is None:
            sid = next(iter(self.open), None)
        S = self.open.get(sid)
        e = {'session_id': sid, 't': now, 't_rel': (now - S['t0']) if S else None, 'kind': kind,
             'severity': severity, 'text': text, 'data': data}
        if S:
            S.setdefault('ev', []).append(e)       # written with the next sample commit
        else:
            self.store.add_events([e])             # rare: outside any session
        self.recent.append(e)
        del self.recent[:-50]
        for cb in self.listeners:
            cb(e)
        return e

    def marker(self, text):
        return self.event('marker', 0, (text or 'marker').strip()[:120])

    # ---------------- app CPU (cgroup v2, user's own apps)
    def _cgroups(self):
        base = self.root + f'/sys/fs/cgroup/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service'
        out = {}
        for f in glob.glob(base + '/app.slice/*/cpu.stat') + glob.glob(base + '/app.slice/*/*/cpu.stat'):
            try:
                with open(f) as fh:
                    for line in fh:
                        if line.startswith('usage_usec'):
                            name = app_name(os.path.dirname(f))
                            out[name] = out.get(name, 0) + int(line.split()[1]) / 1e6
                            break
            except (OSError, ValueError):
                pass
        return out

    def app_sample(self, sid, S=None, first=False):
        S = S or self.open.get(sid)
        if S is None:
            return
        cur = self._cgroups()
        if first or S['cpu0'] is None:
            S['cpu0'] = cur
            return
        use = {a: v - S['cpu0'].get(a, 0) for a, v in cur.items()}
        S['cpu'] = {a: (v, None) for a, v in use.items() if v > 0.05}
        if S['cpu']:
            self.store.set_app_usage(sid, S['cpu'])

    def top_apps(self, sid, n=5):
        S = self.open.get(sid)
        if S:
            return sorted(((a, c) for a, (c, _) in S['cpu'].items()), key=lambda x: -x[1])[:n]
        return [(r['app'], r['cpu_s']) for r in self.store.app_usage(sid, n)]
