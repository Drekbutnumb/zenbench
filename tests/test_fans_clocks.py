"""Helper-level tests (no GUI): fan 2 via EC 0x37, every fan safety path, effective-clock math.
Needs tests/sim.py running on $ZENBENCH_ROOT."""
import os, sys, json, time, signal, subprocess, importlib.machinery, importlib.util

R = os.environ['ZENBENCH_ROOT']
HERE = os.path.dirname(os.path.abspath(__file__))
HELPER = os.path.join(HERE, '..', 'zenbench-helper')
PW = R + '/sys/class/hwmon/hwmon5/pwm1_enable'
EC = R + '/sim/ecram_37'
WLOG = R + '/sim/ec_writes.log'
FAILS = []


def check(cond, what):
    print(('PASS ' if cond else 'FAIL ') + what, flush=True)
    if not cond:
        FAILS.append(what)


def ec():
    return int(open(EC).read().strip(), 16)


def set_ec(v):
    open(EC, 'w').write(hex(v))


def pw():
    return open(PW).read().strip()


def writes():
    return open(WLOG).read().splitlines() if os.path.exists(WLOG) else []


class H:
    """helper process with a live stdin pipe"""
    def __init__(self):
        self.p = subprocess.Popen([HELPER], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                  env=dict(os.environ, ZENBENCH_ROOT=R))
        self.n = 0
        json.loads(self.p.stdout.readline())        # ready line

    def req(self, cmd, **a):
        self.n += 1
        self.p.stdin.write(json.dumps(dict(a, id=self.n, cmd=cmd)) + '\n')
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())


def reset():
    set_ec(0x8B)
    open(PW, 'w').write('2')
    if os.path.exists(R + '/sim/ec37_fail'):
        os.unlink(R + '/sim/ec37_fail')


# ---- fan_full / fan_auto drive both fans
reset()
h = H()
r = h.req('fan_full')
check(r['ok'] and pw() == '0' and ec() == 0xCB, f'fan_full: pwm1_enable=0 and 0x37 0x8b->0x{ec():02x} ({r})')
time.sleep(0.6)
d = h.req('read_sample')['data']
check(d['fan2_mode'] == 'full' and d['fan2_rpm'] == 7400 and d['fan1_rpm_ec'] == 7600,
      f"read_sample: fan2_mode={d['fan2_mode']} fan1_rpm_ec={d['fan1_rpm_ec']} fan2_rpm={d['fan2_rpm']}")
# bit lost (suspend/resume) -> re-asserted on next read_sample
set_ec(0x8B)
d = h.req('read_sample')['data']
check(ec() == 0xCB and d.get('fan2_reasserted') is True and d['fan2_mode'] == 'full', 'bit 0x40 lost -> set again on read_sample')
r = h.req('fan_auto')
check(r['ok'] and pw() == '2' and ec() == 0x8B, f'fan_auto: pwm1_enable=2 and 0x37 back to 0x{ec():02x}')
d = h.req('read_sample')['data']
check(d['fan2_mode'] == 'auto' and 'fan2_reasserted' not in d, 'auto: no re-assert')

# ---- each fan on its own
r = h.req('fan2_full')
check(r['ok'] and ec() == 0xCB and pw() == '2', f'fan2_full only: 0x37 0x{ec():02x}, pwm1 {pw()} (fan 1 untouched)')
d = h.req('read_sample')['data']
check(d['fan2_mode'] == 'full' and d['pwm1_enable'] == 2, 'read_sample: fan 2 full, fan 1 auto')
set_ec(0x8B)                                         # resume drops fan 2's bit
h.req('read_sample')
check(ec() == 0xCB, 'fan 2 alone: lost bit re-asserted')
r = h.req('fan1_full')
check(r['ok'] and pw() == '0' and ec() == 0xCB, 'fan1_full: both full now')
r = h.req('fan2_auto')
check(r['ok'] and ec() == 0x8B and pw() == '0', f'fan2_auto only: 0x37 0x{ec():02x}, fan 1 still full ({pw()})')
set_ec(0x8B)
h.req('read_sample')
check(ec() == 0x8B, 'fan 2 auto -> no re-assert while only fan 1 is full')
r = h.req('fan1_auto')
check(r['ok'] and pw() == '2' and ec() == 0x8B, 'fan1_auto: both auto')

# ---- only bit 0x40 changes (other bits preserved)
set_ec(0x9B)
n0 = len(writes())
r = h.req('fan_full')
check(ec() == 0x9B and len(writes()) == n0 and 'expected 0x8b' in (r.get('error') or ''),
      f'0x9b (unexpected byte) -> full refused, nothing written: {r.get("error")}')
