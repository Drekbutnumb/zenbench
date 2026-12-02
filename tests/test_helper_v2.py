"""Helper v2: version, ping, info, levels, I/O budget, slots, lock deadline, guardian heartbeat, idle wakeups.
Needs tests/sim.py running on $ZENBENCH_ROOT."""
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


import shutil
shutil.rmtree(f'{R}/var/lib/zenbench/brain', ignore_errors=True)    # AI left on by an earlier test would tick


def reset():
    open(EC, 'w').write('0x8b')
    open(PW, 'w').write('2')
    for f in ('hang', 'ec37_fail', 'ec37_unstable'):
        try:
            os.unlink(f'{R}/sim/{f}')
        except OSError:
            pass


reset()
h = H()
check(h.ready.get('version') == 2 and h.ready.get('ready'), f'ready line has version 2: {h.ready}')
check(h.req('ping') == {'ok': True, 'id': h.n}, 'ping answers')
i = h.req('info')
check(i['ok'] and i['version'] == 2 and i['base_mhz'] == 2300.0 and len(i['cpus']['p']) == 12 and len(i['cpus']['e']) == 8
      and '90_75' in i['profiles'] and i['charge_limits'] == [60, 80, 100], f"info: base {i['base_mhz']} profiles {list(i['profiles'])}")

# levels
f = h.req('read_sample', level='full')['data']
check(f['level'] == 'full' and f['clk'] and f['vcore'] and f['fan2_mode'] == 'auto', 'full level: clocks, VID, EC fan data')
m = h.req('read_sample', level='min')['data']
check(m['level'] == 'min' and m['clk'] is None and m['vcore'] is None and m['cpu_temp'] and m['energy_uj'] is not None
      and m['limits'] is not None and m['power']['zones'] and m['pwm1_enable'] == 2, 'min level: no clocks/VID; temp, energy, limits, power, fan 1 present')
check(m['fan2_mode'] == 'auto' and m['board_temp'], 'min level: slow EC values served from the 5 s cache')
io = []
for _ in range(4):
    a = h.req('read_sample', level='min')['data']['_io']
    b = h.req('read_sample', level='min')['data']['_io']
    io.append(b - a)
check(max(io) <= 16, f'min sample file operations per tick: {io} (budget 16)')
a = h.req('read_sample', level='full')['data']['_io']
b = h.req('read_sample', level='full')['data']['_io']
print(f'      (full sample file operations: {b - a})')
check(h.req('read_sample', level='weird')['data']['level'] == 'full', 'unknown level -> full (safe)')

# dmesg slots are independent
h.req('dmesg_mark', slot='bench')
open(R + '/sim/kmsg', 'a').write('3,%d,1,-;mce: [Hardware Error]: CPU 1: Machine Check\n' % (int(time.time()) + 10 ** 6))
h.req('dmesg_mark', slot='session')
cb, cs = h.req('dmesg_check', slot='bench'), h.req('dmesg_check', slot='session')
check(len(cb['errors']) == 1 and len(cs['errors']) == 0, f"slots independent: bench sees {len(cb['errors'])}, session sees {len(cs['errors'])}")
check(h.req('dmesg_check', slot='../etc')['ok'], 'unknown slot falls back to bench')
h.close()

# ping keeps a forced fan alive past the 10 s watchdog; silence does not
reset()
h = H()
h.req('fan2_full')
for _ in range(5):
    time.sleep(3)
    h.req('ping')
check(ec() == 0xCB, f'15 s with pings every 3 s: fan 2 still full (0x{ec():02x})')
time.sleep(11.5)
check(ec() == 0x8B, 'then 11 s of silence: watchdog set it back to auto')
h.close()

# lock deadline: another program holds the acpi_call lock
reset()
h = H()
lk = open(LOCK, 'w')
fcntl.flock(lk, fcntl.LOCK_EX)
t0 = time.time()
r = h.req('fan2_full')
dt = time.time() - t0
check(not r['ok'] and 'busy' in (r.get('error') or '') and dt < 1.0 and ec() == 0x8B,
      f'lock held elsewhere: fan2_full gives up after {dt:.2f} s with "{r.get("error")}"')
check(h.req('ping')['ok'], 'helper still responsive')
fcntl.flock(lk, fcntl.LOCK_UN)
r = h.req('fan2_full')
check(r['ok'] and ec() == 0xCB, 'lock released: works again')
fcntl.flock(lk, fcntl.LOCK_EX)
h.p.stdin.close()                                    # EOF while lock held for 1.5 s: safety path waits up to 3 s
time.sleep(1.5)
fcntl.flock(lk, fcntl.LOCK_UN)
time.sleep(1.0)
check(ec() == 0x8B, f'exit while lock held 1.5 s: safety path still released fan 2 (0x{ec():02x})')
lk.close()
h.p.wait(5)

# guardian heartbeat: helper hangs with fans full -> guardian sets auto and kills the helper
reset()
h = H(ZENBENCH_TEST_GUARDIAN_S='4')
h.req('fan_full')
open(R + '/sim/hang', 'w').write('1')
h.p.stdin.write(json.dumps({'id': 99, 'cmd': 'read_sample'}) + '\n')
h.p.stdin.flush()
time.sleep(1.0)
was = (pw(), ec())
os.unlink(R + '/sim/hang')                           # (the helper stays stuck until killed in real life)
open(R + '/sim/hang', 'w').write('1')
time.sleep(10)
dead = h.p.poll() is not None
check(was == ('0', 0xCB) and dead and pw() == '2' and ec() == 0x8B,
      f'hung helper with fans full: guardian released fans and killed helper (dead={dead}, pwm1 {pw()}, 0x37 0x{ec():02x})')
os.unlink(R + '/sim/hang')
try:
    h.p.kill()
except Exception:
    pass

# idle: no wakeups when no fan is forced
reset()
h = H()
h.req('read_sample')
st = lambda: sum(int(l.split()[1]) for l in open(f'/proc/{h.p.pid}/status') if 'ctxt_switches' in l)
c0 = st()
time.sleep(8)
c1 = st()
check(c1 - c0 <= 2, f'idle helper: {c1 - c0} context switches in 8 s (no polling)')
h.req('fan1_full')
c0 = st()
time.sleep(4)
c1 = st()
check(c1 - c0 >= 3, f'fan forced full: helper ticks once per second for the watchdog ({c1 - c0} switches in 4 s)')
h.req('fan1_auto')
h.close()
reset()
print(f'=== {len(FAILS)} failure(s)' + (': ' + '; '.join(FAILS) if FAILS else ''))
sys.exit(len(FAILS))
