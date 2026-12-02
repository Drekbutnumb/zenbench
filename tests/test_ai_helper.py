"""AI in the helper: manual loads nothing; AI recommends changes nothing; brain_set fuzz; AI auto with the plant:
switch -> owned controls refused -> SIGKILL hand-back -> unplug hand-back.  Needs tests/sim.py on $ZENBENCH_ROOT.
Real-time test (~8 min)."""
import os, sys, json, time, random, signal, copy, subprocess
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
R = os.environ['ZENBENCH_ROOT']
HELPER = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'zenbench-helper')
F = []
def check(c, m):
    print(time.strftime('[%H:%M:%S] ') + ('PASS ' if c else 'FAIL ') + m, flush=True)
    c or F.append(m)
class H:
    def __init__(self):
        self.p = subprocess.Popen([HELPER], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                  env=dict(os.environ, ZENBENCH_ROOT=R, ZENBENCH_TEST_LOCK='/tmp/claude-0/zlock-ai'))
        self.ready = json.loads(self.p.stdout.readline()); self.n = 0
    def req(self, cmd, **a):
        self.n += 1
        self.p.stdin.write(json.dumps(dict(a, id=self.n, cmd=cmd)) + '\n'); self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())
    def close(self):
        try: self.p.stdin.close(); self.p.wait(5)
        except Exception: self.p.kill()
def sim(n, v): open(f'{R}/sim/{n}', 'w').write(str(v))
def zones():
    return tuple(int(open(f'{R}/sys/class/powercap/intel-rapl-mmio:0/{f}').read()) // 1000000
                 for f in ('constraint_0_power_limit_uw', 'constraint_1_power_limit_uw', 'constraint_0_time_window_us'))
pw = lambda: open(R + '/sys/class/hwmon/hwmon5/pwm1_enable').read().strip()
ec = lambda: open(R + '/sim/ecram_37').read().strip()
epp = lambda: open(R + '/sys/devices/system/cpu/cpufreq/policy0/energy_performance_preference').read().strip()
CFG = R + '/etc/zenbench/ai.json'
for f in (CFG, R + '/var/lib/zenbench/brain/state.json', R + '/run/zenbench/override'):
    try: os.unlink(f)
    except OSError: pass
