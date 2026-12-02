"""SQLite store: sessions, samples, events, setups. No GTK.

All writes go through one connection owned by the GUI thread. Samples are written in batches by the
Recorder (one transaction per commit). If the database cannot be opened or written, the store switches
to an in-memory database (`self.fallback` set) so the run continues; legacy files are written elsewhere.
"""
import os, json, time, sqlite3, hashlib, csv

SCHEMA_VERSION = 1

SAMPLE_COLS = ['w', 'tc', 'tb', 'p_req', 'e_req', 'max_mhz', 'peff', 'pefx', 'pact', 'pacx', 'eeff', 'eefx', 'eact', 'eacx',
               'vcore', 'amps', 'bst', 'bw', 'assist', 'f1rpm', 'f1mode', 'f2rpm', 'f2mode', 'lim', 'raw64f',
               'pl1_mmio', 'pl2_mmio', 'pl1_msr', 'pl2_msr', 'ovr',
               'mem_used', 'mem_avail', 'mem_cache', 'swap_used', 'swap_in', 'swap_out', 'psi_mem_some', 'psi_mem_full',
               'psi_cpu_some', 'psi_io_some', 'majflt', 'commit_gb', 'oom',
               'zc_t0', 'zc_t1', 'zc_t2', 'zc_t3', 'zc_rpm', 'zc_duty', 'zc_mode', 'zc_alarm',
               'tpkg', 'ai_cls', 'ai_conf', 'ai_pred15', 'ai_active', 'ai_pl1', 'ai_pl2', 'ti', 'extra']
INT_COLS = {'bst', 'f1mode', 'f2mode', 'lim', 'raw64f', 'oom', 'zc_mode', 'zc_alarm', 'ai_cls', 'ai_active'}
TEXT_COLS = {'ovr', 'extra'}

SESSION_COLS = ['kind', 'parent_id', 'name', 'label', 'notes', 'tags', 'setup_id', 't_start', 't_end', 'duration_s',
                'interval_s', 'bench_key', 'bench_kind', 'bench_name', 'score', 'unit', 'score_text', 'passes', 'warmup',
                'exit_code', 'cancelled', 'valid', 'hw_errors', 'validity', 'validity_reasons', 'conditions', 'summary',
                'legacy', 'legacy_hash', 'csv_path', 'starred', 'baseline', 'deleted', 'samples_res', 'app_version']
JSON_COLS = {'passes', 'hw_errors', 'validity_reasons', 'conditions', 'summary'}

DDL = f"""
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS setups (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, description TEXT,
    created REAL, archived INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions (id INTEGER PRIMARY KEY, kind TEXT, parent_id INTEGER, name TEXT, label TEXT,
    notes TEXT, tags TEXT, setup_id INTEGER, t_start REAL, t_end REAL, duration_s REAL, interval_s REAL,
    bench_key TEXT, bench_kind TEXT, bench_name TEXT, score REAL, unit TEXT, score_text TEXT, passes TEXT,
    warmup REAL, exit_code INTEGER, cancelled INTEGER, valid INTEGER, hw_errors TEXT, validity INTEGER,
    validity_reasons TEXT, conditions TEXT, summary TEXT, legacy TEXT, legacy_hash TEXT UNIQUE, csv_path TEXT,
    starred INTEGER DEFAULT 0, baseline INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0, samples_res TEXT,
    app_version TEXT);
CREATE INDEX IF NOT EXISTS sess_kind_t ON sessions(kind, t_start);
CREATE INDEX IF NOT EXISTS sess_bench ON sessions(bench_name, setup_id);
CREATE TABLE IF NOT EXISTS samples (session_id INTEGER NOT NULL, t REAL NOT NULL,
    {', '.join(c + (' INTEGER' if c in INT_COLS else ' TEXT' if c in TEXT_COLS else ' REAL') for c in SAMPLE_COLS)},
    PRIMARY KEY (session_id, t)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, session_id INTEGER, t REAL, t_rel REAL, kind TEXT,
    severity INTEGER, text TEXT, data TEXT);
CREATE INDEX IF NOT EXISTS ev_sess ON events(session_id, t);
CREATE INDEX IF NOT EXISTS ev_t ON events(t);
CREATE TABLE IF NOT EXISTS app_usage (session_id INTEGER, app TEXT, cpu_s REAL, mem_peak_mb REAL,
    PRIMARY KEY (session_id, app));
CREATE TABLE IF NOT EXISTS reports (id INTEGER PRIMARY KEY, created REAL, kind TEXT, session_a INTEGER,
    session_b INTEGER, path TEXT);
CREATE TABLE IF NOT EXISTS ai_profiles (id INTEGER PRIMARY KEY, created REAL, setup_id INTEGER, class TEXT,
    status TEXT, main_json TEXT, late_json TEXT, fan1 TEXT, fan2 TEXT, epp TEXT, burst_s REAL, gain_pct REAL,
    gain_ci REAL, evidence_json TEXT, fingerprint_json TEXT, scene_id TEXT);
"""