set_ec(0xDB | 0x01)                                  # stuck full with another bit set: must still be releasable
h.req('fan_auto')
check(ec() == 0x9B | 0x01, f'0xdc -> auto = 0x{ec():02x} (only 0x40 cleared, other bits kept)')
set_ec(0x8B)
open(R + '/sim/ec37_unstable', 'w').write('1')
n0 = len(writes())
r = h.req('fan_full')
os.unlink(R + '/sim/ec37_unstable')
check(not r['ok'] and len(writes()) == n0 and 'disagree' in (r.get('error') or ''), f'two reads disagree -> no write: {r.get("error")}')
set_ec(0xCB)
n0 = len(writes())
r = h.req('fan_full')
check(r['ok'] and len(writes()) == n0, 'already 0xcb -> full is a no-op (no write)')
h.req('fan_auto')

# ---- failed / insane read => no write at all
for bad, why in ((None, 'read error'), (0x00, '0x00'), (0xFF, '0xff')):
    reset()
    if bad is None:
        open(R + '/sim/ec37_fail', 'w').write('1')
    else:
        set_ec(bad)
    n0 = len(writes())
    r = h.req('fan_full')
    check(len(writes()) == n0 and not r['ok'] and 'not written' in (r['error'] or ''),
          f'0x37 {why} -> no EC write, error reported: {r["error"]}')
    if bad is None:
        os.unlink(R + '/sim/ec37_fail')
reset()
h.req('fan_auto')
h.p.stdin.close()
h.p.wait(5)

# ---- whitelist: the GUI cannot send EC values / registers
h = H()
for bad in ({'cmd': 'fan_full', 'value': 0xFF}, {'cmd': 'fan2_set', 'value': 1}, {'cmd': 'ec_write', 'reg': 0x37}):
    n0 = len(writes())
    h.n += 1
    h.p.stdin.write(json.dumps(dict(bad, id=h.n)) + '\n'); h.p.stdin.flush()
    r = json.loads(h.p.stdout.readline())
    extra_ok = bad['cmd'] == 'fan_full'             # 'value' is simply ignored for fan_full
    check((extra_ok and ec() == 0xCB) or (not r['ok'] and len(writes()) == n0), f'whitelist: {bad} -> {r.get("error") or "ok, extra field ignored"}')
h.req('fan_auto')
h.p.stdin.close()
h.p.wait(5)


# ---- every safety path clears BOTH fans
def safety(name, how, wait):
    reset()
    h = H()
    h.req('fan_full')
    full = pw() == '0' and ec() == 0xCB
    how(h)
    time.sleep(wait)
    check(full and pw() == '2' and ec() == 0x8B, f'{name}: was full={full} -> pwm1_enable={pw()} 0x37=0x{ec():02x}')
    try:
        h.p.kill()
    except OSError:
        pass


safety('EOF (GUI closed/crashed)', lambda h: h.p.stdin.close(), 1.0)
safety('SIGTERM', lambda h: h.p.send_signal(signal.SIGTERM), 1.0)
safety('SIGINT', lambda h: h.p.send_signal(signal.SIGINT), 1.0)
safety('SIGKILL -> guardian', lambda h: h.p.kill(), 1.0)
safety('watchdog (GUI frozen, 11 s silence)', lambda h: None, 11.5)


def safety_one(name, cmd, how, wait):
    reset()
    h = H()
    h.req(cmd)
    was = (pw(), hex(ec()))
    how(h)
    time.sleep(wait)
    check(pw() == '2' and ec() == 0x8B, f'{name}: was pwm1 {was[0]} 0x37 {was[1]} -> pwm1 {pw()} 0x37 0x{ec():02x}')
    try:
        h.p.kill()
    except OSError:
        pass


safety_one('only fan 2 full + EOF', 'fan2_full', lambda h: h.p.stdin.close(), 1.0)
safety_one('only fan 2 full + SIGKILL -> guardian', 'fan2_full', lambda h: h.p.kill(), 1.0)
safety_one('only fan 2 full + watchdog', 'fan2_full', lambda h: None, 11.5)
safety_one('only fan 1 full + watchdog', 'fan1_full', lambda h: None, 11.5)

