"""Alert engine: metric conditions held for N seconds -> one alert, re-armed 60 s after it clears. No GTK."""
import time

DEFAULT_ALERTS = [
    {'id': 'cpu_hot', 'enabled': True, 'metric': 'cpu_temp', 'op': '>=', 'value': 97, 'for_s': 10, 'severity': 2,
     'text': 'CPU at {v:.0f} °C for 10 s'},
    {'id': 'thermal', 'enabled': True, 'metric': 'limit:THERMAL', 'op': '==', 'value': 1, 'for_s': 10, 'severity': 1,
     'text': 'Thermal throttling for 10 s'},
    {'id': 'prochot', 'enabled': True, 'metric': 'limit:EC-PROCHOT', 'op': '==', 'value': 1, 'for_s': 3, 'severity': 2,
     'text': 'EC-PROCHOT: the embedded controller is throttling the CPU'},
    {'id': 'vr_hot', 'enabled': True, 'metric': 'limit:VR-HOT', 'op': '==', 'value': 1, 'for_s': 3, 'severity': 2,
     'text': 'VR-HOT: the CPU voltage regulator is too hot'},
    {'id': 'vr_tdc', 'enabled': False, 'metric': 'limit:VR-TDC', 'op': '==', 'value': 1, 'for_s': 30, 'severity': 1,
     'text': 'VR-TDC current limit active for 30 s'},
    {'id': 'assist', 'enabled': True, 'metric': 'assist_w', 'op': '>=', 'value': 1, 'for_s': 10, 'severity': 1,
     'text': 'Battery assisting the charger ({v:.1f} W)'},
    {'id': 'fan1_stopped', 'enabled': True, 'metric': 'fan1_stopped', 'op': '==', 'value': 1, 'for_s': 10, 'severity': 2,
     'text': 'Fan 1 reads 0 rpm while the CPU is at 70 °C or more'},
    {'id': 'hold_failing', 'enabled': True, 'metric': 'hold_paused', 'op': '==', 'value': 1, 'for_s': 0, 'severity': 1,
     'text': 'Hold paused: the power limits do not stick'},
    {'id': 'helper_lost', 'enabled': True, 'metric': 'helper_stopped', 'op': '==', 'value': 1, 'for_s': 0, 'severity': 2,
     'text': 'Root helper stopped: no sensor data, fans back to auto'},
    {'id': 'mem_pressure', 'enabled': True, 'metric': 'mem_psi_some', 'op': '>=', 'value': 10, 'for_s': 10, 'severity': 1,
     'text': 'Memory pressure {v:.0f} % for 10 s'},
    {'id': 'zc_stall', 'enabled': True, 'metric': 'zc_alarm:STALL', 'op': '==', 'value': 1, 'for_s': 0, 'severity': 2,
     'text': 'ZenCool: blower STALLED'},
    {'id': 'zc_no_probe', 'enabled': True, 'metric': 'zc_alarm:NO_PROBE', 'op': '==', 'value': 1, 'for_s': 5, 'severity': 2,
     'text': 'ZenCool: no temperature probe'},
    {'id': 'zc_hot', 'enabled': True, 'metric': 'zc_alarm:HOT', 'op': '==', 'value': 1, 'for_s': 0, 'severity': 2,
     'text': 'ZenCool: probe HOT'},
    {'id': 'zc_no_rpm', 'enabled': True, 'metric': 'zc_alarm:NO_RPM_SIGNAL', 'op': '==', 'value': 1, 'for_s': 0, 'severity': 1,
     'text': 'ZenCool: no rpm signal from the blower'},
    {'id': 'zc_lost', 'enabled': True, 'metric': 'zc_lost', 'op': '==', 'value': 1, 'for_s': 5, 'severity': 1,
     'text': 'ZenCool controller disconnected'},
]
REARM_S = 60
ZC_BITS = {'STALL': 0, 'NO_RPM_SIGNAL': 1, 'NO_PROBE': 2, 'HOT': 3}
OPS = {'>=': lambda a, b: a >= b, '<=': lambda a, b: a <= b, '>': lambda a, b: a > b, '<': lambda a, b: a < b,
       '==': lambda a, b: a == b, '!=': lambda a, b: a != b}


def metric(name, s, ctx):
    """value of a metric for a live sample; None = unknown (never evaluated)"""
    s = s or {}
    if name.startswith('limit:'):
        lim = s.get('limits')
        return None if lim is None else int(bool(lim.get(name[6:])))
    if name.startswith('zc_alarm:'):
        zc = s.get('zc') or {}
        a = zc.get('alarm')
        return None if a is None or not zc.get('connected', True) else int(bool(a >> ZC_BITS[name[9:]] & 1))
    if name == 'cpu_temp':
        return s.get('tc')
    if name == 'board_temp':
        return s.get('tb')
    if name == 'pkg_w':
        return s.get('w')
    if name == 'assist_w':
        return s.get('assist') if s.get('assist') is not None else (0 if s.get('bst') else None)
    if name == 'fan1_rpm':
        return s.get('rpm')
    if name == 'fan1_stopped':
        if s.get('rpm') is None or s.get('tc') is None:
            return None
        return int(s['rpm'] == 0 and s['tc'] >= 70)
    if name == 'mem_psi_some':
        return (s.get('mem') or {}).get('psi_some')
    if name == 'mem_avail':
        return (s.get('mem') or {}).get('avail')
    if name == 'hold_paused':
        return int(bool(ctx.get('hold_paused')))
    if name == 'helper_stopped':
        return int(bool(ctx.get('helper_stopped')))
    if name == 'zc_lost':
        return int(bool(ctx.get('zc_lost')))
    if name == 'zc_hottest':
        t = [x for x in ((s.get('zc') or {}).get('t') or []) if x is not None]
        return max(t) if t else None
    if name == 'p_eff':
        return s.get('peff')
    return None


class Alerts:
    def __init__(self, rules=None, clock=time.monotonic):
        self.rules = [dict(r) for r in (rules or DEFAULT_ALERTS)]
        self.clock = clock
        self.state = {r['id']: {'since': None, 'fired': False, 'cleared': None} for r in self.rules}
        self.history = []            # newest last: {'id','t','severity','text','read'}
        self.muted_until = 0.0
        self.unread = 0

    def feed(self, s, ctx):
        now = self.clock()
        out = []
        for r in self.rules:
            if not r.get('enabled'):
                continue
            S = self.state.setdefault(r['id'], {'since': None, 'fired': False, 'cleared': None})
            v = metric(r['metric'], s, ctx)
            on = v is not None and OPS[r['op']](v, r['value'])
            if not on:
                if S['fired'] and S['cleared'] is None:
                    S['cleared'] = now
                if S['fired'] and S['cleared'] is not None and now - S['cleared'] >= REARM_S:
                    S['fired'] = False
                S['since'] = None
                continue
            S['cleared'] = None
            if S['since'] is None:
                S['since'] = now
            if not S['fired'] and now - S['since'] >= r['for_s']:
                S['fired'] = True
                try:
                    text = r.get('text', r['id']).format(v=v if isinstance(v, (int, float)) else 0)
                except (ValueError, KeyError):
                    text = r['id']
                a = {'id': r['id'], 't': time.time(), 'severity': r['severity'], 'text': text,
                     'muted': now < self.muted_until}
                self.history.append(a)
                del self.history[:-20]
                if not a['muted']:
                    self.unread += 1
                out.append(a)
        return out

    def mute(self, seconds=600):
        self.muted_until = self.clock() + seconds
