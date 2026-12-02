"""validity deductions, labels, noise (no GTK)"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from zb.core.validity import validity, label, noise, limited_by
F = []
def check(c, m):
    print(('PASS ' if c else 'FAIL ') + m, flush=True)
    c or F.append(m)
base = {'start_tc': 45, 'ac': True, 'ppd_profile': 'performance', 'zones': {'mmio': {'pl1': 75, 'pl2': 90}, 'msr': {'pl1': 75, 'pl2': 90}}}
sm = {'n': 600, 'assist_s': 0, 'pl_changed': False, 'mem': {'limited': False}}
check(validity(base, sm) == (100, []), 'clean run = 100')
check(validity(dict(base, start_tc=63), sm)[0] == 92, 'hot start: 1 per °C')
check(validity(dict(base, start_tc=90), sm)[0] == 80, 'hot start capped at 20')
check(validity(dict(base, ac=False), sm)[0] == 70, 'charger off -30')
check(validity(base, dict(sm, assist_s=10))[0] == 90, 'assist -10')
check(validity(base, dict(sm, assist_s=100))[0] == 80, 'assist > 10 % -20')
check(validity(base, dict(sm, pl_changed=True))[0] == 75, 'limits changed -25')
check(validity(base, dict(sm, mem={'limited': True}))[0] == 80, 'memory-limited -20')
check(validity(dict(base, pre_load_pct=30), sm)[0] == 85, 'background load -15')
check(validity(dict(base, zones={'mmio': {'pl1': 75, 'pl2': 90}, 'msr': {'pl1': 60, 'pl2': 90}}), sm)[0] == 90, 'zones disagree -10')
check(validity(dict(base, ppd_profile='balanced'), sm)[0] == 90, 'profile not performance -10')
check(validity(base, sm, events=[{'kind': 'fan_mode_changed'}, {'kind': 'zc_lost'}])[0] == 85, 'fan change -10, ZenCool lost -5')
check(validity(base, sm, missing_pct=8)[0] == 90, 'missing samples -10')
check(label(90) == 'clean' and label(70) == 'usable' and label(40) == 'doubtful', 'labels')
n, how = noise([{'score': 14000}, {'score': 14100}, {'score': 14050}], 'cinebench')
check(how == 'measured' and abs(n - 100) < 1, f'noise from 3 runs = 2 sd ({n:.1f})')
check(noise([{'score': 14000}], 'cinebench') == (100.0, 'default'), 'fewer runs -> Cinebench default')
check(abs(noise([{'score': 5000}], '7zip', baseline=5000)[0] - 50) < 1e-9, 'fewer runs -> 1 % of baseline')
check(limited_by({'limits_s': {'PL1': 300, 'THERMAL': 20, 'MAX-TURBO': 500}}) == 'PL1 300 s, THERMAL 20 s', 'limited by')
print('=== validity:', 'all passed' if not F else f'{len(F)} FAILED')
sys.exit(len(F))
