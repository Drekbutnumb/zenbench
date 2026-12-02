import os, sys, json, time, subprocess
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
                                  env=dict(os.environ, ZENBENCH_ROOT=R, ZENBENCH_TEST_LOCK='/tmp/claude-0/zlock-ex'))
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
