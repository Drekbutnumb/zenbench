"""ZenCool heavy-work rule (fixed, never learned): blower at 100 % while the laptop works hard.

ON when any: E_30 >= heavy_w (40 W); E_8 >= 60 W; VR-HOT or VR-TDC in the last 10 s; hottest probe >= 45 °C;
load unknown for 10 s.  OFF when all hold for 120 s: E_30 <= 30, E_8 <= 30, probe <= 42.
Spikes do not trigger it (5 s at 90 W moves E_30 to ~22 W, E_8 to ~47 W). No GTK.
"""
import math, time


class Ewma:
    def __init__(self, tau):
        self.tau, self.v, self.t = tau, None, None

    def feed(self, x, now):
        if x is None:
            return self.v
        if self.v is None:
            self.v, self.t = x, now
            return self.v
        dt = max(0.0, min(30.0, now - self.t))
        a = math.exp(-dt / self.tau)
        self.v = a * self.v + (1 - a) * x
        self.t = now
        return self.v


class HeavyRule:
    OFF_HOLD_S = 120

    def __init__(self, heavy_w=40, clock=time.monotonic):
        self.heavy_w = heavy_w
        self.clock = clock
        self.e30, self.e8 = Ewma(30), Ewma(8)
        self.heavy = False
        self.quiet_since = None
        self.last_known = clock()
        self.vr_t = -1e9
        self.reason = ''

    def feed(self, w, limits=None, probe=None):
        """returns True / False (desired heavy state)"""
        now = self.clock()
        if w is not None:
            self.last_known = now
        e30, e8 = self.e30.feed(w, now), self.e8.feed(w, now)
        if limits and (limits.get('VR-HOT') or limits.get('VR-TDC')):
            self.vr_t = now
        on_reasons = []
        if e30 is not None and e30 >= self.heavy_w:
            on_reasons.append(f'{e30:.0f} W for 30 s')
        if e8 is not None and e8 >= 60:
            on_reasons.append(f'{e8:.0f} W for 8 s')
        if now - self.vr_t <= 10:
            on_reasons.append('VRM limit')
        if probe is not None and probe >= 45:
            on_reasons.append(f'probe {probe:.0f} °C')
        if now - self.last_known >= 10:
            on_reasons.append('load unknown')
        if on_reasons:
            self.heavy = True
            self.quiet_since = None
            self.reason = ', '.join(on_reasons)
            return True
        quiet = (e30 is None or e30 <= 30) and (e8 is None or e8 <= 30) and (probe is None or probe <= 42)
        if self.heavy:
            if quiet:
                if self.quiet_since is None:
                    self.quiet_since = now
                if now - self.quiet_since >= self.OFF_HOLD_S:
                    self.heavy = False
                    self.reason = ''
            else:
                self.quiet_since = None
        return self.heavy

    @property
    def watts8(self):
        return self.e8.v

    def release_in(self):
        if not self.heavy or self.quiet_since is None:
            return None
        return max(0, self.OFF_HOLD_S - (self.clock() - self.quiet_since))
