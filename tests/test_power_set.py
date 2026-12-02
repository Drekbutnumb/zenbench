"""power_set fuzz (>= 5000 requests), custom marker, tamper, battery bounds, TCC set/restore/locked, charge 60, presets.
Needs tests/sim.py running on $ZENBENCH_ROOT."""
import os, sys, json, time, math, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import os, sys, json, time, fcntl, subprocess

R = os.environ['ZENBENCH_ROOT']
HELPER = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'zenbench-helper')
PW = R + '/sys/class/hwmon/hwmon5/pwm1_enable'
EC = R + '/sim/ecram_37'
LOCK = '/tmp/claude-0/zlock-v2'
FAILS = []


def check(c, what):
    print(('PASS ' if c else 'FAIL ') + what, flush=True)
    if not c:
        FAILS.append(what)


pw = lambda: open(PW).read().strip()
ec = lambda: int(open(EC).read().strip(), 16)


class H:
    def __init__(self, **env):
        self.p = subprocess.Popen([HELPER], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                  env=dict(os.environ, ZENBENCH_ROOT=R, ZENBENCH_TEST_LOCK=LOCK, **env))
        self.ready = json.loads(self.p.stdout.readline())
        self.n = 0

    def req(self, cmd, **a):
        self.n += 1
        self.p.stdin.write(json.dumps(dict(a, id=self.n, cmd=cmd)) + '\n')
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())

    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(5)
        except Exception:
            self.p.kill()


Z = [R + '/sys/class/powercap/intel-rapl-mmio:0/', R + '/sys/class/powercap/intel-rapl:0/']
TCC = R + '/sys/bus/pci/devices/0000:00:04.0/tcc_offset_degree_celsius'
MARK = R + '/run/zenbench/override'
def zones():
    return [tuple(int(open(z + f).read()) for f in ('constraint_0_power_limit_uw', 'constraint_1_power_limit_uw',
                                                     'constraint_0_time_window_us')) for z in Z]
def ac(v):
    open(R + '/sim/ac', 'w').write(str(v))
    open(R + '/sys/class/power_supply/AC0/online', 'w').write(str(v))
    time.sleep(1.2)
TAUS = (1, 2, 4, 8, 16, 28, 56, 112, 224, 448)
ac(1)
h = H()
r = h.req('info')
check(r['power_bounds']['pl1_max'] == 95.0 and r['taus'] == list(TAUS) and r['tcc_available'], 'info: bounds, taus, tcc available')
h.req('power_profile', name='script')
time.sleep(0.25)
# --- fuzz
rnd = random.Random(7)
vals = [True, False, None, 'x', '75', [75], {'a': 1}, float('nan'), float('inf'), -float('inf'), -5, 0, 4.5, 5, 5.25,
        5.5, 45, 75, 75.5, 90, 95, 95.5, 100, 115, 115.5, 200, 1e9]
taus = [True, 448.0, '448', None, 0, 3, 28, 56, 448, 449, -1, 1, 2, 4, 8, 16, 112, 224]
bad_survived = 0
accepted = 0
for i in range(5000):
    req = {}
    for k, pool in (('pl1', vals), ('pl2', vals), ('tau', taus)):
        if rnd.random() > 0.03:
            req[k] = rnd.choice(pool)
    before = zones()
    if i % 50 == 0:
        time.sleep(0.21)
    resp = h.req('power_set', **req)
    after = zones()
    p1, p2, t = req.get('pl1'), req.get('pl2'), req.get('tau')
    ok_vals = (not isinstance(p1, bool) and isinstance(p1, (int, float)) and math.isfinite(p1) and
               not isinstance(p2, bool) and isinstance(p2, (int, float)) and math.isfinite(p2) and
               type(t) is int and t in TAUS and p1 * 2 == int(p1 * 2) and p2 * 2 == int(p2 * 2) and
               5 <= p1 <= 95 and p1 <= p2 <= 115)
    if after != before:
        exact = all(a == (int(p1 * 1e6), int(p2 * 1e6), t * 1000000) for a in after) if ok_vals else False
        if not exact:
            bad_survived += 1
    if resp.get('ok'):
        accepted += 1
        if not ok_vals:
            bad_survived += 1
    if resp.get('error') == 'busy':
        continue
