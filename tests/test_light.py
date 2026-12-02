"""light-mode behaviour: per-app scan only on the Memory tab, sample-rate selector, remembered tab"""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
st = {'mt': 0, 'rs': 0}
def hook(w):
    orig = w.helper.request
    def req(cmd, cb=None, **a):
        if cmd == 'mem_top': st['mt'] += 1
        if cmd == 'read_sample': st['rs'] += 1
        return orig(cmd, cb, **a)
    w.helper.request = req
cfg = lambda: json.load(open(Z.CFG_FILE))
steps = [
    (0.1, lambda w: (hook(w), w.stack.set_visible_child_name('bench'))),
    (7.0, lambda w: check(st['mt'] == 0, f"no per-app memory scan while on the Benchmarks tab ({st['mt']} scans)")),
    (0.1, lambda w: check(cfg()['tab'] == 'bench', 'last tab saved')),
    (0.1, lambda w: w.stack.set_visible_child_name('mem')),
    (2.5, lambda w: check(st['mt'] >= 1 and w.memtop_grid.get_child_at(0, 1) is not None, f"scan starts when Memory tab opens ({st['mt']})")),
    (0.1, lambda w: check(w.ppd is None and w.st['prof'].get_text() in ('n/a', ''), 'no power-profiles D-Bus here -> CLI fallback, no crash')),
    (0.1, lambda w: (w.int_dd.set_selected(2), st.update(rs=0))),
    (10.5, lambda w: check(st['rs'] in (2, 3), f"5 s sample rate: {st['rs']} reads in 10.5 s")),
    (0.1, lambda w: check(cfg()['interval'] == '5', 'sample rate saved')),
    (0.1, lambda w: (w.int_dd.set_selected(0), st.update(rs=0))),
    (3.2, lambda w: check(st['rs'] in (3, 4), f"back to 1 s: {st['rs']} reads in 3.2 s")),
    (0.1, lambda w: check(w.ui_visible(), 'window counts as visible')),
]
rc = run(steps)
check(json.load(open(Z.CFG_FILE))['tab'] == 'mem', 'reopens on the last tab (Memory)')
sys.exit(len(FAILS))
