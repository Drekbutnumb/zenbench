"""store: schema, legacy import (idempotent, truncated line), retention, memory fallback (no GTK)"""
import os, sys, json, time, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from zb.core.store import Store
from zb.core.recorder import Recorder
F = []
def check(c, m):
    print(('PASS ' if c else 'FAIL ') + m, flush=True)
    c or F.append(m)
d = tempfile.mkdtemp()
st = Store(d + '/z.db')
tabs = {r[0] for r in st.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
check({'meta', 'setups', 'sessions', 'samples', 'events', 'app_usage', 'reports', 'ai_profiles'} <= tabs, f'schema tables {sorted(tabs)}')
check(st.db.execute('PRAGMA journal_mode').fetchone()[0] == 'wal', 'WAL mode')
jl = d + '/results.jsonl'
recs = [{'time': '2026-11-01 10:00', 'bench': 'cinebench', 'key': 'cb10', 'name': 'Cinebench R23 10 min', 'label': 'a',
         'score': 14000 + i, 'unit': 'pts', 'avg_w': 70.0, 'max_temp': 95, 'valid': True, 'seconds': 600} for i in range(3)]
with open(jl, 'w') as f:
    for r in recs:
        f.write(json.dumps(r) + '\n')
    f.write('{"time": "2026-11-01 11:00", "name": "trunc')        # truncated last line
n1 = st.import_results_jsonl(jl)
n2 = st.import_results_jsonl(jl)
rows = st.sessions(kind='bench')
check(n1 == 3 and n2 == 0 and len(rows) == 3, f'import 3, re-import 0 (no duplicates), truncated line ignored: {n1} {n2} {len(rows)}')
check(rows[0]['summary']['avg_w'] == 70.0 and rows[0]['legacy'] and rows[0]['samples_res'] == 'none', 'legacy fields mapped')
with open(jl, 'a') as f:
    f.write('\n' + json.dumps(dict(recs[0], score=15000)) + '\n')
check(st.import_results_jsonl(jl) == 1, 'new lines imported on next start')
# recorder: sessions with samples, then retention to 10 s
rc = Recorder(st, commit_s=3600)
sid = rc.start('work', 'old session')
S = rc.open[sid]
S['t0'] -= 120
for i in range(100):
    S['buf'].append((float(i), {'w': 50.0 + (i % 10), 'tc': 70.0, 'lim': 1 if i % 2 else 0}))
rc.stop(sid)
check(st.sample_count(sid) == 100, 'samples stored')
sm0 = st.session(sid)['summary']
st.update_session(sid, t_end=time.time() - 40 * 86400)
while st.maintenance_step(30, 30):
    pass
s2 = st.session(sid)
check(st.sample_count(sid) == 10 and s2['samples_res'] == '10s', f'retention -> 10 s averages ({st.sample_count(sid)} rows)')
check(s2['summary'] == sm0, 'summary kept after reduction')
r0 = st.samples(sid)[0]
check(abs(r0['w'] - 54.5) < 1e-6 and r0['lim'] == 1, f'averages correct (w {r0["w"]}, lim OR {r0["lim"]})')
sid2 = rc.start('work', 'starred')
rc.stop(sid2)
st.update_session(sid2, starred=1, t_end=time.time() - 40 * 86400)
st.add_samples(sid2, [(0.0, {'w': 1.0}), (1.0, {'w': 2.0})])
while st.maintenance_step(30, 30):
    pass
check(st.sample_count(sid2) == 2, 'starred session never reduced')
st.add_events([{'t': time.time() - 40 * 86400, 'kind': 'marker', 'text': 'old'}])
st.maintenance_step(30, 30)
check(not [e for e in st.events(t0=0) if e['text'] == 'old'], 'old sessionless events deleted')
# baseline / previous
st.set_baseline(rows[1]['id'])
check(st.baseline_for('Cinebench R23 10 min')['id'] == rows[1]['id'], 'one baseline per benchmark')
# unwritable path -> memory fallback
ro = d + '/ro'
os.makedirs(ro)
os.chmod(ro, 0o500)
st3 = Store(ro + '/sub/z.db') if os.geteuid() else Store('/proc/zenbench-nope/z.db')
check(st3.fallback is not None, f'unwritable DB -> memory fallback: {st3.fallback}')
sid3 = st3.new_session(kind='bench', name='x', t_start=time.time())
check(st3.session(sid3)['name'] == 'x', 'fallback store still works')
# CSV import
csvp = d + '/vrlog-x.csv'
with open(csvp, 'w') as f:
    f.write('time,pkg_w,cpu_temp_c,pl1,thermal\n2026-11-01 10:00:00,40.0,70,1,0\n2026-11-01 10:00:01,42.0,72,1,1\n')
cid = st.import_csv_log(csvp)
check(cid and st.sample_count(cid) == 2 and st.session(cid)['summary']['max_w'] == 42.0, 'CSV log import')
print('=== store:', 'all passed' if not F else f'{len(F)} FAILED')
sys.exit(len(F))
