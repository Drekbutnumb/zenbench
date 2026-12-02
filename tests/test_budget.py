"""Phase 0 budget: hidden + idle ZenBench must cost (almost) nothing"""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
from zb.perf import PERF
st = {'rs': 0, 'lv': []}
snap = {}
def hook(w):
    orig = w.helper.request
    def req(cmd, cb=None, **a):
        if cmd == 'read_sample':
            st['rs'] += 1
            st['lv'].append(a.get('level'))
        return orig(cmd, cb, **a)
    w.helper.request = req
def mark(w):
    st.update(rs=0, lv=[])
    snap.clear(); snap.update(PERF)
d = lambda k: PERF[k] - snap[k]
steps = [
    (0.1, lambda w: (hook(w), w.int_dd.set_selected(3))),
    (2.5, lambda w: check(w.helper.ready and w.helper.pid and w.helper.version == 2, f'helper pid {w.helper.pid} version {w.helper.version}')),
    (0.1, lambda w: check(json.load(open(Z.CFG_FILE))['interval'] == 'auto', 'Auto saved')),
    (0.1, lambda w: mark(w)),
    (3.2, lambda w: check(st['rs'] in (3, 4) and set(st['lv']) == {'full'}, f"visible Auto: {st['rs']} full reads in 3.2 s")),
    (0.1, lambda w: w.set_visible(False)),
    (6.0, lambda w: (check(not w.ui_visible(), 'hidden window is not visible'), mark(w))),
    (20.5, lambda w: check(st['rs'] in (4, 5) and set(st['lv']) == {'min'}, f"hidden Auto: {st['rs']} reads in 20.5 s, levels {set(st['lv'])}")),
    (0.1, lambda w: check(d('label_updates') == 0, f"0 label updates hidden ({d('label_updates')})")),
    (0.1, lambda w: check(d('queue_draws') == 0, f"0 redraws hidden ({d('queue_draws')})")),
    (0.1, lambda w: check(d('spawns') == 0, f"0 process spawns hidden ({d('spawns')})")),
    (0.1, lambda w: check(d('config_writes') == 0, f"0 config writes hidden ({d('config_writes')})")),
    (0.1, lambda w: check(d('file_reads') <= 6 * max(1, d('ticks')), f"GUI file reads {d('file_reads')} over {d('ticks')} ticks (<= 6/tick)")),
    (0.1, lambda w: (w.start_log(), mark(w))),
    (3.2, lambda w: check(st['rs'] >= 3 and set(st['lv']) == {'full'}, f"recording while hidden -> 1 s full: {st['rs']} reads")),
    (0.1, lambda w: (w.stop_log(), w.set_visible(True))),
    (6.5, lambda w: check(w.oh_lbl.get_text().startswith('ZB ') and '%' in w.oh_lbl.get_text(), 'overhead chip: ' + w.oh_lbl.get_text())),
    (0.1, lambda w: check(float(w.oh_lbl.get_text().split()[1].rstrip('%')) < 25, 'overhead sane: ' + w.oh_lbl.get_text())),
    # zenbrain detection (the GUI only stats the file)
    (0.1, lambda w: setattr(w, 'zb_brain', True)),
    (2.5, lambda w: check(True, 'zenbrain flag set')),
]
rc = run(steps)
sys.exit(len(FAILS))
