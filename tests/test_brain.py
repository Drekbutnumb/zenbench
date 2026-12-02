"""AI brain against the plant: identification, forecast error, fan terms, classes, profile rules, never-below-script,
auto-switch anti-flapping, supervisor, persistence, purity (no GTK)"""
import os, sys, math, json, ast, random
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zb_brain as B
from plant import Plant, steady, bursty, idle_spikes, alternate
F = []
def check(c, m):
    print(('PASS ' if c else 'FAIL ') + m, flush=True)
    c or F.append(m)
# purity
src = open(B.__file__).read()
tree = ast.parse(src)
imports = [n.names[0].name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))] + \
          [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
bad_names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id in ('open', 'exec', 'eval', '__import__', 'os', 'subprocess')}
check(set(i for i in imports if i) <= {'math'} and not bad_names, f'brain imports math only, no open/exec/eval/os ({imports}, {bad_names})')

def run(brain, plant, load, secs, pl=(75, 90, 448), fans=lambda t: (False, False), every=None):
    out = []
    for i in range(int(secs)):
        d, th = load(plant.t)
        f1, f2 = fans(plant.t)
        s = plant.step(1.0, pl[0], pl[1], pl[2], d, threads=th, fan1=f1, fan2=f2)
        st = brain.step(s)
        if every:
            every(s, st)
        out.append((s, st))
    return out