def _j(v):
    return None if v is None else json.dumps(v)


class Store:
    def __init__(self, path):
        self.path = path
        self.fallback = None          # error text when running on the in-memory fallback
        self.commits = 0
        try:
            os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
            self.db = self._open(path)
        except (OSError, sqlite3.Error) as e:
            self.fallback = f'database not writable ({e}); this run is kept in memory only'
            self.db = self._open(':memory:')

    def _open(self, path):
        db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        db.row_factory = sqlite3.Row
        if path != ':memory:':
            db.execute('PRAGMA journal_mode=WAL')
        db.execute('PRAGMA synchronous=NORMAL')
        db.execute('PRAGMA foreign_keys=ON')
        db.executescript(DDL)
        # schema v2 columns on an older v1 file (idempotent)
        have = {r[1] for r in db.execute('PRAGMA table_info(samples)')}
        if 'tpkg' not in have:
            for c in SAMPLE_COLS[SAMPLE_COLS.index('tpkg'):]:
                if c not in have:
                    db.execute(f"ALTER TABLE samples ADD COLUMN {c} {'INTEGER' if c in INT_COLS else 'TEXT' if c in TEXT_COLS else 'REAL'}")
        cur = db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        if cur is None:
            db.execute("INSERT INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
            db.execute("INSERT OR IGNORE INTO meta VALUES ('created', ?)", (str(time.time()),))
        return db

    def _w(self, fn):
        """run a write; on failure switch to memory once and retry"""
        try:
            return fn()
        except sqlite3.Error as e:
            if self.fallback:
                raise
            self.fallback = f'database write failed ({e}); continuing in memory'
            self.db = self._open(':memory:')
            return fn()

    # ---------------- setups
    def setups(self, archived=False):
        q = 'SELECT * FROM setups' + ('' if archived else ' WHERE archived=0') + ' ORDER BY name'
        return [dict(r) for r in self.db.execute(q)]

    def add_setup(self, name, description=''):
        name = (name or '').strip()[:60]
        if not name:
            return None
        def f():
            self.db.execute('INSERT OR IGNORE INTO setups(name, description, created) VALUES (?,?,?)',
                            (name, description, time.time()))
            return self.db.execute('SELECT id FROM setups WHERE name=?', (name,)).fetchone()[0]
        return self._w(f)

    def setup_name(self, sid):
        if sid is None:
            return ''
        r = self.db.execute('SELECT name FROM setups WHERE id=?', (sid,)).fetchone()
        return r[0] if r else ''

    # ---------------- sessions
    def new_session(self, **kw):
        cols = [c for c in kw if c in SESSION_COLS]
        vals = [_j(kw[c]) if c in JSON_COLS else kw[c] for c in cols]
        def f():
            cur = self.db.execute(f"INSERT INTO sessions({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)
            return cur.lastrowid
        return self._w(f)

    def update_session(self, sid, **kw):
        cols = [c for c in kw if c in SESSION_COLS]
        if not cols:
            return
        vals = [_j(kw[c]) if c in JSON_COLS else kw[c] for c in cols]
        self._w(lambda: self.db.execute(f"UPDATE sessions SET {','.join(c + '=?' for c in cols)} WHERE id=?", vals + [sid]))

    def session(self, sid):
        r = self.db.execute('SELECT * FROM sessions WHERE id=?', (sid,)).fetchone()
        return self._dec(r) if r else None

    @staticmethod
    def _dec(r):
        d = dict(r)
        for c in JSON_COLS:
            if d.get(c):
                try:
                    d[c] = json.loads(d[c])
                except ValueError:
                    d[c] = None
        return d

    def sessions(self, kind=None, text=None, setup_id=None, hide_invalid=False, starred=False, bench_name=None,
                 since=None, limit=500, include_deleted=False):
        q, a = ['1=1'], []
        if not include_deleted:
            q.append('deleted=0')
        if kind:
            q.append('kind=?'); a.append(kind)
        if setup_id is not None:
            q.append('setup_id=?'); a.append(setup_id)
        if hide_invalid:
            q.append('(valid IS NULL OR valid=1) AND (cancelled IS NULL OR cancelled=0)')
        if starred:
            q.append('starred=1')
        if bench_name:
            q.append('bench_name=?'); a.append(bench_name)
        if since:
            q.append('t_start>=?'); a.append(since)
        if text:
            q.append("(coalesce(name,'')||' '||coalesce(label,'')||' '||coalesce(notes,'')||' '||coalesce(tags,'')"
                     "||' '||coalesce(bench_name,'')) LIKE ?")
            a.append(f'%{text}%')
        rows = self.db.execute(f"SELECT * FROM sessions WHERE {' AND '.join(q)} ORDER BY t_start DESC, id DESC LIMIT ?",
                               a + [limit])
        return [self._dec(r) for r in rows]

    def set_baseline(self, sid):
        s = self.session(sid)
        if not s:
            return
        def f():
            self.db.execute('BEGIN')
            self.db.execute('UPDATE sessions SET baseline=0 WHERE bench_name IS ? AND kind=?', (s['bench_name'], s['kind']))
            self.db.execute('UPDATE sessions SET baseline=1 WHERE id=?', (sid,))
            self.db.execute('COMMIT')
        self._w(f)

    def baseline_for(self, bench_name, kind='bench'):
        r = self.db.execute('SELECT * FROM sessions WHERE baseline=1 AND bench_name IS ? AND kind=? AND deleted=0',
                            (bench_name, kind)).fetchone()
        return self._dec(r) if r else None

    def previous_same(self, s):
        """previous run of the same benchmark and setup (before s)"""
        r = self.db.execute('SELECT * FROM sessions WHERE kind=? AND bench_name IS ? AND setup_id IS ? AND deleted=0 '
                            'AND id<>? AND t_start<=? AND score IS NOT NULL ORDER BY t_start DESC, id DESC LIMIT 1',
                            (s['kind'], s['bench_name'], s['setup_id'], s['id'], s['t_start'])).fetchone()
        return self._dec(r) if r else None

    # ---------------- samples
    def add_samples(self, sid, rows):
        """rows: list of (t_rel, dict col->value)"""
        if not rows:
            return
        cols = ['session_id', 't'] + SAMPLE_COLS
        data = [[sid, t] + [d.get(c) for c in SAMPLE_COLS] for t, d in rows]
        def f():
            self.db.execute('BEGIN')
            self.db.executemany(f"INSERT OR REPLACE INTO samples({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", data)
            self.db.execute('COMMIT')
            self.commits += 1
        self._w(f)

    def samples(self, sid):
        return [dict(r) for r in self.db.execute('SELECT * FROM samples WHERE session_id=? ORDER BY t', (sid,))]

    def sample_count(self, sid):
        return self.db.execute('SELECT count(*) FROM samples WHERE session_id=?', (sid,)).fetchone()[0]

    # ---------------- events
    def add_events(self, evs):
        """evs: list of dicts {session_id, t, t_rel, kind, severity, text, data}"""
        if not evs:
            return
        data = [(e.get('session_id'), e['t'], e.get('t_rel'), e['kind'], e.get('severity', 0), e.get('text', ''),
                 _j(e.get('data'))) for e in evs]
        self._w(lambda: self.db.executemany(
            'INSERT INTO events(session_id, t, t_rel, kind, severity, text, data) VALUES (?,?,?,?,?,?,?)', data))

    def events(self, t0=None, t1=None, session_id=None, limit=500):
        q, a = ['1=1'], []
        if session_id is not None and t0 is None:
            q.append('session_id=?'); a.append(session_id)
        if t0 is not None:
            q.append('t>=?'); a.append(t0)
        if t1 is not None:
            q.append('t<=?'); a.append(t1)
        rows = self.db.execute(f"SELECT * FROM events WHERE {' AND '.join(q)} ORDER BY t DESC LIMIT ?", a + [limit])
        out = []
        for r in rows:
            d = dict(r)
            try:
                d['data'] = json.loads(d['data']) if d['data'] else None
            except ValueError:
                d['data'] = None
            out.append(d)
        return out

    # ---------------- app usage
    def set_app_usage(self, sid, usage):
        """usage: {app: (cpu_s, mem_peak_mb)}"""
        data = [(sid, a, c, m) for a, (c, m) in usage.items()]
        self._w(lambda: self.db.executemany('INSERT OR REPLACE INTO app_usage VALUES (?,?,?,?)', data))

    def app_usage(self, sid, n=5):
        return [dict(r) for r in self.db.execute('SELECT app, cpu_s, mem_peak_mb FROM app_usage WHERE session_id=? '
                                                 'ORDER BY cpu_s DESC LIMIT ?', (sid, n))]

    # ---------------- legacy import
    def import_results_jsonl(self, path):
        """results.jsonl -> sessions(kind='bench'); idempotent by SHA-1 of the line; tolerates a truncated last line"""
        n = 0
        try:
            f = open(path, 'rb')
        except OSError:
            return 0
        with f:
            batch = []
            for raw in f:
                line = raw.rstrip(b'\n')
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(rec, dict):
                    continue
                batch.append(legacy_session(rec, line.decode(errors='replace'), hashlib.sha1(line).hexdigest()))
        def f():
            nonlocal n
            self.db.execute('BEGIN')
            for kw in batch:
                cols = list(kw)
                cur = self.db.execute(f"INSERT OR IGNORE INTO sessions({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                                      [_j(kw[c]) if c in JSON_COLS else kw[c] for c in cols])
                n += cur.rowcount
            self.db.execute('COMMIT')
        if batch:
            self._w(f)
        return n

    def import_csv_log(self, path):
        """old vrlog-*.csv (logger format) -> sessions(kind='log') with samples"""
        rows = []
        with open(path, newline='') as f:
            for r in csv.DictReader(f):
                rows.append(r)
        if not rows:
            return None

        def fv(r, k):
            v = r.get(k)
            try:
                return float(v) if v not in (None, '', 'n/a') else None
            except ValueError:
                return None
        def ts(r):
            try:
                return time.mktime(time.strptime(r['time'], '%Y-%m-%d %H:%M:%S'))
            except (KeyError, ValueError):
                return None
        t0 = ts(rows[0]) or os.path.getmtime(path)
        t1 = ts(rows[-1]) or t0 + len(rows)
        sid = self.new_session(kind='log', name=os.path.basename(path), t_start=t0, t_end=t1, duration_s=t1 - t0,
                               csv_path=path, samples_res='full', legacy_hash='csv:' + hashlib.sha1(path.encode()).hexdigest())
        from zb.core.common import LIMITS
        out = []
        for i, r in enumerate(rows):
            t = (ts(r) or t0 + i) - t0
            lim = 0
            for b, n in enumerate(LIMITS):
                if r.get(n.lower().replace('/', '_').replace('-', '_')) == '1':
                    lim |= 1 << b
            out.append((t, {'w': fv(r, 'pkg_w'), 'tc': fv(r, 'cpu_temp_c'), 'tb': fv(r, 'board_temp_c'),
                            'p_req': fv(r, 'p_mhz_median'), 'e_req': fv(r, 'e_mhz_median'), 'max_mhz': fv(r, 'max_mhz'),
                            'peff': fv(r, 'p_eff_med'), 'pact': fv(r, 'p_act_med'), 'eeff': fv(r, 'e_eff_med'),
                            'eact': fv(r, 'e_act_med'), 'vcore': fv(r, 'vcore_v'), 'amps': fv(r, 'est_amps'),
                            'bw': fv(r, 'bat_w'), 'assist': fv(r, 'battery_assist_w') or None,
                            'f1rpm': fv(r, 'fan1_rpm'), 'f2rpm': fv(r, 'fan2_rpm'), 'lim': lim,
                            'mem_used': fv(r, 'mem_used_gb'), 'mem_avail': fv(r, 'mem_avail_gb'),
                            'swap_in': fv(r, 'swap_in_mbs'), 'psi_mem_some': fv(r, 'psi_mem_some')}))
        self.add_samples(sid, out)
        from zb.core.metrics import summarize
        self.update_session(sid, summary=summarize(self.samples(sid)))
        return sid

    # ---------------- retention
    def maintenance_step(self, full_res_days=30, event_days=30, now=None):
        """one unit of work per call; returns True when more remains"""
        now = now or time.time()
        r = self.db.execute("SELECT id FROM sessions WHERE samples_res='full' AND t_end IS NOT NULL AND t_end < ? "
                            "AND starred=0 AND baseline=0 LIMIT 1", (now - full_res_days * 86400,)).fetchone()
        if r:
            self.reduce_session(r[0])
            return True
        self._w(lambda: self.db.execute('DELETE FROM events WHERE session_id IS NULL AND t < ?', (now - event_days * 86400,)))
        self._w(lambda: self.db.execute("INSERT OR REPLACE INTO meta VALUES ('last_maintenance', ?)", (str(now),)))
        try:
            self.db.execute('PRAGMA incremental_vacuum')
        except sqlite3.Error:
            pass
        return False

    def reduce_session(self, sid):
        rows = self.samples(sid)
        buckets = {}
        for r in rows:
            buckets.setdefault(int(r['t'] // 10), []).append(r)
        out = []
        for b, rs in sorted(buckets.items()):
            d = {}
            for c in SAMPLE_COLS:
                vals = [x[c] for x in rs if x[c] is not None]
                if not vals:
                    d[c] = None
                elif c in TEXT_COLS:
                    d[c] = vals[-1]
                elif c in ('lim',):
                    v = 0
                    for x in vals:
                        v |= int(x)
                    d[c] = v
                elif c in INT_COLS:
                    d[c] = max(vals)
                else:
                    d[c] = sum(vals) / len(vals)
            out.append((b * 10.0, d))
        def f():
            self.db.execute('BEGIN')
            self.db.execute('DELETE FROM samples WHERE session_id=?', (sid,))
            self.db.execute("UPDATE sessions SET samples_res='10s' WHERE id=?", (sid,))
            self.db.execute('COMMIT')
        self._w(f)
        self.add_samples(sid, out)

    def close(self):
        try:
            self.db.close()
        except sqlite3.Error:
            pass


def legacy_session(rec, line, h):
    """map one results.jsonl record to session columns"""
    try:
        t = time.mktime(time.strptime(rec.get('time', ''), '%Y-%m-%d %H:%M'))
    except (ValueError, TypeError):
        t = None
    secs = rec.get('seconds')
    summary = {'avg_w': rec.get('avg_w'), 'max_w': rec.get('max_w'), 'max_tc': rec.get('max_temp'),
               'limits_pct': rec.get('limits_pct') or {},
               'clocks': {'peff': rec.get('p_eff'), 'pact': rec.get('p_act'), 'eeff': rec.get('e_eff'), 'eact': rec.get('e_act')},
               'p_req_med': rec.get('p_mhz'), 'e_req_med': rec.get('e_mhz'),
               'fan1_max': rec.get('fan1_max'), 'fan2_max': rec.get('fan2_max'),
               'mem': {'peak_used': rec.get('mem_peak_gb'), 'min_avail': rec.get('mem_min_avail_gb'),
                       'psi_max': rec.get('mem_psi_max'), 'swap_in_mb': rec.get('swap_in_mb'),
                       'limited': rec.get('mem_limited')},
               'pl_end': rec.get('pl'), 'pl_changed': rec.get('pl_changed')}
    v = rec.get('valid')
    return {'kind': 'bench', 'name': rec.get('name'), 'label': rec.get('label') or '', 'notes': rec.get('notes') or '',
            't_start': t, 't_end': (t + secs) if t is not None and secs else t, 'duration_s': secs,
            'bench_key': rec.get('key'), 'bench_kind': rec.get('bench'), 'bench_name': rec.get('name'),
            'score': rec.get('score'), 'unit': rec.get('unit'), 'score_text': rec.get('score_text'),
            'passes': rec.get('passes'), 'warmup': rec.get('warmup'), 'cancelled': int(bool(rec.get('cancelled'))),
            'valid': None if v is None else int(bool(v)), 'hw_errors': rec.get('hw_errors') or [],
            'conditions': {'override': rec.get('override'), 'zones': rec.get('pl'), 'fan1_mode': 'full' if rec.get('fan_full') else None},
            'summary': summary, 'legacy': line, 'legacy_hash': h, 'samples_res': 'none'}
