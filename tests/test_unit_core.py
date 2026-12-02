"""pure-python checks of zb.core / zb.perf (no GUI)"""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from zb.perf import FastFile, self_usage, PERF
from zb.core import config
F = []
def check(c, m):
    print(('PASS ' if c else 'FAIL ') + m)
    c or F.append(m)
check(config.DEFAULT_CFG['interval'] == 'auto', 'default sample rate is Auto')
f = FastFile('/proc/meminfo')
a, b = f.read(), f.read()
check(a.startswith('MemTotal') and b.startswith('MemTotal') and f.fd is not None, 'FastFile keeps /proc open and re-reads')
t = tempfile.NamedTemporaryFile('w', delete=False); t.write('1'); t.close()
g = FastFile(t.name); g.read(); open(t.name + '.n', 'w').write('2'); os.replace(t.name + '.n', t.name)
check(g.read() == '2', 'FastFile sees replaced ordinary file')
check(FastFile('/nope/x').read() is None, 'missing file -> None')
c, r = self_usage()
check(c is not None and c >= 0 and r > 5, f'self_usage {c:.2f} s {r:.0f} MB')
check(self_usage(999999999) == (None, None), 'dead pid -> (None, None)')
print('=== unit core:', 'all passed' if not F else f'{len(F)} FAILED')
sys.exit(len(F))