sim('ac', 1); sim('plant', 0); sim('load', 0.3)
time.sleep(1.5)
h = H()
h.req('power_profile', name='script')
r = h.req('brain_get')
check(r['ok'] and r['ai'] is None and r['config']['mode'] == 'manual', 'manual: brain not loaded')
r = h.req('read_sample')
check('ai' not in r['data'], 'manual: no ai block in samples')
r = h.req('brain_set', mode='advise')
check(r['ok'] and json.load(open(CFG))['mode'] == 'advise', f'AI recommends on ({r.get("error")})')
before = (zones(), pw(), ec(), epp())
for i in range(60):
    sim('load', [0.1, 0.9, 0.5, 0.97][i // 15])
    d = h.req('read_sample', level='min', ai='full')['data']
    time.sleep(1)
check((zones(), pw(), ec(), epp()) == before, 'AI recommends for 60 s: zones, fan 1, EC 0x37 and EPP untouched')
check(d['ai']['state'] == 'observing' and d['ai']['job'][0] in ('sustained_multi', 'light', 'bursty', 'sustained_few') and d['ai'].get('fc'),
      f"status carries job {d['ai']['job']} and a forecast")
# fuzz brain_set
rnd = random.Random(1)
vals = [None, True, 1, -1, 3.5, 'ai', 'advise', 'manual', 'evil', [], ['fans'], ['fans', 'epp'], ['root'], {}, {'max_pl1': 96},
        {'max_pl1': 90}, {'dwell_s': 100}, {'dwell_s': 900}, {'release_s': 0}, {'release_s': 5},
        {'sustained_multi': {'main': {'pl1': 70, 'pl2': 95, 'tau': 448}}}, {'bursty': {'main': {'pl1': 92, 'pl2': 100, 'tau': 28}}},
        {'evil': {}}, {'bursty': {'fan1': 'max'}}]
for i in range(3000):
    req = {k: rnd.choice(vals) for k in rnd.sample(['mode', 'owns', 'limits', 'auto', 'profiles'], rnd.randint(1, 3))}
    if req.get('mode') == 'ai' or req.get('mode') == 'manual':
        req['mode'] = 'advise'
    h.req('brain_set', **req)
cfg = json.load(open(CFG))
sys.path.insert(0, R)
check(h.p.poll() is None and cfg['mode'] == 'advise' and set(cfg['owns']) <= {'fans', 'epp'}
      and cfg['limits'].get('max_pl1', 95) <= 95, f'3000 fuzzed brain_set: helper alive, config always valid')
r = h.req('brain_set', profiles={'sustained_multi': {'validated': True, 'main': {'pl1': 70, 'pl2': 95, 'tau': 448}}})
check(not r['ok'] and 'below the script' in r['error'], f'profile below the script rejected ({r.get("error")})')
r = h.req('brain_set', profiles={'sustained_multi': {'validated': True, 'main': {'pl1': 80, 'pl2': 100, 'tau': 56}}})
check(not r['ok'], f'profile whose burst runs out early rejected ({r.get("error")})')
h.req('brain_set', mode='manual')
h.close()
# ---------------- AI auto with the plant, a pre-trained model
import zb_brain as B
from plant import Plant
plant = Plant(seed=3); br = B.Brain(floor=(75.0, 90.0, 448), trip=98.0)
rr = random.Random(5); steps = [rr.choice([10, 25, 40, 55, 70, 85]) for _ in range(40)]
for i in range(2400):
    s = plant.step(1, 75, 90, 448, steps[int(plant.t // 60) % 40], threads=20, fan1=int(plant.t // 300) % 3 == 1)
    br.step(s)
st = br.dump(); st['ledger'].update(sus=86.0, burst=100.0)
os.makedirs(R + '/var/lib/zenbench/brain', exist_ok=True)
json.dump(st, open(R + '/var/lib/zenbench/brain/state.json', 'w'))
sim('load', 0.05); sim('plant', 1)
time.sleep(20)
h = H()
h.req('power_profile', name='script')
prof = {'sustained_multi': {'id': 'pm', 'validated': True, 'main': {'pl1': 85, 'pl2': 100, 'tau': 448}, 'fan1': 'full', 'fan2': 'auto'}}
r = h.req('brain_set', mode='ai', owns=['fans'], profiles=prof)
check(r['ok'], f'AI auto on with a validated profile ({r.get("error")})')
def wait_apply(h, tmax):
    t0 = time.time()
    while time.time() - t0 < tmax:
        d = h.req('read_sample', level='min', ai='full')['data']
        if zones() == (85, 100, 448):
            return d, time.time() - t0
        time.sleep(1)
    return d, None
sim('load', 0.9)
d, took = wait_apply(h, 330)
check(took is not None, f"steady all-core -> profile applied after {took and round(took)} s (job {d['ai']['job']}, why {d['ai']['why']})")
check(json.load(open(R + '/run/zenbench/override'))['name'] == 'ai' and pw() == '0', 'marker ai, fan 1 forced full by the profile')
check(not h.req('power_set', pl1=80, pl2=90, tau=448)['ok'] and 'owned by AI' in h.req('power_profile', name='90_75')['error'],
      'presets / power_set refused while the AI owns the limits')
# SIGKILL: guardian hands back
os.kill(h.p.pid, signal.SIGKILL)
time.sleep(2.5)
check(pw() == '2' and not os.path.exists(R + '/run/zenbench/override') and zones()[:2] == (75, 90),
      f'helper SIGKILLed with a profile active: fans auto, script back ({zones()}, pwm1 {pw()})')
h = H()
d, took = wait_apply(h, 330)
check(took is not None, f'after restart AI auto re-applies ({took and round(took)} s)')
sim('ac', 0)
time.sleep(2.5)
h.req('read_sample', level='min', ai='min')
time.sleep(0.5)
check(zones()[:2] == (15, 25) and pw() == '2' and not os.path.exists(R + '/run/zenbench/override'),
      f'unplug: script (battery limits) + fans auto within one tick ({zones()})')
d = h.req('read_sample', level='min', ai='min')['data']
check(d['ai']['state'] == 'standby_battery', f"state standby_battery ({d['ai']['state']})")
sim('ac', 1)
r = h.req('power_profile', name='script')
h.req('brain_set', mode='manual')
h.close()
sim('plant', 0); sim('load', 'wave')
print('=== ai helper:', 'all passed' if not F else f'{len(F)} FAILED')
sys.exit(len(F))
