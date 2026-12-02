"""work session: events from sim changes, marker, summary, setup, commit rate"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
st = {}
def kinds(w, sid):
    S = w.store.session(sid)
    return [e['kind'] for e in w.store.events(t0=S['t_start'], t1=(S['t_end'] or time.time()) + 1)]
def start(w):
    w.stack.set_visible_child_name('sess')
    P = w.sessions_page
    P.name.set_text('build + emulator')
    P.tags.set_text('dev')
    P.amb.set_text('27')
    w.store.add_setup('pad v1')
    from zb.ui.pages.sessions import refresh_setups
    refresh_setups(w)
    P.setup_dd.set_selected(1)
    st['c0'] = w.store.commits
    st['t0'] = time.monotonic()
    P.start_btn.emit('clicked')
    st['sid'] = P.sid
steps = [
    (0.1, lambda w: sim('load', 0.2)),
    (2.5, start),
    (0.1, lambda w: check(st['sid'] and w.sessions_page.stop_btn.get_sensitive(), f"session started #{st['sid']}")),
    (0.1, lambda w: sim('load', 0.85)),                 # PL1 (bit 10) on
    (4.0, lambda w: sim('batmode', 'assist')),
    (3.0, lambda w: sim('ac', 0)),
    (3.0, lambda w: (sim('ac', 1), sim('batmode', 'charge'), sim('load', 0.2))),
    (0.1, lambda w: (w.sessions_page.mark_entry.set_text('started emulator'), w.sessions_page.mark())),
    (8.0, lambda w: check('Recording' in w.sessions_page.now_lbl.get_text() and 'started emulator' in w.sessions_page.timeline.get_text(),
                          'Now panel + timeline: ' + w.sessions_page.timeline.get_text().split('\n')[0])),
    ('until', (lambda w: time.monotonic() - st['t0'] > 31, 40, 'session running past one commit period')),
    (0.1, lambda w: check(w.store.commits - st['c0'] <= 2, f"commits during 31 s: {w.store.commits - st['c0']} (<= 3/min)")),
    (0.1, lambda w: w.sessions_page.stop_btn.emit('clicked')),
    (0.5, lambda w: check(not w.sessions_page.sid, 'session stopped')),
    (0.1, lambda w: check(all(k in kinds(w, st['sid']) for k in ('limit_on', 'assist_on', 'ac_unplugged', 'ac_plugged', 'marker', 'session_start', 'session_end')),
                          f"events: {sorted(set(kinds(w, st['sid'])))}")),
    (0.1, lambda w: check([e['text'] for e in w.store.events(t0=0) if e['kind'] == 'marker'][0] == 'started emulator', 'marker text stored')),
    (0.1, lambda w: (lambda S, n: check(S['summary']['n'] == n and n >= 30 and abs(S['summary']['max_w'] - max(r['w'] for r in w.store.samples(S['id']) if r['w'])) < 1e-6,
                                        f"summary matches samples (n {S['summary']['n']} = {n}, max {S['summary']['max_w']:.1f} W)"))(
        w.store.session(st['sid']), w.store.sample_count(st['sid']))),
    (0.1, lambda w: (lambda S: check(S['setup_id'] == w.store.setups()[0]['id'] and S['tags'] == 'dev' and S['conditions'].get('ambient_c') == 27.0,
                                     f"setup/tags/ambient stored: {S['setup_id']} {S['tags']} {S['conditions'].get('ambient_c')}"))(w.store.session(st['sid']))),
    (0.1, lambda w: check(w.settings.get('sessions.last_setup') == w.store.setups()[0]['id'], 'last setup remembered')),
    # logger also records a 'log' session
    (0.1, lambda w: w.start_log()),
    (3.0, lambda w: w.stop_log()),
    (0.5, lambda w: check(w.store.sessions(kind='log') and w.store.sample_count(w.store.sessions(kind='log')[0]['id']) >= 2,
                          'logger run stored as a log session')),
    (0.1, lambda w: w.dialog and w.dialog.force_close()),
    # Ctrl+M focuses the marker entry on the Sessions page
    (0.1, lambda w: w.stack.set_visible_child_name('bench')),
    (0.1, lambda w: w.shortcut_mark()),
    (0.3, lambda w: check(w.stack.get_visible_child_name() == 'sess', 'Ctrl+M opens Sessions')),
]
rc = run(steps)
sys.exit(len(FAILS))