# 1. identification + forecast with stepped load and whole-degree readings
rnd = random.Random(5)
plant = Plant(seed=3)
brain = B.Brain(floor=(75.0, 90.0, 448.0), trip=98.0)
steps = [rnd.choice([10, 25, 40, 55, 70, 85]) for _ in range(40)]
load = lambda t: (steps[int(t // 60) % len(steps)], 20)
fan_sched = lambda t: (int(t // 300) % 3 == 1, int(t // 420) % 3 == 2)
run(brain, plant, load, 2400, fans=fan_sched)
rt_true = sum(plant.p['R']) + plant.p['R_f']
rt_est = brain.cpu.r_tot(0, 0, 0, 0)
check(abs(rt_est - rt_true) / rt_true < 0.10, f'R_tot identified within 10 % ({rt_est:.3f} vs {rt_true:.3f} °C/W)')
check(brain.cpu.sig15 < 1.0, f'15 s forecast RMS {brain.cpu.sig15:.2f} °C (< 1.0)')
g1, g2 = brain.cpu.th('G_1'), brain.cpu.th('G_2')
check(g1 < g2, f'fan terms ranked right: Fan 1 helps more than Fan 2 (G1 {g1:.2f} < G2 {g2:.2f} per 100 W·rho)')
check(all(B.LO[i] <= v <= B.HI[i] for i, v in enumerate(brain.cpu.rls.th)), 'parameters inside bounds')
st = brain.status
check(st['ok'] and 70 < st['est']['thermal_sus'] < 160, f"sustained estimate {st['est']['thermal_sus']:.0f} W plausible")
m_T, t_lim, t_static = brain.margins()
check(t_lim <= min(98 - 2, 96) and t_static <= t_lim, f'target {t_lim:.1f} <= min(trip-2, 96), static {t_static:.1f}')
s = plant.step(1, 75, 90, 448, 30); s['trip'] = 90.0
brain.step(s)
check(brain.margins()[1] <= 88, 'trip moved to 90 is followed within one step')

# 2. classes
def classes(load, secs, seed=1):
    pl, br = Plant(seed=seed), B.Brain()
    seen = []
    run(br, pl, load, secs, every=lambda s, st: seen.append(st['job']['raw']))
    return seen, br
seen, _ = classes(steady(80, 20), 400)
check(seen[-1] == 'sustained_multi', f'steady all-core -> {seen[-1]}')
seen, _ = classes(steady(35, 4), 600)
check(seen[-1] == 'sustained_few', f'steady few-core -> {seen[-1]}')
seen, _ = classes(bursty(), 900)
check(seen[-1] == 'bursty', f'builds pattern -> {seen[-1]}')
seen, _ = classes(idle_spikes(), 1800)
check(set(seen[60:]) <= {'idle', 'light'}, f'idle spikes never leave idle/light ({sorted(set(seen[60:]))})')
def dither(t):
    return (45 + 5 * math.sin(t / 3), 20)
seen, _ = classes(dither, 600)
chg = sum(1 for a, b in zip(seen[120:], seen[121:]) if a != b)
check(chg <= 600 / 30, f'dithering 40-50 W: raw class changes {chg} (<= 1 per 30 s)')

# 3. profile rules + never below the script (energy delivered at every second)
script = (75.0, 90.0, 448)
rnd = random.Random(11)
acc = 0
worse = 0
for _ in range(2000):
    m = {'pl1': rnd.randrange(40, 200) / 2, 'pl2': rnd.randrange(60, 240) / 2, 'tau': rnd.choice((8, 16, 28, 56, 112, 224, 448))}
    if B.profile_ok(m, script) is None:
        acc += 1
        a1 = a2 = 0.0
        e1 = e2 = 0.0
        for t in range(1800):
            p1, a1 = B.limiter_power(200, m['pl1'], m['pl2'], m['tau'], a1, 1.0)
            p2, a2 = B.limiter_power(200, script[0], script[1], script[2], a2, 1.0)
            if p1 < p2 - 1e-6:
                worse += 1
                break
check(acc > 20 and worse == 0, f'{acc} accepted random profiles: power never below the script at any second ({worse})')
check(B.profile_ok({'pl1': 75, 'pl2': 75, 'tau': 448}, script) is not None, 'PL1 = PL2 rejected')
check(B.profile_ok({'pl1': 70, 'pl2': 95, 'tau': 448}, script) is not None, 'below the script rejected')
check(B.profile_ok({'pl1': 80, 'pl2': 95, 'tau': 56}, script) is not None, 'short tau below PL2 rejected (family rule)')
check(B.profile_ok({'pl1': 92, 'pl2': 100, 'tau': 28}, script) is None, 'family A (PL1 >= script PL2) any tau accepted')
check(B.profile_ok({'pl1': 85, 'pl2': 100, 'tau': 448}, script, ledger_sus=80) is not None, 'above the ledger rejected')
# a quiet release happens only at idle/light (nothing to lose); safety fallbacks go to the script at once
# 4. auto switching anti-flap, virtual time (with the model trained in part 1)
import copy
TRAINED = copy.deepcopy(brain)
prof = {'sustained_multi': {'id': 'p1', 'validated': True, 'main': {'pl1': 92, 'pl2': 100, 'tau': 28}, 'fan1': 'full', 'fan2': 'auto'},
        'sustained_few': {'id': 'p2', 'validated': True, 'main': {'pl1': 80, 'pl2': 95, 'tau': 448}, 'fan1': 'auto', 'fan2': 'auto'},
        'bursty': {'id': 'p3', 'validated': True, 'main': {'pl1': 92, 'pl2': 100, 'tau': 28}, 'fan1': 'auto', 'fan2': 'auto'}}
def scenario(load, secs, seed=4):
    import copy
    pl, br, au = Plant(seed=seed), copy.deepcopy(TRAINED), B.AutoSwitch()
    br.cls = B.Classifier(); br.F = B.Filters(); br.F.reset(8.0); br.cpu.pending = []; br.resume_t = -1e9
    br.T_change_t = br.fans_change_t = br.ac_change_t = -1e9
    acts = []
    for i in range(int(secs)):
        d, th = load(pl.t)
        cur = au.active['prof']['main'] if au.active else {'pl1': 75, 'pl2': 90, 'tau': 448}
        s = pl.step(1.0, cur['pl1'], cur['pl2'], cur['tau'], d, threads=th)
        st = br.step(s)
        dec = au.decide(pl.t, st, prof)
        if dec[0] == 'apply':
            au.applied(pl.t, dec[1], dec[2])
            acts.append((pl.t, 'apply', dec[1]))
        elif dec[0] == 'release':
            au.released(pl.t)
            acts.append((pl.t, 'release', None))
    return acts
a = scenario(idle_spikes(), 3600)
check(a == [], f'idle spikes for 60 min: 0 changes ({a[:3]})')
a = scenario(lambda t: (85, 20) if t < 1800 else (6, 2), 3000)
ap = [x for x in a if x[1] == 'apply']; rl = [x for x in a if x[1] == 'release']
check(len(ap) == 1 and 100 <= ap[0][0] <= 260 and len(rl) == 1 and 1800 + 590 <= rl[0][0] <= 1800 + 700,
      f'render 30 min: 1 switch ({[round(x[0]) for x in ap]}), 1 release 10 min after ({[round(x[0]) for x in rl]})')
a = scenario(alternate(steady(85, 20), steady(35, 4), 90), 3600)
check(len(a) == 0, f'alternating every 90 s: 0 switches ({len(a)})')
a = scenario(alternate(steady(85, 20), steady(35, 4), 240), 3600)
ap = [x[0] for x in a if x[1] == 'apply']
check(all(b - a_ >= 599 for a_, b in zip(ap, ap[1:])) and len(ap) <= 4, f'alternating every 4 min: <= 1 change / 10 min ({[round(x) for x in ap]})')
a = scenario(bursty(20, 70), 3600)
check(len([x for x in a if x[1] == 'apply']) <= 1, f'dev pattern: <= 1 switch ({len(a)})')
a = scenario(lambda t: (85, 20) if (t % 1080) < 900 else (6, 2), 2000)
check(len([x for x in a if x[1] == 'release']) == 0 or a[-1][0] > 1080 + 600, 'two renders 3 min apart: no release between them')
# hostile stub: decide says apply every tick -> AutoSwitch rate limits still hold
au = B.AutoSwitch()
t = 0.0; ch = []
st = {'job': {'raw': 'sustained_multi', 'stable_s': 999, 'conf': 1.0}, 'E': {'30': 80}, 'conf': 1.0}
for i in range(7200):
    t += 1
    pid = 'x' + str(i % 7)
    profs = {'sustained_multi': {'id': pid, 'validated': True, 'main': {'pl1': 80 + i % 7 * 3, 'pl2': 100, 'tau': 448}, 'fan1': 'auto', 'fan2': 'auto'}}
    d = au.decide(t, st, profs)
    if d[0] == 'apply':
        au.applied(t, d[1], d[2]); ch.append(t)
check(all(b - a_ >= 600 for a_, b in zip(ch, ch[1:])) and max(sum(1 for x in ch if s0 <= x < s0 + 3600) for s0 in range(0, 3601, 60)) <= 4,
      f'hostile requests: changes >= 10 min apart and <= 4/hour ({len(ch)} in 2 h)')
# supervisor
check(B.supervisor({'T': 97, 'trip': 98, 'fc': [], 'tgt': 92}, {'lim': {}}) == ['at the throttle point'], 'supervisor: trip-1')
check('EC throttled' in B.supervisor({'T': 70, 'trip': 98}, {'lim': {'EC-PROCHOT': True}}), 'supervisor: EC')
# 5. learned limits: EC event from pre-event power; below the floor -> explained, not lowered
pl = Plant(seed=6, charger_w=90.0)
br = B.Brain()
run(br, pl, lambda t: (60, 20) if t < 300 else (82, 20), 600, pl=(95, 100, 448))
check(br.charger.get('w0') is not None and 60 < br.charger['w0'] < 80, f"charger limit bracketed ({br.charger.get('w0')}, true 68.6)")
run(br, pl, steady(95, 20), 200, pl=(95, 100, 448))
check(br.ec and min(v['w'] for v in br.ec.values()) > 60, f'EC event learned from pre-event power ({ {k: round(v["w"]) for k, v in br.ec.items()} })')
# 6. persistence round trip + corrupt tolerance
d = json.loads(json.dumps(brain.dump()))
b2 = B.Brain(); check(b2.load(d) and abs(b2.cpu.r_tot() - brain.cpu.r_tot()) < 1e-9, 'state round trip')
d['cpu']['theta'][0] = float('nan')
b3 = B.Brain(); b3.load(d)
check(all(math.isfinite(v) for v in b3.cpu.rls.th), 'corrupt part falls back to priors')
check(not B.Brain().load({'version': 9}), 'unknown version refused')
# 7. step cost
import time as _t
pl, br = Plant(seed=9), B.Brain()
t0 = _t.perf_counter()
run(br, pl, steady(50), 2000)
per = (_t.perf_counter() - t0) / 2000 * 1000
check(per < 2.0, f'brain step + plant {per:.2f} ms (target <= 0.3 ms for the brain alone on the laptop)')
print('=== brain:', 'all passed' if not F else f'{len(F)} FAILED')
sys.exit(len(F))
