"""Phase 5 gates: hidden + unpinned = 0 read_sensors; open categories only; search; pins; stats reset."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
from zb.perf import PERF

st = {}


def sz(w):
    w.set_default_size(1440, 900)
    w.settings.set('sensors.pinned', [])
    w.settings.set('ui.strip_pins', [])


def mark(w):
    st['n0'] = PERF.get('read_sensors', 0)


steps = [(0.1, sz), (0.1, lambda w: w.stack.set_visible_child_name('log')), (0.5, mark),
         (5, lambda w: check(PERF.get('read_sensors', 0) == st['n0'], f"hidden + unpinned: {PERF.get('read_sensors', 0) - st['n0']} read_sensors")),
         (0.1, lambda w: w.stack.set_visible_child_name('sens')),
         ('until', (lambda w: w.sensors.values.get('t.cpu_ec') is not None, 10, 'temperatures read once shown')),
         (3, lambda w: shot('sens')),
         (0.1, lambda w: check(w.sensors.values.get('l.msr_pl1') is None, 'closed category (Power limits) not read')),
         (0.1, lambda w: w.sensors_page.cats['Power'].toggle(True)),
         ('until', (lambda w: w.sensors.values.get('p.pl1pct') is not None, 10, 'opening Power reads it')),
         (0.1, lambda w: w.sensors_page.search.set_text('board')),
         (1.5, lambda w: check(any(r.name.get_visible() for r in w.sensors_page.cats['Temperatures'].rows.values()) and
                               not w.sensors_page.cats['Power'].widget.get_visible(), 'search filters to matching rows')),
         (0.1, lambda w: w.sensors_page.search.set_text('zzzz')),
         (1, lambda w: check(w.sensors_page.empty.get_visible(), 'empty search state')),
         (0.1, lambda w: w.sensors_page.search.set_text('')),
         (0.1, lambda w: w.sensors_page.set_pin('t.board', True)),
         (0.5, lambda w: check('Board' in (w.strip.pins.get_first_child().get_text() if w.strip.pins.get_first_child() else ''), 'pinned sensor in header')),
         (0.1, lambda w: w.stack.set_visible_child_name('log')),
         (0.1, mark),
         (4, lambda w: check(PERF.get('read_sensors', 0) > st['n0'], 'pinned sensor still read while page hidden')),
         (0.1, lambda w: (w.sensors.reset_stats(), check(w.sensors.stat('t.board')[0] is None, 'reset clears min/max'))),
         (0.1, lambda w: w.sensors_page.set_pin('t.board', False)),
         (0.1, lambda w: w.sensors_page.cats['Power'].toggle(False)),
         ]
sys.exit(run(steps))
