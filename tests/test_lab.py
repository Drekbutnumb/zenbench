"""Mod Lab page: protocol runs all steps (fast mode), lab run stored, cancel; sweep with 2 presets restores the script."""
import os, sys
os.environ['ZENBENCH_LAB_FAST'] = '4'
os.environ['ZENBENCH_LOAD_CMD'] = 'for i in 1 2 3 4 5 6 7 8; do echo "{\\"t\\": $i, \\"work\\": 100}"; sleep 1; done'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
st = {}


def sz(w):
    w.set_default_size(1440, 900)


def nlab(w):
    return len(w.store.sessions(kind='lab'))


steps = [(0.1, sz), (2, lambda w: w.stack.set_visible_child_name('lab')),
         (1, lambda w: check(w.lab_page is not None, 'page built on first show')),
         (0.1, lambda w: st.update(n0=nlab(w))),
         (0.1, lambda w: w.lab_page.run_protocol()),
         ('until', (lambda w: w.lab_page.lab.state['load'] == 'running', 60, 'protocol reaches Load')),
         (1.5, lambda w: shot('lab-run')),
         ('until', (lambda w: w.lab_page.lab.done, 60, 'protocol finishes')),
         (0.5, lambda w: check(w.lab_page.lab.result == 'ok' and nlab(w) == st['n0'] + 1, f'one lab run stored ({w.lab_page.lab.result})')),
         (0.1, lambda w: check(not w.lab_page.load.running(), 'load stopped')),
         (0.1, lambda w: [c.set_active(p in ('90_45', '90_55')) for p, c in w.lab_page.sweep_checks.items()]),
         (0.1, lambda w: w.lab_page.run_sweep()),
         ('until', (lambda w: w.lab_page.sweep.done, 90, 'sweep finishes')),
         (2, lambda w: check(len(w.lab_page.sweep_rows) == 2 and all(r['score'] for r in w.lab_page.sweep_rows),
                             f'2 sweep rows with scores {[r["score"] for r in w.lab_page.sweep_rows]}')),
         (0.1, lambda w: check(not (w.power or {}).get('override'), 'limits restored to the script')),
         (0.5, lambda w: shot('lab-done')),
         (0.1, lambda w: w.lab_page.run_protocol()),
         (3, lambda w: w.lab_page.cancel()),
         (0.5, lambda w: check(w.lab_page.lab.done and w.lab_page.lab.result == 'cancelled' and not w.lab_page.load.running(),
                               'cancel stops the protocol and the load')),
         ]
sys.exit(run(steps))
