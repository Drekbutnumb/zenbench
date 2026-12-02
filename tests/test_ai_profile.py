"""profile synthesis + explanation templates (no GTK)"""
import os, sys, random, copy
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zb_brain as B
from plant import Plant
from zb.core.ai.profile import synthesize, label
from zb.core.ai import explain
F = []
def check(c, m):
    print(('PASS ' if c else 'FAIL ') + m, flush=True)
    c or F.append(m)
plant = Plant(seed=3); br = B.Brain()
rr = random.Random(5); steps = [rr.choice([10, 25, 40, 55, 70, 85]) for _ in range(40)]
for i in range(2400):
    br.step(plant.step(1, 75, 90, 448, steps[int(plant.t // 60) % 40], threads=20))
st = br.status
r = synthesize(st, (75.0, 90.0, 448), 'sustained_multi')
check(r['main'] is None and 'nothing proven' in r['why'] or r['gain_pct'] < 1, f"fresh ledger (75/90): the script is best ({r['why']})")
st2 = copy.deepcopy(st); st2['led'] = {'sus': 88.0, 'burst': 100.0}
r = synthesize(st2, (75.0, 90.0, 448), 'sustained_multi')
check(r['main'] and r['gain_pct'] >= 1 and B.profile_ok(r['main'], (75, 90, 448), 88, 100) is None,
      f"proven 88/100: recommends {label(r['main'])} +{r['gain_pct']:.1f} %")
check(r['main']['pl1'] <= 88 and r['main']['pl2'] <= 100, 'never above the ledger')
st3 = copy.deepcopy(st2); st3['est'] = dict(st2.get('est') or {}, charger=78.0)
r3 = synthesize(st3, (75.0, 90.0, 448), 'sustained_multi')
check(not r3['main'] or r3['main']['pl1'] <= 78, f"charger limit caps PL1 ({r3['main'] and label(r3['main'])})")
codes = ['script_best', 'rec_ready', 'potential', 'wait_steady', 'wait_dwell', 'not_validated', 'not_confident', 'lockout',
         'release_wait', 'fallback', 'lim_thermal', 'lim_vrm', 'lim_vrhot', 'lim_ec', 'lim_charger', 'lim_tdc', 'lim_knee',
         'lim_proven', 'below_floor_event', 'session', 'standby_battery', 'paused', 'failsafe', 'contested',
         'idle', 'active', 'not_material', 'recently_left', 'hourly_limit', 'not_healthy']
check(all(c in explain.T for c in codes), 'every explanation code has a template')
check(explain.say('wait_steady', n=2, left='1:10') == 'Switching when this job has been steady for 2 min (1:10 to go).', 'template renders')
check(explain.say('lim_ec') == 'The EC throttled at', 'missing values never crash')
print('=== ai profile:', 'all passed' if not F else f'{len(F)} FAILED')
sys.exit(len(F))