# ---- boot script clears fan 2 too
reset()
set_ec(0xCB)
open(PW, 'w').write('0')
fake_acpi = os.path.join(HERE, 'fake_acpi_call.py')
env = dict(os.environ, ZENBENCH_TEST_HWMON=R + '/sys/class/hwmon', ZENBENCH_TEST_ACPI=f'python3 {fake_acpi}')
subprocess.run(['sh', os.path.join(HERE, '..', 'zenbench-fan-auto.sh')], env=env, timeout=40)
check(pw() == '2' and ec() == 0x8B, f'boot script: pwm1_enable={pw()} 0x37=0x{ec():02x}')
set_ec(0x9B)
n0 = len(writes())
subprocess.run(['sh', os.path.join(HERE, '..', 'zenbench-fan-auto.sh')], env=env, timeout=40)
check(ec() == 0x9B and len(writes()) == n0, 'boot script: bit already clear -> no write')
open(R + '/sim/ec37_fail', 'w').write('1')
set_ec(0xCB)
n0 = len(writes())
rc = subprocess.run(['sh', os.path.join(HERE, '..', 'zenbench-fan-auto.sh')], env=env, timeout=40).returncode
check(rc == 0 and len(writes()) == n0, 'boot script: read fails -> no write, exits 0')
os.unlink(R + '/sim/ec37_fail')
rc = subprocess.run(['sh', os.path.join(HERE, '..', 'zenbench-fan-auto.sh')],
                    env=dict(env, ZENBENCH_TEST_ACPI='', ZENBENCH_TEST_ACPI_FILE='/nonexistent/call'), timeout=40).returncode
check(rc == 0, 'boot script: /proc/acpi/call missing -> skipped silently')
reset()

# ---- effective / active clock math on known deltas
spec = importlib.util.spec_from_loader('zbhelper', importlib.machinery.SourceFileLoader('zbhelper', HELPER))
zh = importlib.util.module_from_spec(spec)
os.environ['ZENBENCH_ROOT'] = R
spec.loader.exec_module(zh)
calc = zh.clock_calc
eff, act = calc((10.0, 1_000_000_000, 500_000_000), (11.0, 3_000_000_000, 1_650_000_000), 2300.0)
check(abs(eff - 2000.0) < 1e-6 and abs(act - 2300.0 * 2e9 / 1.15e9) < 1e-6, f'1 s, dA 2e9, dM 1.15e9: eff {eff:.1f} MHz, active {act:.1f} MHz')
eff, act = calc((0.0, 0, 0), (0.5, 400_000_000, 200_000_000), 2300.0)
check(abs(eff - 800.0) < 1e-6 and abs(act - 4600.0) < 1e-6, f'0.5 s, 40% busy at 2x base: eff {eff:.0f}, active {act:.0f}')
check(calc(None, (1.0, 5, 5), 2300.0) == (None, None), 'first sample -> n/a')
eff, act = calc((0.0, 100, 100), (1.0, 100, 100), 2300.0)
check(eff == 0.0 and act is None, 'dMPERF = 0 (fully idle) -> eff 0, active n/a')
U = (1 << 64) - 1
eff, act = calc((0.0, U - 999_999, U - 499_999), (1.0, 1_000_000_000 - 1_000_000, 500_000_000 - 500_000), 2300.0)
check(abs(eff - 1000.0) < 1e-6 and abs(act - 4600.0) < 1e-6, f'64-bit wrap handled: eff {eff:.0f}, active {act:.0f}')
check(zh._stats([None, 1000.0, 3000.0, 2000.0]) == (2000.0, 3000.0), 'median/max skip n/a')
# live helper: base clock read from MSR 0xCE (not hardcoded) + P/E groups
h = H()
h.req('read_sample')
time.sleep(1.0)
c = h.req('read_sample')['data']['clk']
check(c['base_mhz'] == 2300.0, f"base clock from MSR 0xCE: {c['base_mhz']}")
check(all(c[k] for k in ('p_eff_med', 'p_act_med', 'e_eff_med', 'e_act_med')) and c['p_act_max'] > c['e_act_max'] and c['p_act_med'] >= c['p_eff_med'],
      f"P eff {c['p_eff_med']:.0f}/{c['p_eff_max']:.0f}  P act {c['p_act_med']:.0f}/{c['p_act_max']:.0f}  "
      f"E eff {c['e_eff_med']:.0f}  E act {c['e_act_med']:.0f}")
h.p.stdin.close()
h.p.wait(5)

print(f'=== {len(FAILS)} failure(s)' + (': ' + '; '.join(FAILS) if FAILS else ''))
sys.exit(len(FAILS))
