"""ZenCool pure logic: curve validation, alarm bits, heavy rule timing, discovery whitelist (no GTK loop)"""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from zb.core.zencool import valid_curve, alarm_bits, discover
from zb.core.zencool_rule import HeavyRule
F = []
def check(c, m):
    print(('PASS ' if c else 'FAIL ') + m, flush=True)
    c or F.append(m)
check(valid_curve(45, 60) and valid_curve(21, 25) and valid_curve(61, 65), 'valid curves accepted')
check(not any(valid_curve(a, b) for a, b in ((20, 40), (45, 48), (45, 66), (62, 66), ('45', 60), (None, 60))), 'invalid curves rejected')
check(alarm_bits({'t': [34.0], 'alarm': 'none'}) == 0, 'no alarm')
check(alarm_bits({'t': [80.0], 'alarm': 'NO_RPM_SIGNAL'}) == (1 << 1) | (1 << 3), 'HOT derived even while firmware reports NO_RPM_SIGNAL')
check(alarm_bits({'t': [None, None], 'alarm': 'STALL'}) == 1 | (1 << 2), 'NO_PROBE derived, STALL kept')
check(alarm_bits({}, connected=False) == 1 << 4, 'disconnected bit')
# heavy rule with a virtual clock
T = [0.0]
r = HeavyRule(40, clock=lambda: T[0])
def run(w, secs, probe=30.0, limits=None):
    st = None
    for _ in range(int(secs)):
        T[0] += 1
        st = r.feed(w, limits or {}, probe)
    return st
run(8, 60)
spikes = [run(90, 5) or run(8, 40) for _ in range(20)]
check(not any(spikes) and not r.heavy, 'idle with 5 s spikes to 90 W never goes heavy')
t0 = T[0]
on = None
for i in range(40):
    T[0] += 1
    if r.feed(70, {}, 30.0):
        on = T[0] - t0
        break
check(on is not None and on <= 20, f'steady 70 W -> heavy within 20 s ({on} s)')
run(70, 60)
check(run(8, 100) is True, 'still heavy 100 s after the load ends')
check(run(8, 70) is False, 'released once quiet for 120 s (filter decay + hold, < 170 s)')
check(run(8, 5, probe=46.0) is True, 'probe >= 45 °C -> heavy')
run(8, 130, probe=30.0)
check(run(8, 2, limits={'VR-TDC': True}) is True, 'VR-TDC -> heavy')
run(8, 140)
check(run(None, 11) is True, 'load unknown 10 s -> heavy (fail safe)')
# discovery whitelist against a fake sysfs tree
d = tempfile.mkdtemp()
for name, vid, pid in (('ttyUSB0', '1a86', '7523'), ('ttyUSB1', '0bda', '1234'), ('ttyACM0', '2341', '0043')):
    dev = f'{d}/sys/devices/usb1/1-1/{name}x/1-1:1.0'
    os.makedirs(dev + f'/{name}')
    for f, v in (('idVendor', vid), ('idProduct', pid)):
        open(f'{d}/sys/devices/usb1/1-1/{name}x/{f}', 'w').write(v + '\n')
    os.makedirs(f'{d}/sys/class/tty/{name}')
    os.symlink(dev, f'{d}/sys/class/tty/{name}/device')
got = discover(d)
check(got == ['/dev/ttyACM0', '/dev/ttyUSB0'], f'discovery picks only whitelisted IDs: {got}')
print('=== zencool unit:', 'all passed' if not F else f'{len(F)} FAILED')
sys.exit(len(F))
