"""Mod Lab protocol, sweep abort/restore, cooldown gate (virtual clock, no GTK)"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from zb.core.lab import Lab, Sweep, Cooldown, best_sweep_row
F = []
def check(c, m):
    print(('PASS ' if c else 'FAIL ') + m, flush=True)
    c or F.append(m)
T = [0.0]; clock = lambda: T[0]
log = []
running = {'load': False, 'cb': False}
acts = {'precheck': lambda: None, 'start_load': lambda s: (log.append(('load', s)), running.update(load=True)),
        'stop_load': lambda: (log.append(('stop',)), running.update(load=False)),
        'start_cinebench': lambda: (log.append(('cb',)), running.update(cb=True)), 'bench_running': lambda: running['cb'],
        'mark': lambda t: log.append(('mark', t)), 'record': lambda x: log.append(('rec', x))}
L = Lab({'load_min': 1, 'idle_s': 10, 'recovery_s': 20, 'cinebench': True, 'cool_c': 50}, acts, clock=clock)
L.start()
temp = [70.0]
for i in range(400):
    T[0] += 1
    if L.steps[L.i] == 'cinebench' and T[0] - L.t_step > 30:
        running['cb'] = False
    temp[0] = max(45.0, temp[0] - 0.5)
    L.tick({'tc': temp[0]})
    if L.done:
        break
marks = [x[1] for x in log if x[0] == 'mark']
check(L.done and L.result == 'ok' and marks == ['Lab: Pre-check', 'Lab: Cooldown', 'Lab: Idle baseline', 'Lab: Load', 'Lab: Recovery',
                                                 'Lab: Cinebench 10 min', 'Lab: Report'], f'all steps in order ({L.result})')
check(('load', 60) in log and ('stop',) in log and ('cb',) in log and log.count(('rec', 'stop')) == 1, 'load, stop, cinebench, one record stop')
log.clear(); running['load'] = False
L2 = Lab({'load_min': 1, 'idle_s': 1, 'cool_c': 99}, acts, clock=clock); L2.start()
for i in range(40):
    T[0] += 1; L2.tick({'tc': 40})
L2.cancel()
check(L2.done and L2.result == 'cancelled' and ('stop',) in log and not running['load'], 'cancel during load stops the load')
L3 = Lab({}, dict(acts, precheck=lambda: 'charger offline'), clock=clock); L3.start()
check(L3.done and L3.result == 'charger offline', 'pre-check failure stops the protocol')
# cooldown
c = Cooldown(50, 100, clock)
r = None
for t in (60, 58, 55, 52, 50, 49, 49, 49, 49, 49, 49, 49):
    for _ in range(5):
        T[0] += 1; r = c.feed(t)
check(r == 'done', 'cooldown done when <= target and stable 30 s')
c = Cooldown(40, 30, clock)
for _ in range(31):
    T[0] += 1; r = c.feed(70)
check(r == 'timeout', 'cooldown times out (flagged)')
# sweep: abort on unplug restores
restored = []
sl = []
SW = Sweep(['90_45', '90_55', '90_65'], 1, {'apply': lambda it, cb: (sl.append(it), cb(True)), 'start_load': lambda s: sl.append('load'),
                                            'stop_load': lambda: sl.append('stop'), 'restore': lambda: restored.append(1),
                                            'record': lambda it, x: {'item': it, 'score': 100} if x == 'stop' else None}, cool_c=99, clock=clock)
SW.start()
for i in range(100):
    T[0] += 1; SW.tick({'tc': 40}, ac=True)
SW.tick({'tc': 40}, ac=False)
check(SW.done and SW.result == 'charger unplugged' and restored == [1] and sl.count('load') == sl.count('stop'), f'unplug aborts the sweep, no load left running, restores ({sl})')
check(sl[0] == '90_45' and all(isinstance(x, str) for x in sl), 'only table names are applied')
SW2 = Sweep(['90_45'], 1, {'apply': lambda it, cb: cb(False, 'refused: charger is offline'), 'start_load': lambda s: None,
                           'stop_load': lambda: None, 'restore': lambda: restored.append(2), 'record': lambda it, x: None}, clock=clock)
SW2.start()
check(SW2.done and 'charger' in SW2.result and restored[-1] == 2, 'refused preset aborts + restores')
check(best_sweep_row([{'score': 10, 'thermal_pct': 5}, {'score': 9, 'thermal_pct': 1}, {'score': 12, 'prochot_pct': 1}])['score'] == 9,
      'best row: highest score without thermal/PROCHOT/assist')
print('=== lab unit:', 'all passed' if not F else f'{len(F)} FAILED')
sys.exit(len(F))
