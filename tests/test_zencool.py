"""ZenCool with the fake v1.1 device on a pty: handshake, W lines, modes, curve, garble retry, reset, unplug/replug, alarms, heavy rule, exit"""
import os, sys, time, subprocess, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
R = os.environ['ZENBENCH_ROOT']
for f in ('zc_rx.log', 'zc_unplug', 'zc_reset', 'zc_garble', 'zc_port'):
    try: os.unlink(f'{R}/sim/{f}')
    except OSError: pass
open(f'{R}/sim/zc_temps', 'w').write('34.0 31.5')
open(f'{R}/sim/zc_fault', 'w').write('none')
FAKE = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(__file__), 'fake_zencool.py'), R])
for _ in range(50):
    if os.path.exists(f'{R}/sim/zc_port'): break
    time.sleep(0.1)
os.environ['ZENBENCH_ZENCOOL_PORT'] = '@' + f'{R}/sim/zc_port'
from harness import *
def rx():
    try: return [l.split(' ', 1)[1].strip() for l in open(f'{R}/sim/zc_rx.log')]
    except OSError: return []
st = {}
def mark(w): st['n'] = len(rx())
def new(): return rx()[st.get('n', 0):]
steps = [
    (0.1, lambda w: (sim('load', 0.2), w.settings.set('zencool.heavy_rule', False))),
    ('until', (lambda w: w.zencool.state == 'connected', 6, 'handshake (hello) -> connected')),
    (0.1, lambda w: check(w.zencool.fw == 'ZenCool v1.1' and w.zencool.probes == 2, f'firmware {w.zencool.fw}, probes {w.zencool.probes}')),
    (0.1, mark),
    (3.2, lambda w: check(sum(1 for l in new() if l.startswith('W ')) >= 2, f"W line every tick: {[l for l in new() if l.startswith('W')][:3]}")),
    (0.1, lambda w: (lambda ws: check(ws and abs(float(ws[-1][2:]) - w.last['w']) < 0.15, f"W value = package watts ({ws[-1] if ws else None} vs {w.last['w']:.1f})"))([l for l in new() if l.startswith('W ')])),
    (0.1, lambda w: (mark(w), w.zc_btns['MAX'].emit('clicked'))),
    (1.5, lambda w: check('MAX' in new() and w.last['zc']['mode'] in ('MAX', 'AUTO'), 'Max sent + acked')),
    (1.2, lambda w: check(w.last['zc']['mode'] == 'MAX' and w.zc_btns['MAX'].has_css_class('seg-on'), 'status shows MAX, button lit')),
    (0.1, lambda w: (w.zc_fix.set_value(40), w.zc_btns['FIX'].emit('clicked'))),
    (1.5, lambda w: check('FIX 40' in rx(), 'Fixed 40 % sent')),
    (0.1, lambda w: (mark(w), w.zc_fix.set_value(55), w.zc_fix.set_value(60), w.zc_fix.set_value(65))),
    (1.0, lambda w: check([l for l in new() if l.startswith('FIX')] == ['FIX 65'], f"slider: one command per settled value {[l for l in new() if l.startswith('FIX')]}")),
    (0.1, lambda w: check(w.zencool.cmd_curve(50, 62) and not w.zencool.cmd_curve(50, 70) and not w.zencool.cmd_curve(18, 40), 'curve validation')),
    (1.0, lambda w: check('CURVE 50 62' in rx() and not any(l.startswith('CURVE 50 70') for l in rx()), 'valid curve sent, invalid never sent')),
    (0.1, lambda w: (sim('zc_garble', 1), mark(w), w.zencool.cmd_mode('QUIET'))),
    (3.5, lambda w: check(w.last['zc']['mode'] == 'QUIET', f"garbled command retried and confirmed ({new()})")),
    # reset: hello again -> state re-applied
    (0.1, lambda w: (mark(w), sim('zc_reset', 1))),
    (3.0, lambda w: check('CURVE 50 62' in new() and 'QUIET' in new(), f'after reset the curve and mode are re-applied: {[l for l in new() if not l.startswith("W")]}')),
    # alarms
    (0.1, lambda w: sim('zc_temps', '78.0 31.0')),
    (2.5, lambda w: check(w.last['zc']['alarm'] >> 3 & 1 and w.zc_alarm_lbl.get_visible(), 'HOT alarm >= 75 °C')),
    (0.1, lambda w: sim('zc_temps', '')),
    (2.5, lambda w: check(w.last['zc']['alarm'] >> 2 & 1, 'NO_PROBE alarm')),
    (0.1, lambda w: (sim('zc_temps', '34.0 31.5'), sim('zc_fault', 'notach'))),
    # unplug -> lost, event; replug -> reconnect via monitor (no polling)
    (0.1, lambda w: (sim('zc_fault', 'none'), sim('zc_unplug', 1))),
    ('until', (lambda w: w.zencool.state in ('lost', 'no_device'), 12, 'unplug -> lost')),
    (0.2, lambda w: check(any(e['kind'] == 'zc_lost' for e in w.recorder.recent), 'zc_lost event')),
    (6.0, lambda w: check(w.alerts.state['zc_lost']['fired'], 'zc_lost alert after 5 s')),
    (0.1, lambda w: os.unlink(f'{R}/sim/zc_unplug')),
    ('until', (lambda w: w.zencool.state == 'connected', 8, 'replug -> reconnected by the file monitor')),
    # heavy rule
    (0.1, lambda w: (w.settings.set('zencool.heavy_rule', True), mark(w), sim('load', 0.97))),
    ('until', (lambda w: w.zc_heavy, 50, 'steady load -> heavy rule on')),
    (1.5, lambda w: check('MAX' in new() and w.zc_heavy_lbl.get_visible(), 'heavy: MAX sent, panel says so')),
    (0.1, lambda w: (mark(w), w.zc_btns['QUIET'].emit('clicked'))),
    (1.5, lambda w: check('QUIET' not in new() and (w.zencool.held or {}).get('mode') == 'QUIET', 'user click while heavy is held, not sent')),
    (0.1, lambda w: check(w.last['zc'].get('connected') and w.zc_csv(w.last)[4] != 'n/a', 'CSV columns carry ZenCool values')),
    (0.1, lambda w: (w.zc_rule.__setattr__('OFF_HOLD_S', 3), sim('load', 0.05))),
    ('until', (lambda w: not w.zc_heavy, 90, 'load ends -> heavy released')),
    (1.5, lambda w: check('QUIET' in new(), 'held mode applied on release')),
    (0.1, mark),
]
rc = run(steps)
time.sleep(0.5)
check('AUTO' in new(), f'clean exit sends AUTO ({new()[-3:]})')
FAKE.terminate()
sys.exit(len(FAILS))
