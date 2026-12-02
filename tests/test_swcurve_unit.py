"""software curve: interpolation, ends, hysteresis, smoothing, rounding, min_run, boosts, decrease spacing,
input lost, validation; guardian writes AUTO on EOF and nothing when disarmed (no GTK)"""
import os, sys, pty, time, select, subprocess
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from zb.core.swcurve import SwCurve, VRM_DEFAULT, validate_curve, interp
F = []
def check(c, m):
    print(('PASS ' if c else 'FAIL ') + m, flush=True)
    c or F.append(m)
P = VRM_DEFAULT['points']
check(interp(P, 20) == 0 and interp(P, 70) == 100 and interp(P, 45) == 45, 'interpolation + clamped ends')
T = [0.0]
sent = []
M = {}
c = dict(VRM_DEFAULT, smooth_s=0)
S = SwCurve(c, sent.append, clock=lambda: T[0], metric=lambda n: M.get(n))
def f(x, dt=1.0):
    T[0] += dt
    return S.feed(x)
f(30)
check(sent == [0], f'cold -> 0 % ({sent})')
f(40)
check(sent[-1] == 30, f'40 °C -> 30 % ({sent[-1]})')
f(50)
check(sent[-1] == 60, '50 °C -> 60 %')
f(49)
check(sent[-1] == 60, 'hysteresis: 49 °C keeps 60 %')
f(45)
check(sent[-1] == 50, f'falls by the curve at x + hyst ({sent[-1]})')
n = len(sent)
for _ in range(60):
    f(45)
check(len(sent) == n, 'constant input for 60 s -> zero lines')
f(58, dt=0.5)
f(50, dt=0.5); up = sent[-1]
f(42, dt=0.5)
check(sent[-1] == up, 'a second decrease within 2 s is held back')
f(42, dt=2.1)
check(sent[-1] < up, 'then the decrease goes out')
M['pkg_w'] = 80
f(42)
check(sent[-1] == 100, 'boost pkg_w >= 75 -> 100 %')
M['pkg_w'] = 10
check(f(None) is None and f(None) is None and f(None) == 'lost', 'input lost after 3 evaluations')
check(f(42) == 'back', 'input back resumes')
c2 = dict(VRM_DEFAULT, points=[[30, 0], [40, 10], [60, 100]], min_run=30, smooth_s=0, boosts=[])
S2 = SwCurve(c2, sent.append, clock=lambda: T[0])
check(S2.duty_for(40) == 0, 'computed 10 % (< min_run/2) -> 0')
S2.x_eff = None
check(S2.duty_for(43) == 30, 'computed 15-29 % -> min_run 30')
c3 = dict(VRM_DEFAULT, smooth_s=3)
S3 = SwCurve(c3, lambda d: None, clock=lambda: T[0])
for x in (40, 40, 60):
    T[0] += 1; S3.feed(x)
check(S3.last_sent < 100, f'smoothing: one 60 °C reading does not jump to 100 ({S3.last_sent})')
for bad in ({'input': 'cpu_temp', 'points': [[40, 10]]}, {'input': 'x', 'points': [[1, 1], [2, 2]]},
            {'input': 'cpu_temp', 'points': [[40, 50], [40, 60]]}, {'input': 'cpu_temp', 'points': [[40, 60], [50, 40]]},
            {'input': 'cpu_temp', 'points': [[i, i] for i in range(9)]}):
    check(validate_curve(dict({'hyst': 2, 'smooth_s': 3, 'step': 5, 'min_run': 30}, **bad)) is not None, f'invalid curve rejected {bad["points"][:2]}')
check(validate_curve(VRM_DEFAULT) is None, 'shipped curve valid')
# guardian
G = os.path.join(os.path.dirname(__file__), '..', 'zb', 'zc_guardian.py')
for disarm in (False, True):
    m, sl = pty.openpty()
    import tty; tty.setraw(sl)
    g = subprocess.Popen([sys.executable, '-I', G, str(sl), 'AUTO'], stdin=subprocess.PIPE, pass_fds=(sl,))
    time.sleep(0.3)
    t0 = time.time()
    if disarm:
        g.stdin.write(b'D'); g.stdin.flush()
    g.stdin.close()                              # same as ZenBench dying: EOF
    g.wait(3)
    r, _, _ = select.select([m], [], [], 0.5)
    got = os.read(m, 100) if r else b''
    if disarm:
        check(got == b'', 'disarmed guardian writes nothing')
    else:
        check(b'AUTO' in got and time.time() - t0 < 2, f'guardian writes AUTO on EOF within 2 s ({got!r})')
    os.close(m); os.close(sl)
print('=== swcurve unit:', 'all passed' if not F else f'{len(F)} FAILED')
sys.exit(len(F))