check(bad_survived == 0, f'5000 fuzzed requests: zones always unchanged or exactly the valid request ({accepted} accepted, {bad_survived} bad)')
check(h.p.poll() is None, 'helper still alive after fuzz')
time.sleep(0.25)
r1 = h.req('power_set', pl1=80, pl2=100, tau=56)
r2 = h.req('power_set', pl1=81, pl2=100, tau=56)
check(r1['ok'] and r2['error'] == 'busy', f'rate limit: second request within 200 ms -> busy ({r2.get("error")})')
m = json.load(open(MARK))
check(m['name'] == 'custom' and m['pl1'] == 80 and m['ac'] is True, f'custom marker {m}')
st = r1['power']['override']
check(st['label'] == '100 / 80 τ56' and all(st['match'].values()), f"power_state label {st['label']}")
# tampered marker ignored
json.dump({'name': 'custom', 'pl1': 300, 'pl2': 400, 'tau': 448}, open(MARK, 'w'))
check(h.req('ping') and h.req('read_sample', level='min')['data']['power']['override'] is None, 'tampered custom marker ignored')
# battery bounds
time.sleep(0.25)
ac(0)
r = h.req('power_set', pl1=26, pl2=35, tau=28)
check(not r['ok'] and 'charger is offline' in r['error'], 'battery: 26 / 35 refused')
time.sleep(0.25)
r = h.req('power_set', pl1=25, pl2=35, tau=28)
check(r['ok'] and json.load(open(MARK))['ac'] is False, f'battery: 25 / 35 accepted, marker ac=false ({r.get("error")})')
ac(1)
h.req('power_profile', name='script')
# presets
time.sleep(0.25)
for name, (p1, p2, t) in (('90_45', (45, 90, 448)), ('35_35', (35, 35, 448)), ('90_75_t28', (75, 90, 28))):
    r = h.req('power_profile', name=name)
    check(r['ok'] and zones()[0] == (p1 * 1000000, p2 * 1000000, t * 1000000) == zones()[1], f'preset {name} in both zones')
check(not h.req('power_profile', name='99_99')['ok'], 'unknown preset rejected')
ac(0)
check(not h.req('power_profile', name='90_75')['ok'], 'preset refused off AC')
ac(1)
# charge 60
B = R + '/sys/class/power_supply/BAT0/charge_control_end_threshold'
check(h.req('charge_limit', value=60)['ok'] and open(B).read().strip() == '60', 'charge 60 accepted')
check(not h.req('charge_limit', value=70)['ok'], 'charge 70 rejected')
h.req('charge_limit', value=100)
# TCC
open(TCC, 'w').write('2')
for bad in (True, 2.0, '3', -1, 16, 63, None):
    r = h.req('tcc_set', offset=bad)
    check(not r['ok'] and open(TCC).read().strip() == '2', f'tcc_set {bad!r} refused')
r = h.req('tcc_set', offset=8)
check(r['ok'] and r['offset'] == 8 and r['prev'] == 2, f'tcc_set 8 (prev 2): {r.get("error")}')
r = h.req('tcc_set', offset=10)
check(r['ok'] and r['prev'] == 2, 'prev captured once')
check(r['power']['tcc']['override']['offset'] == 10 and r['power']['tcc']['override']['match'], 'power_state.tcc')
r = h.req('tcc_restore')
check(r['ok'] and open(TCC).read().strip() == '2' and not os.path.exists(R + '/run/zenbench/tcc'), 'tcc_restore -> 2, marker gone')
h.req('tcc_set', offset=12)
open(R + '/sys/bus/pci/devices/0000:00:04.0/tcc_offset_degree_celsius', 'w').write('5')   # someone else changed it
h.req('power_profile', name='script')
check(open(TCC).read().strip() == '2', 'script run restores prev and clears the marker')
open(R + '/sim/tcc_locked', 'w').write('1')
r = h.req('tcc_set', offset=6)
check(not r['ok'] and 'locked' in r['error'], 'locked file reported')
os.unlink(R + '/sim/tcc_locked')
src = open(os.path.join(os.path.dirname(__file__), '..', 'zenbench-helper')).read()
check("0x1A2" in src and 'wrmsr' not in src.lower() and "os.O_WRONLY" not in src.split('def msr_read')[1].split('def ')[0],
      'MSR access stays read-only')
# EPP
EP = lambda: {open(R + f'/sys/devices/system/cpu/cpufreq/policy{c}/energy_performance_preference').read().strip() for c in range(20)}
for c in range(20):
    open(R + f'/sys/devices/system/cpu/cpufreq/policy{c}/energy_performance_preference', 'w').write('balance_performance')
    open(R + f'/sys/devices/system/cpu/cpufreq/policy{c}/scaling_governor', 'w').write('powersave')
for bad in ('turbo', 1, None, 'performance; rm', ['power']):
    check(not h.req('epp_set', name=bad)['ok'] and EP() == {'balance_performance'}, f'epp_set {bad!r} refused')
r = h.req('epp_set', name='performance')
check(r['ok'] and EP() == {'performance'} and r['prev'] == 'balance_performance', 'epp_set performance on every policy, prev kept')
r = h.req('epp_set', name='power')
check(r['ok'] and r['prev'] == 'balance_performance', 'prev captured once')
r = h.req('epp_restore')
check(r['ok'] and EP() == {'balance_performance'}, 'epp_restore')
h.req('epp_set', name='power')
h.req('power_profile', name='script')
check(EP() == {'balance_performance'}, 'script run restores EPP')
open(R + '/sys/devices/system/cpu/cpufreq/policy0/scaling_governor', 'w').write('performance')
r = h.req('epp_set', name='power')
check(not r['ok'] and 'governor is performance' in r['error'], 'refused under the performance governor')
open(R + '/sys/devices/system/cpu/cpufreq/policy0/scaling_governor', 'w').write('powersave')
h.close()
print('=== power_set:', 'all passed' if not FAILS else f'{len(FAILS)} FAILED')
sys.exit(len(FAILS))
