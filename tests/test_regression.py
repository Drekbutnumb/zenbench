"""original v1 checks on the new UI: auto-answer, fan restore on finish / cancel / close, results"""
import os, sys, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
PW = R + '/sys/class/hwmon/hwmon5/pwm1_enable'
fan = lambda: open(PW).read().strip()
steps = [
    (2.5, lambda w: check(w.helper.ready, 'helper ready')),
    (0.1, lambda w: (w.fan_chk.set_active(True), w.bbtns['7zip'].emit('clicked'))),
    (0.6, lambda w: check(fan() == '0', 'fan FULL during 7-Zip')),
    ('until', (lambda w: w.bench is None, 20, '7-Zip finished')),
    (1.0, lambda w: check(fan() == '2', 'fan back to AUTO after finish')),
    (0.1, lambda w: check('ANSWER=[n]' in open(os.environ['XDG_RUNTIME_DIR'] + '/zenbench-7zip.log').read(), 'Phoronix "save results" answered n')),
    (0.1, lambda w: check('Compression 61112 MIPS' in w.result.get_text(), '7-Zip score parsed')),
    (0.1, lambda w: w.bbtns['geekbench'].emit('clicked')),
    (2.0, lambda w: check(fan() == '0', 'fan FULL during Geekbench')),
    (0.1, lambda w: w.cancel_bench()),
    ('until', (lambda w: w.bench is None, 10, 'Geekbench cancelled')),
    (1.0, lambda w: check(fan() == '2' and 'cancelled' in w.result.get_text(), 'fan AUTO after cancel')),
    (0.1, lambda w: w.fan('fan_full')),
    (1.0, lambda w: check(fan() == '0', 'manual fan full before closing the app')),
]
rc = run(steps)
time.sleep(1.5)
check(fan() == '2', 'fan AUTO after the app closed')
sys.exit(len(FAILS))
