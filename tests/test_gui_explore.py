"""Calibration card: idle -> start -> soak/test (load follows want_load) -> lane warning -> Stop restores."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *

R = os.environ['ZENBENCH_ROOT']
ov = lambda: os.path.exists(R + '/run/zenbench/override')


def sz(w):
    w.set_default_size(1440, 900)
    open(R + '/sim/plant_d', 'w').write('1')
    open(R + '/sim/plant', 'w').write('1')
    w.helper.request('explore_stop', lambda m: None)


def go(w):
    w.stack.set_visible_child_name('ai')
    w.ai_page._send_mode('advise')


steps = [(0.1, sz), (2, go), ('until', (lambda w: w.ai_mode == 'advise', 10, 'AI recommends on')),
         (1, lambda w: w.ai_page.calib.stack.set_visible_child_name('idle')),
         (0.5, lambda w: shot('calib-idle')),
         (0.1, lambda w: w.ai_page.calib.start()),
         ('until', (lambda w: getattr(w, 'exploring', False), 10, 'calibration running')),
         (2, lambda w: check(any('Calibration running' in t for _, t in w.vitals.warnings()), 'lane warning shown')),
         ('until', (lambda w: w.ai_page.calib.load and w.ai_page.calib.load.running(), 420, 'load starts for the first test')),
         (8, lambda w: shot('calib-run')),
         (0.1, lambda w: check(bool(w.ai_page.calib.now.get_text()), 'current test shown: ' + w.ai_page.calib.now.get_text())),
         (0.1, lambda w: w.ai_page.calib.stop()),
         ('until', (lambda w: not getattr(w, 'exploring', True), 10, 'stopped')),
         (4, lambda w: check(not w.ai_page.calib.load.running() and not ov(), f'load stopped and script back ({type(w.ai_page.calib.load).__name__})')),
         (0.1, lambda w: (open(R + '/sim/plant_d', 'w').write('0'), open(R + '/sim/plant', 'w').write('0'))),
         (0.1, lambda w: w.ai_page._send_mode('manual'))]
sys.exit(run(steps))
