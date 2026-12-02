"""before/after report: compare() direction and a one-page PDF"""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from zb.core import report
F = []
def check(c, m):
    print(('PASS ' if c else 'FAIL ') + m, flush=True)
    c or F.append(m)
a = {'name': 'Lab stock', 'kind': 'lab', 't_start': 1e9, 'conditions': {'ambient': 25.0, 'zones': {'mmio': {'pl1': 75, 'pl2': 90}}},
     'summary': {'sustained_w': 60.0, 'steady_tc': 93.0, 'max_tc': 98, 'limits_s': {'THERMAL': 120}}}
b = {'name': 'Lab pad v2', 'kind': 'lab', 't_start': 1e9 + 3600, 'conditions': {'ambient': 25.0},
     'summary': {'sustained_w': 66.0, 'steady_tc': 84.0, 'max_tc': 90, 'limits_s': {'THERMAL': 0}}}
rows = {r[0]: r for r in report.compare(a, b)}
check(rows['Steady CPU temperature'][4] is True and rows['Sustained power'][4] is True, 'cooler + more watts = better')
check(rows['Thermal resistance'][1] == '1.13 °C/W' and rows['Thermal resistance'][2] == '0.89 °C/W', f"°C/W from ambient {rows['Thermal resistance'][1:3]}")
sa = [{'t': i, 'tc': 50 + min(i, 40), 'w': 70} for i in range(0, 600, 2)]
sb = [{'t': i, 'tc': 48 + min(i, 34), 'w': 72} for i in range(0, 600, 2)]
p = os.path.join(tempfile.mkdtemp(), 'r.pdf')
report.write_pdf(p, a, b, sa, sb, ('stock', 'pad v2'), 'UX5401ZA')
check(os.path.getsize(p) > 2000 and open(p, 'rb').read(5) == b'%PDF-', 'PDF written')
print('=== report unit:', 'all passed' if not F else f'{len(F)} FAILED')
sys.exit(len(F))
