"""Change detection: consecutive live samples -> events. No GTK, no I/O."""
import time
from zb.core.common import LIMITS

SEV_LIMIT = {'EC-PROCHOT': 2, 'THERMAL': 1, 'VR-HOT': 2, 'VR-TDC': 1, 'OTHER/IccMax': 0, 'PL1': 0, 'PL2': 0, 'MAX-TURBO': 0}
ICON = {0: '·', 1: '!', 2: '‼'}


class EventDetector:
    """limit_on after 2 consecutive samples, limit_off after 5; other edges on change"""
    ON_N, OFF_N = 2, 5

    def __init__(self):
        self.lim_state = {n: False for n in LIMITS}
        self.lim_cnt = {n: 0 for n in LIMITS}
        self.ac = None
        self.assist = False
        self.f1 = self.f2 = None
        self.oom = None
        self.mem_warn = False
        self.helper = None
        self.ovr = '?'

    def feed(self, s, ac=None, helper_ok=None):
        ev = []
        now = time.time()

        def add(kind, sev, text, data=None):
            ev.append({'t': now, 'kind': kind, 'severity': sev, 'text': text, 'data': data})
        if helper_ok is not None and helper_ok != self.helper:
            if self.helper is not None:
                add('helper_back' if helper_ok else 'helper_lost', 0 if helper_ok else 2,
                    'Root helper running again' if helper_ok else 'Root helper stopped - no sensor data')
            self.helper = helper_ok
        lim = s.get('limits')
        if lim:
            for n in LIMITS:
                on = bool(lim.get(n))
                if on != self.lim_state[n]:
                    self.lim_cnt[n] += 1
                    if self.lim_cnt[n] >= (self.ON_N if on else self.OFF_N):
                        self.lim_state[n] = on
                        self.lim_cnt[n] = 0
                        add('limit_on' if on else 'limit_off', SEV_LIMIT[n] if on else 0,
                            f'{n} limit {"active" if on else "ended"}', {'limit': n})
                else:
                    self.lim_cnt[n] = 0
        if ac is not None and ac != self.ac:
            if self.ac is not None:
                add('ac_plugged' if ac else 'ac_unplugged', 0 if ac else 1,
                    'Charger plugged in' if ac else 'Charger unplugged')
            self.ac = ac
        a = s.get('assist') is not None
        if a != self.assist:
            add('assist_on' if a else 'assist_off', 1 if a else 0,
                f"Battery assisting the charger ({s.get('bw') or 0:.1f} W)" if a else 'Battery assist ended',
                {'w': s.get('bw')} if a else None)
            self.assist = a
        f1, f2 = s.get('fan'), s.get('f2mode')
        if f1 is not None or f2 is not None:
            if (self.f1, self.f2) != (f1, f2) and self.f1 is not None:
                name = {0: 'full', 2: 'auto', 1: 'manual'}
                add('fan_mode_changed', 0, f"Fans: F1 {name.get(f1, '?')} / F2 {f2 or '?'}", {'f1': f1, 'f2': f2})
            self.f1, self.f2 = f1, f2
        m = s.get('mem') or {}
        o = m.get('oom')
        if o is not None:
            if self.oom is not None and o > self.oom:
                add('oom_kill', 2, f'Kernel OOM killer ran ({o - self.oom} kill(s))', {'n': o - self.oom})
            self.oom = o
        warn = (m.get('psi_some') or 0) >= 10 or (m.get('avail') is not None and m.get('avail') < 1.0)
        if warn != self.mem_warn:
            if warn:
                add('mem_warning', 1, f"Memory pressure {m.get('psi_some') or 0:.0f} %, {m.get('avail') or 0:.1f} GB available")
            self.mem_warn = warn
        ovr = s.get('override')
        if ovr != self.ovr:
            if self.ovr != '?':
                add('preset_changed', 0, f"Power limits: {ovr or 'script default'}", {'override': ovr})
            self.ovr = ovr
        return ev
