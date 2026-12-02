"""ZenCool software curve: ZenBench computes the blower duty and sends `FIX n` (Amendment A §2.5). No GTK.

Linear interpolation over 2-8 points; hysteresis on the way down; moving-average input smoothing; rounding to
`step`; `min_run` mapping; boosts (output = max(curve, active boosts)). Decreases are spaced >= 2 s apart.
"""
import time
from collections import deque

INPUTS = ('zc_t_max', 'zc_t0', 'zc_t1', 'zc_t2', 'zc_t3', 'cpu_temp', 'board_temp', 'pkg_w')
VRM_DEFAULT = {'id': 'vrm_default', 'name': 'VRM default', 'input': 'zc_t_max',
               'points': [[35, 0], [40, 30], [50, 60], [58, 100]],
               'boosts': [{'metric': 'pkg_w', 'op': '>=', 'value': 75, 'duty': 100},
                          {'metric': 'limit:VR-TDC', 'op': '==', 'value': 1, 'duty': 100}],
               'hyst': 2.0, 'smooth_s': 3, 'step': 5, 'min_run': 30}


def validate_curve(c):
    """None if valid, else the reason"""
    if not isinstance(c, dict):
        return 'not a curve'
    if c.get('input') not in INPUTS:
        return 'unknown input'
    pts = c.get('points')
    if not isinstance(pts, list) or not 2 <= len(pts) <= 8:
        return '2 to 8 points'
    try:
        xs = [float(p[0]) for p in pts]
        ds = [float(p[1]) for p in pts]
    except (TypeError, ValueError, IndexError):
        return 'points must be [x, duty]'
    if any(b <= a for a, b in zip(xs, xs[1:])):
        return 'x must increase'
    if any(not 0 <= d <= 100 for d in ds) or any(b < a for a, b in zip(ds, ds[1:])):
        return 'duty 0-100, never decreasing'
    for k, lo, hi in (('hyst', 0, 20), ('smooth_s', 0, 60), ('step', 1, 25), ('min_run', 0, 60)):
        v = c.get(k, 0)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
            return f'{k} out of range'
    if len(c.get('boosts') or []) > 4:
        return 'at most 4 boosts'
    return None


def interp(points, x):
    if x <= points[0][0]:
        return float(points[0][1])
    if x >= points[-1][0]:
        return float(points[-1][1])
    for (x0, d0), (x1, d1) in zip(points, points[1:]):
        if x0 <= x <= x1:
            return d0 + (d1 - d0) * (x - x0) / (x1 - x0)
    return float(points[-1][1])


class SwCurve:
    def __init__(self, curve, send, clock=time.monotonic, metric=None):
        self.c = curve
        self.send = send                 # send(duty:int)
        self.clock = clock
        self.metric = metric             # metric(name) -> value, for boosts
        self.hist = deque()
        self.x_eff = None
        self.last_sent = None
        self.last_down_t = -1e9
        self.missing = 0
        self.lost = False
        self.lines = 0

    def duty_for(self, x):
        c = self.c
        h = c.get('hyst', 2.0)
        self.x_eff = x if self.x_eff is None else max(x, min(self.x_eff, x + h))
        d = interp(c['points'], self.x_eff)
        for b in c.get('boosts') or []:
            v = self.metric(b['metric']) if self.metric else None
            if v is not None:
                from zb.core.controllers import OPS
                if OPS.get(b['op'], OPS['>='])(v, b['value']):
                    d = max(d, b['duty'])
        step = c.get('step', 5)
        d = int(round(d / step) * step)
        mr = c.get('min_run', 30)
        if 0 < d < mr:
            d = 0 if d < mr / 2 else mr
        return max(0, min(100, d))

    def feed(self, x):
        """one evaluation; returns 'lost' / 'back' / None"""
        now = self.clock()
        if x is None:
            self.missing += 1
            if self.missing >= 3 and not self.lost:
                self.lost = True
                return 'lost'
            return None
        back = self.lost
        self.missing = 0
        self.lost = False
        sm = self.c.get('smooth_s', 3)
        self.hist.append((now, x))
        while self.hist and now - self.hist[0][0] > max(0.0, sm):
            self.hist.popleft()
        xs = sum(v for _, v in self.hist) / len(self.hist) if sm else x
        d = self.duty_for(xs)
        if back:
            self.last_sent = None
        if d != self.last_sent:
            if self.last_sent is not None and d < self.last_sent and now - self.last_down_t < 2.0:
                return 'back' if back else None
            if self.last_sent is not None and d < self.last_sent:
                self.last_down_t = now
            self.last_sent = d
            self.lines += 1
            self.send(d)
        return 'back' if back else None
