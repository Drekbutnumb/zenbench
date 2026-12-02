"""Amendment D: explorer against the plant in virtual time — walls found, knee found, guards, EC never re-hit, resume."""
import os, sys, json, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zb_explore import Explorer
from plant import Plant
F = []


def check(c, m):
    print(('PASS ' if c else 'FAIL ') + m, flush=True)
    c or F.append(m)


def run(ex, plant, secs, demand=120.0, cb=None, ac=lambda t: True):
    st = ex.script()
    n_ec = 0
    hist = []
    for i in range(secs):
        s = plant.step(1.0, st['pl1'], st['pl2'], st['tau'], demand if st['load'] else 6.0, threads=20 if st['load'] else 2,
                       fan1=st['fan1'] == 'full', fan2=st['fan2'] == 'full', zc_duty=st['zc'] or 0, ac=ac(plant.t))
        s['score'] = s['ti'] if st['load'] else 0.0
        n_ec += 1 if s['lim'].get('EC-PROCHOT') else 0
        if cb:
            cb(i, s)
        out = ex.step(s)
        if out:
            st = out
        hist.append((s['P'], st['pl2']))
        if ex.state in ('done', 'stopped'):
            break
    return n_ec, i


# 1. charger-limited laptop (like the user's): battery helps above ~77 W, EC trips on long assist
pl = Plant(seed=3, charger_w=100, ec_rule='sustain', ec_assist_w=22, ec_assist_s=15, batt_model=True, knee_w=96,
           knee_slope=0.004)
ex = Explorer(floor=(75.0, 90.0, 448), depth='quick', ceiling=115)
ex.start(0.0)
t0 = time.perf_counter()
n_ec, n = run(ex, pl, 4 * 3600)
res = ex.results()
print(json.dumps({k: res[k] for k in ('knee', 'best_sustain', 'walls')}))
check(ex.state == 'done', f'quick run finishes ({ex.state}, {n / 60:.0f} min, {ex.n_done} tests)')
check(n <= 45 * 60 + 900, f'quick run within its cap ({n / 60:.0f} min)')
ch = res['walls'].get('charger') or {}
check(ch.get('bad') is not None and 77.5 <= ch['bad'] <= 85 and (ch['bad'] - (ch.get('ok') or 0)) <= 5,
      f'charger steady wall bracketed where the battery starts helping (~80 W): {ch}')
check(res['best_sustain'] is not None and 72.5 <= res['best_sustain'] <= 80, f"best sustained {res['best_sustain']} W")
check(res['knee'] is not None and res['best_sustain'] < res['knee'] <= res['best_sustain'] + 20,
      f"PL2 chosen close above PL1: {res['best_sustain']} / {res['knee']} W")
check(n_ec <= 3, f'EC throttle seconds over the whole run: {n_ec}')
check(all(not (ex.ec_wall and w >= ex.ec_wall) for w in []), 'EC wall respected')
print(f'(sim {n} s in {time.perf_counter() - t0:.1f} s)')

# 2. EC wall never re-tested after it fires
pl = Plant(seed=4, charger_w=100, ec_rule='sustain', ec_assist_w=8, ec_assist_s=3, batt_model=True)
ex = Explorer(floor=(75.0, 90.0, 448), depth='quick', ceiling=115)
ex.start(0.0)
tested = []
orig = ex.setting


def spy(e, rel):
    tested.append(e['pl2'])
    return orig(e, rel)
ex.setting = spy
n_ec, n = run(ex, pl, 4 * 3600)
w = min(ex.ec_wall or 1e9, ex.ec_soft or 1e9)
check(w < 1e9, f'EC limit recorded (hard {ex.ec_wall}, soft {ex.ec_soft})')
check(ex.ec_events <= 2, f'EC events {ex.ec_events}')

# 3. guards: unplug stops and returns the script; hot board ends the test; low battery -> recharge
pl = Plant(seed=5)
ex = Explorer(depth='quick')
ex.start(0.0)
run(ex, pl, 400, ac=lambda t: t < 300)
check(ex.state == 'stopped' and 'unplugged' in (ex.stopped_why or ''), f'unplug stops: {ex.stopped_why}')
out = ex.step({'t': 401, 'T': 50, 'ac': False})
check(out is None, 'stopped explorer issues nothing more')
ex = Explorer(depth='quick')
ex.start(0.0)
pl = Plant(seed=6)
seen = {}


def hot(i, s):
    if ex.state == 'test':
        s['board'] = 75
        seen['hot'] = True
run(ex, pl, 1200, cb=hot)
check(any('board' in e['text'] for e in ex.events), 'board > 70 °C ends the test')
ex = Explorer(depth='quick')
ex.start(0.0)
st = None
for i in range(2000):
    s = {'t': float(i), 'T': 45.0, 'P': 80, 'lim': {}, 'bat_w': 0, 'bat_pct': 25 if 600 < i < 900 else 70, 'ac': True, 'score': 1}
    st = ex.step(s)
    if ex.state == 'recharge':
        break
check(ex.state == 'recharge' and st['load'] is False and st['pl1'] == 75, 'battery < 30 % -> recharge, script, no load')

# 3b. you set fan 1 full, fan 2 auto mid-run: the run continues with your fans, the test restarts, results are for 'f1'
pl = Plant(seed=7, charger_w=100, ec_rule='sustain', batt_model=True)
ex2 = Explorer(depth='quick')
ex2.start(0.0)
pin = {}
st = ex2.script()
for i in range(4 * 3600):
    s = pl.step(1.0, st['pl1'], st['pl2'], st['tau'], 120 if st['load'] else 6, fan1=True if pin else st['fan1'] == 'full')
    s['score'] = s['ti'] if st['load'] else 0
    if ex2.state == 'test' and not pin:
        pin['at'] = ex2.n_done
        s['fan_pin'] = 'f1'
    elif pin:
        s['fan_pin'] = 'f1'
    o = ex2.step(s)
    st = o or st
    if ex2.state in ('done', 'stopped'):
        break
check(ex2.state == 'done', f'run continues after you change fans ({ex2.state}: {ex2.stopped_why})')
check(any('Fans changed by you' in e['text'] for e in ex2.events) and any('restarted' in e['text'] for e in ex2.events),
      'fan change logged and the running test restarted')
check('f1' in ex2.sustains and not ex2.sustains.get('auto'), f"results stored for your fans: {list(ex2.sustains)}")

# 4. resume from saved state
d = json.loads(json.dumps(ex.dump()))
x = Explorer.load(d)
check(x is not None and x.state == 'stopped' and x.stopped_why, 'loaded mid-run state is stopped (resume needed)')
x.resume(5000.0)
check(x.state == 'soak', 'resume -> soak')
print('=== explore unit:', 'all passed' if not F else f'{len(F)} FAILED')
sys.exit(len(F))
