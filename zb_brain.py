"""ZenBench AI brain (Amendment B §12, §14.3, §15). Pure computation: imports math only, no I/O, no os.

The helper owns all reads/writes and persistence; this module turns samples into a model, estimates,
job classes, learned limits, a proven ledger and (in AI auto) one switching decision at a time.
Everything is plain dicts/lists so the helper can serialise state with json.
"""
import math

TAUS_F = (8.0, 30.0, 120.0, 480.0)
LIMIT_NAMES = ('EC-PROCHOT', 'THERMAL', 'VR-HOT', 'VR-TDC', 'OTHER/IccMax', 'PL1', 'PL2', 'MAX-TURBO')
CLASSES = ('idle', 'light', 'bursty', 'sustained_few', 'sustained_multi')
CLASS_LABEL = {'idle': 'Idle', 'light': 'Light use', 'bursty': 'Bursts: builds and dev work',
               'sustained_few': 'Steady, few cores', 'sustained_multi': 'Steady, all cores', None: 'Not sure yet'}
T_ENTER = {'sustained_multi': 120.0, 'sustained_few': 180.0, 'bursty': 300.0, 'idle': 60.0, 'light': 60.0}

# ---------------- CPU thermal model: theta = [T0, R_f, R_c, R_8, R_30, R_120, R_480, G_1, G_2, G_z]
# watt regressors are divided by 100, so the R/G parameters are stored x100 (°C per 100 W)
P_NAMES = ('T0', 'R_f', 'R_c', 'R_8', 'R_30', 'R_120', 'R_480', 'G_1', 'G_2', 'G_z')
PRIOR = (35.0, 12.0, 10.0, 8.0, 35.0, 8.0, 4.0, -3.0, 0.0, 0.0)
PRIOR_SD = (10.0, 6.0, 10.0, 8.0, 20.0, 10.0, 8.0, 5.0, 5.0, 2.0)
LO = (10.0, 2.0, 0.0, 0.0, 0.0, 0.0, 0.0, -30.0, -30.0, -10.0)
HI = (70.0, 40.0, 60.0, 80.0, 80.0, 80.0, 80.0, 30.0, 30.0, 10.0)
NOISE_R = 0.12
DT_OK = (0.4, 2.5)


def clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


class RLS:
    """recursive least squares, Kalman form, with bounds projection and covariance floor/ceiling"""
    def __init__(self, prior, sd, lo, hi, r=NOISE_R, q=4e-4, q0=4e-4):
        self.n = len(prior)
        self.th = list(prior)
        self.prior, self.sd, self.lo, self.hi = list(prior), list(sd), list(lo), list(hi)
        self.C = [[(sd[i] ** 2 if i == j else 0.0) for j in range(self.n)] for i in range(self.n)]
        self.r, self.q, self.q0 = r, q, q0
        self.updates = 0

    def predict(self, x):
        return sum(t * v for t, v in zip(self.th, x))

    def update(self, x, y, r=None, dt=1.0):
        r = self.r if r is None else r
        n = self.n
        C = self.C
        Cx = [sum(C[i][j] * x[j] for j in range(n)) for i in range(n)]
        s = sum(x[i] * Cx[i] for i in range(n)) + r
        if s <= 0 or not math.isfinite(s):
            return None
        K = [c / s for c in Cx]
        e = y - self.predict(x)
        for i in range(n):
            self.th[i] += K[i] * e
        for i in range(n):
            for j in range(n):
                C[i][j] -= K[i] * Cx[j]
        for i in range(n):                          # process noise, symmetrise, clip the diagonal
            C[i][i] += (self.q0 * dt if i == 0 else self.q) * (self.sd[i] ** 2 / 100.0)
            for j in range(i + 1, n):
                v = 0.5 * (C[i][j] + C[j][i])
                C[i][j] = C[j][i] = v
            cap = 4 * self.sd[i] ** 2
            if C[i][i] > cap:
                f = math.sqrt(cap / C[i][i])
                for j in range(n):
                    C[i][j] *= f
                    C[j][i] *= f
            if C[i][i] < 1e-9:
                C[i][i] = 1e-9
        for i in range(n):
            self.th[i] = clamp(self.th[i], self.lo[i], self.hi[i])
        self.updates += 1
        return e

    def sds(self):
        return [math.sqrt(max(0.0, self.C[i][i])) for i in range(self.n)]

    def dump(self):
        return {'theta': list(self.th), 'cov': [self.C[i][j] for i in range(self.n) for j in range(i, self.n)],
                'n': self.updates}

    def load(self, d):
        try:
            th, cov = d['theta'], d['cov']
            if len(th) != self.n or len(cov) != self.n * (self.n + 1) // 2 or not all(finite(v) for v in th + cov):
                return False
            self.th = [clamp(v, self.lo[i], self.hi[i]) for i, v in enumerate(th)]
            k = 0
            for i in range(self.n):
                for j in range(i, self.n):
                    self.C[i][j] = self.C[j][i] = cov[k]
                    k += 1
            self.updates = int(d.get('n', 0))
            return True
        except (KeyError, TypeError, ValueError):
            return False


class Filters:
    def __init__(self):
        self.E = {t: None for t in TAUS_F}

    def feed(self, p, dt):
        for t in TAUS_F:
            if self.E[t] is None:
                self.E[t] = p
            else:
                a = math.exp(-dt / t)
                self.E[t] = a * self.E[t] + (1 - a) * p
        return self.E

    def reset(self, p=None):
        for t in TAUS_F:
            self.E[t] = p


def cpu_regressors(P, E, kappa, rho1, rho2, s):
    w = 0.01
    return [1.0, P * w, kappa * P * w, E[8.0] * w, E[30.0] * w, E[120.0] * w, E[480.0] * w,
            rho1 * E[30.0] * w, rho2 * E[30.0] * w, s * E[30.0] * w]


class CpuModel:
    """per-Setup thermal model with forecast scoring"""
    def __init__(self):
        self.rls = RLS(PRIOR, PRIOR_SD, LO, HI)
        self.sig5, self.sig15 = 2.0, 3.0
        self.n_sig = 0
        self.pending = []           # [(due_t, horizon, forecast, P_at)]
        self.r_fast = 0.0
        self.r_slow = 0.0

    def th(self, name):
        return self.rls.th[P_NAMES.index(name)]

    def r_tot(self, kappa=0.0, rho1=0.0, rho2=0.0, s=0.0):
        t = self.rls.th
        return 0.01 * (t[1] + t[2] * kappa + t[3] + t[4] + t[5] + t[6] + (t[7] * rho1 + t[8] * rho2 + t[9] * s))

    def alpha_beta(self, h, E, kappa, rho1, rho2, s):
        """T(h) = alpha + beta * P for constant power P from now (°C, °C/W)"""
        t = self.rls.th
        g = 0.01 * (t[7] * rho1 + t[8] * rho2 + t[9] * s)
        alpha = t[0] + self.r_fast
        beta = 0.01 * (t[1] + t[2] * kappa)
        for i, tau in enumerate(TAUS_F):
            R = 0.01 * t[3 + i] + (g if tau == 30.0 else 0.0)
            k = math.exp(-h / tau)
            alpha += R * k * E[tau]
            beta += R * (1 - k)
        return alpha, beta

    def forecast(self, h, P, E, kappa, rho1, rho2, s):
        a, b = self.alpha_beta(h, E, kappa, rho1, rho2, s)
        return a + b * P

    def score(self, now, T, P=None):
        keep = []
        for due, h, fc, _p in self.pending:
            if now >= due:
                if P is not None and _p and abs(P - _p) > 0.05 * max(_p, 10.0):
                    continue                          # power changed: that forecast assumed it would not
                e = T - fc
                a = 1.0 / 60
                if h == 5:
                    self.sig5 = math.sqrt((1 - a) * self.sig5 ** 2 + a * e * e)
                else:
                    self.sig15 = math.sqrt((1 - a) * self.sig15 ** 2 + a * e * e)
                    self.n_sig += 1
            else:
                keep.append((due, h, fc, _p))
        self.pending = keep[-40:]

    def conf(self):
        return clamp(1 - self.sig15 / 3.0, 0, 1) * min(1.0, self.rls.updates / 300.0)

    def dump(self):
        return dict(self.rls.dump(), sig5=self.sig5, sig15=self.sig15, nsig=self.n_sig)

    def load(self, d):
        if not isinstance(d, dict) or not self.rls.load(d):
            return False
        for k, a in (('sig5', 'sig5'), ('sig15', 'sig15')):
            if finite(d.get(k)) and 0 < d[k] < 20:
                setattr(self, a, d[k])
        self.n_sig = int(d.get('nsig', 0)) if finite(d.get('nsig', 0)) else 0
        return True


class Classifier:
    """job classes (§12.6) with stability and confidence; spikes cannot make a class"""
    def __init__(self):
        self.raw = 'idle'
        self.hist = []              # [(t, class)] last 300 s
        self.w_hist = []            # [(t, P)] last 300 s
        self.busy_hist = []         # [(t, busy)] last 10 s
        self.stable_from = None
        self.last_t = None
        self.cur = 'idle'

    def feed(self, now, P, E, busy):
        self.w_hist.append((now, P))
        self.w_hist = [x for x in self.w_hist if now - x[0] <= 300]
        if busy is not None:
            self.busy_hist.append((now, busy))
        self.busy_hist = [x for x in self.busy_hist if now - x[0] <= 10]
        busy_n = sum(b for _, b in self.busy_hist) / len(self.busy_hist) if self.busy_hist else None
        bursts, duty = self.bursts()
        e8, e30, e120 = E[8.0], E[30.0], E[120.0]
        prev = self.raw
        steady = e30 > 0 and abs(e8 - e30) <= 0.25 * e30
        c = None
        # leave conditions (hysteresis) checked first for the current raw class
        if prev == 'idle' and not e30 > 20:
            c = 'idle'
        elif prev == 'sustained_multi' and not (e30 < 38 or (busy_n is not None and busy_n <= 8)):
            c = 'sustained_multi'
        elif prev == 'sustained_few' and not e30 < 20:
            c = 'sustained_few' if (busy_n is None or busy_n <= 9.5) else None
        elif prev == 'bursty' and not e120 < 16:
            c = 'bursty' if not steady or e30 < 45 else None
        if c is None:
            if e30 < 15 and e120 < 15:
                c = 'idle'
            elif e30 >= 45 and steady and busy_n is not None and busy_n >= 10:
                c = 'sustained_multi'
            elif e30 >= 25 and e120 >= 22 and steady and busy_n is not None and busy_n <= 9:
                c = 'sustained_few'
            elif bursts >= 3 and 0.10 <= duty <= 0.70 and e120 >= 20:
                c = 'bursty'
            else:
                c = 'light'
        self.raw = c
        self.hist.append((now, c))
        self.hist = [x for x in self.hist if now - x[0] <= 300]
        # stable_s: seconds the raw class has been c, gaps <= 10 s tolerated (not counted)
        run, gap, last_c_t = 0.0, 0.0, None
        prev_t = None
        for t, k in reversed(self.hist):
            if prev_t is not None:
                d = prev_t - t
                if k == c:
                    run += d if gap == 0 else 0
                    gap = 0
                else:
                    gap += d
                    if gap > 10:
                        break
            prev_t = t
        self.stable = run
        return c

    def bursts(self):
        n, on, over = 0, False, 0
        for _, p in self.w_hist:
            if p is None:
                continue
            if p >= 45 and not on:
                n += 1
            on = p >= 45
            over += p >= 45
        return n, (over / len(self.w_hist) if self.w_hist else 0.0)

    def conf(self, c, window, now):
        pts = [k for t, k in self.hist if now - t <= window]
        return sum(1 for k in pts if k == c) / len(pts) if pts else 0.0


class Ledger:
    """what the machine has run cleanly (§14.3); the only source for applicable profile numbers"""
    def __init__(self, floor):
        p1, p2, tau = floor
        self.seed = {'sus': p1, 'burst': p2}
        self.sus = p1
        self.burst = p2
        self.burst_s = {}
        b = band(p2)
        if p2 > p1 + 10:
            self.burst_s[b] = tau * math.log((p2 - 10) / (p2 - p1)) if p2 > p1 else 0.0
        self.t = 0.0
        self.hold = None            # (start_t, sum_w, n, temps)
        self.cont = {}              # band -> start of clean continuous time
        self.last5 = []

    def feed(self, now, P, T, clean, trip, pl1=None):
        if P is None:
            return
        self.last5.append((now, P))
        self.last5 = [x for x in self.last5 if now - x[0] <= 15]
        b = band(P)
        if clean:
            for k in list(self.cont):
                if k != b:
                    dur = now - self.cont.pop(k)
                    if k >= 90 and dur > self.burst_s.get(k, 0):
                        self.burst_s[k] = dur
            self.cont.setdefault(b, now)
            if b >= 90:
                dur = now - self.cont[b]
                if dur > self.burst_s.get(b, 0):
                    self.burst_s[b] = dur
            w5 = [p for t, p in self.last5 if now - t <= 5]
            if len(w5) >= 4:
                avg5 = sum(w5) / len(w5)
                if avg5 > self.burst and all(t >= now - 15 for t, _ in self.last5):
                    self.cand_burst = (now, avg5)
            cb = getattr(self, 'cand_burst', None)
            if cb and now - cb[0] >= 10:
                self.burst = max(self.burst, cb[1])
                self.cand_burst = None
                self.t = now
            if self.hold is None or abs(P - self.hold[1] / max(1, self.hold[2])) > 6:
                self.hold = [now, P, 1, [(now, T)]]
            else:
                self.hold[1] += P
                self.hold[2] += 1
                self.hold[3].append((now, T))
                self.hold[3] = [x for x in self.hold[3] if now - x[0] <= 300]
                dur = now - self.hold[0]
                if dur >= 600 and len(self.hold[3]) > 20:
                    slope = (self.hold[3][-1][1] - self.hold[3][0][1]) / max(1e-6, (self.hold[3][-1][0] - self.hold[3][0][0]) / 60)
                    if abs(slope) <= 0.2:
                        avg = self.hold[1] / self.hold[2]
                        # power above the sustained limit only lasts while the tau window fills: that is burst, not sustained
                        if avg > self.sus and (pl1 is None or avg <= pl1 + 2):
                            self.sus = avg
                            self.t = now
        else:
            self.cont.clear()
            self.hold = None
            self.cand_burst = None

    def violation(self, w, clean_secs):
        self.sus = max(self.seed['sus'], min(self.sus, w - 5))
        self.burst = max(self.seed['burst'], min(self.burst, w - 3))
        b = band(w)
        self.burst_s[b] = clean_secs * 0.7

    def decay(self, days):
        if days > 30:
            k = days - 30
            self.sus = max(self.seed['sus'], self.sus - k)
            self.burst = max(self.seed['burst'], self.burst - k)

    def dump(self):
        return {'sus': self.sus, 'burst': self.burst, 'burst_s': {str(k): v for k, v in self.burst_s.items()}, 't': self.t}

    def load(self, d):
        try:
            if finite(d['sus']) and finite(d['burst']):
                self.sus = max(self.seed['sus'], float(d['sus']))
                self.burst = max(self.seed['burst'], float(d['burst']))
            self.burst_s = {int(k): float(v) for k, v in (d.get('burst_s') or {}).items() if finite(v)}
            self.t = float(d.get('t', 0))
        except (KeyError, TypeError, ValueError):
            pass


def band(w):
    return int(w // 5 * 5)


class Brain:
    """one per helper; step() every 1-5 s with a sample dict"""
    def __init__(self, floor=(75.0, 90.0, 448.0), trip=98.0):
        self.floor = floor
        self.trip = trip
        self.F = Filters()
        self.cpu = CpuModel()
        self.cls = Classifier()
        self.ledger = Ledger(floor)
        self.t = None
        self.last_info_t = -1e9
        self.prev_T = None
        self.T_change_t = -1e9
        self.fans_change_t = -1e9
        self.prev_fans = None
        self.resume_t = -1e9
        self.ac_change_t = -1e9
        self.prev_ac = None
        self.m_evt = 0.0
        self.ec = {}                # band(0-9) -> {'w','assist','cause','t','n'}
        self.vr = {}                # context -> {'w','amps','plate','secs','t','n'}
        self.charger = {'k': None, 'w0': None, 'no_assist_max': None, 'assist_min': None, 'n': 0}
        self.assist_run = 0
        self.prev_lim = {}
        self.thermal_events = 0
        self.skipped = 0
        self.curve = {}             # class -> {bin: [n, mean, M2]}
        self.curve_prev = None      # (class, bin, ln TI, ln P)
        self.baseline = None
        self.drift = None
        self.drift_hist = []
        self.faults = 0
        self.status = {}
        self.boot_gap = 0.0

    def p_equilibrium(self, T, P):
        """the steady power that explains temperature T with the current model (filters seeded at rest, not at P)"""
        if not finite(T):
            return P
        rt = self.cpu.r_tot()
        if not finite(rt) or rt <= 0.05:
            return P
        return clamp((T - self.cpu.th('T0')) / rt, 0.0, 120.0)

    # ---------------- the step
    def step(self, s):
        """s: {t, dt, P, T, trip, lim{name:bool}, throttle_delta, ac, bat_status, bat_w, bat_pct, fan1_rpm, fan2_rpm,
               fan1_full, fan2_full, busy, threads, zc_duty, board, resumed(bool), ti}"""
        now = s['t']
        dt = s.get('dt') or 1.0
        P, T = s.get('P'), s.get('T')
        if finite(s.get('trip')):
            self.trip = s['trip']
        if s.get('resumed') or (getattr(self, 'fresh', False) and finite(P) and finite(T)):
            self.fresh = False
            self.resume_t = now
            self.F.reset(self.p_equilibrium(T, P))
            self.cpu.pending.clear()
        ac = s.get('ac')
        if ac != self.prev_ac:
            if self.prev_ac is not None:
                self.ac_change_t = now
            self.prev_ac = ac
        if not finite(P) or not finite(T):
            self.status = {'ok': False, 'why': 'sensors'}
            return self.status
        E = self.F.feed(P, dt)
        threads = s.get('threads') or 20
        busy = s.get('busy')
        kappa = 1 - (busy / threads) if busy is not None else 0.0
        rmax = s.get('rpm_max') or 8000
        rho1 = clamp((s.get('fan1_rpm') or 0) / rmax, 0, 1.2)
        rho2 = clamp((s.get('fan2_rpm') or 0) / rmax, 0, 1.2)
        sd = clamp((s.get('zc_duty') or 0) / 100.0, 0, 1)
        lim = s.get('lim') or {}
        fans = (bool(s.get('fan1_full')), bool(s.get('fan2_full')), round(sd, 1))
        if fans != self.prev_fans:
            self.fans_change_t = now
            self.prev_fans = fans
        if self.prev_T is not None and T != self.prev_T:
            self.T_change_t = now
        # forecast scoring + residuals
        if now - self.resume_t > 30:
            self.cpu.score(now, T, P)                # no forecast scoring right after a resume (filters re-seeded)
        else:
            self.cpu.pending.clear()
        x = cpu_regressors(P, E, kappa, rho1, rho2, sd)
        pred = self.cpu.rls.predict(x)
        e = T - pred
        self.cpu.r_fast = clamp(self.cpu.r_fast + (1 - math.exp(-dt / 10)) * (e - self.cpu.r_fast), -6, 6)
        self.cpu.r_slow = clamp(self.cpu.r_slow + (1 - math.exp(-dt / 60)) * (e - self.cpu.r_slow), -6, 6)
        # estimator update gate
        info = abs(P - E[8.0]) > 2 or now - self.T_change_t <= 3 or now - self.fans_change_t <= 60
        if not info:
            self.skipped += 1
            if self.skipped >= 10:
                info = True
        ok_upd = (DT_OK[0] <= dt <= DT_OK[1] and now - self.resume_t > 5 and now - self.ac_change_t > 5
                  and not lim.get('EC-PROCHOT') and abs(e) <= 8 and info)
        if ok_upd:
            self.skipped = 0
            self.cpu.rls.update(x, T, r=NOISE_R * (4 if s.get('replay') else 1), dt=dt)
        # forecasts to score later (unchanged power)
        for h in (5, 15):
            self.cpu.pending.append((now + h, h, self.cpu.forecast(h, P, E, kappa, rho1, rho2, sd), P))
        self.prev_T = T
        # events: thermal margin
        if lim.get('THERMAL') and not self.prev_lim.get('THERMAL'):
            self.m_evt = min(3.0, self.m_evt + 0.5)
            self.thermal_events += 1
        self.learn_limits(s, now, P, E, lim)
        # classes
        c = self.cls.feed(now, P, E, busy)
        # ledger
        clean = not any(lim.get(n) for n in ('EC-PROCHOT', 'THERMAL', 'VR-HOT')) and not s.get('throttle_delta') \
            and T <= min(self.trip - 2, 96)
        if not clean and P >= self.floor[0] and (lim.get('EC-PROCHOT') or lim.get('VR-HOT') or lim.get('THERMAL')):
            pre = self.pre_event_w()
            if pre:
                secs = now - (self.ledger.cont.get(band(pre)) or now)
                self.ledger.violation(pre, secs)
        self.ledger.feed(now, P, T, clean, self.trip, pl1=s.get('pl1'))
        self.learn_curve(s, c, P, lim)
        self.check_drift(now, P, E, T)
        self.prev_lim = dict(lim)
        self.t = now
        self.status = self.build_status(now, P, T, E, kappa, rho1, rho2, sd, c)
        return self.status

    # ---------------- limits learned from events (§12.7)
    def pre_event_w(self):
        w = [p for t, p in self.ledger.last5 if self.t is not None and t >= self.t - 5]
        if len(w) < 3:
            return None
        best = 0
        for i in range(len(w) - 2):
            best = max(best, sum(w[i:i + 3]) / 3)
        return best

    def learn_limits(self, s, now, P, E, lim):
        ac, bst, bw = s.get('ac'), s.get('bat_status'), s.get('bat_w')
        assist = bool(ac) and bst == 'Discharging' and (bw or 0) >= 1.0
        self.assist_run = self.assist_run + 1 if assist else 0
        ch = self.charger
        if ac:
            if self.assist_run >= 3:
                ch['assist_min'] = P if ch['assist_min'] is None else min(ch['assist_min'], P)
                if bw and P:
                    k = bw / max(1.0, P - (ch['w0'] or P - bw))
                    ch['k'] = clamp(k, 0.8, 1.6)
            elif not assist and E[8.0] is not None:
                ch['no_assist_max'] = E[8.0] if ch['no_assist_max'] is None else max(ch['no_assist_max'], E[8.0])
            lo = (ch['no_assist_max'] - 2) if ch['no_assist_max'] is not None else None
            hi = (ch['assist_min'] + 2) if ch['assist_min'] is not None else None
            if hi is not None and lo is not None:
                ch['w0'] = clamp((lo + hi) / 2, min(lo, hi), max(lo, hi))
                ch['n'] += 1
        if lim.get('EC-PROCHOT') and not self.prev_lim.get('EC-PROCHOT') and now - self.ac_change_t > 5 \
                and (s.get('T') or 0) <= self.trip - 3:
            pre = self.pre_event_w() or P
            pct = s.get('bat_pct')
            b = str(int(clamp((pct or 50) // 10, 0, 9)))
            cause = 'power' if self.assist_run > 0 else ('thermal' if (s.get('board') or 0) >= 65 else 'unknown')
            old = self.ec.get(b)
            if old and now - old['t'] <= 30:
                w = max(old['w'], pre) if old.get('ep') else min(old['w'], pre)
                self.ec[b] = dict(old, w=max(w, old.get('ep_w', 0)), t=now, ep=True, ep_w=max(old.get('ep_w', 0), pre))
            else:
                base = min(pre, old['w']) if old else pre
                self.ec[b] = {'w': base, 'assist': bw, 'cause': cause, 't': now, 'n': (old['n'] + 1) if old else 1,
                              'ep': True, 'ep_w': pre}
        if lim.get('VR-HOT') and not self.prev_lim.get('VR-HOT'):
            pre = self.pre_event_w() or P
            duty = s.get('zc_duty') or 0
            ctx = 'none' if duty <= 0 else ('weak' if duty < 60 else 'strong')
            old = self.vr.get(ctx)
            self.vr[ctx] = {'w': min(pre, old['w']) if old else pre, 'amps': s.get('amps'), 'plate': s.get('plate'),
                            't': now, 'n': (old['n'] + 1) if old else 1}

    def ec_cap(self, pct, now):
        out = None
        b = int(clamp((pct or 50) // 10, 0, 9))
        for k, v in self.ec.items():
            if int(k) >= b and now - v['t'] <= 14 * 86400:      # monotone: a lower band never allows more
                cap = v['w'] - 8 + min(5, (now - v['t']) / 60)
                out = cap if out is None else min(out, cap)
        return out

    def vr_cap(self, duty, now):
        ctx_order = ['none', 'weak', 'strong']
        cur = 'none' if duty <= 0 else ('weak' if duty < 60 else 'strong')
        out = None
        for k in ctx_order[ctx_order.index(cur):]:
            v = self.vr.get(k)
            if v and now - v['t'] <= 14 * 86400:
                out = v['w'] - 3 if out is None else min(out, v['w'] - 3)
        return out

    # ---------------- work per watt (§12.8)
    def learn_curve(self, s, c, P, lim):
        ti = s.get('ti')
        if c not in ('sustained_multi', 'sustained_few', 'bursty') or not finite(ti) or ti <= 0 or P <= 5:
            self.curve_prev = None
            return
        if not (lim.get('PL1') or lim.get('PL2')):
            return
        b = band(P)
        cur = (c, b, math.log(ti), math.log(P + 10.0))
        p = self.curve_prev
        if p and p[0] == c and p[1] != b:
            eps = (cur[2] - p[2]) / (cur[3] - p[3]) if cur[3] != p[3] else None
            if eps is not None and math.isfinite(eps):
                key = str(min(p[1], b))
                st = self.curve.setdefault(c, {}).setdefault(key, [0, 0.0, 0.0])
                st[0] += 1
                d = eps - st[1]
                st[1] += d / st[0]
                st[2] += d * (eps - st[1])
        self.curve_prev = cur

    def knee(self, c, gain_min=0.10):
        bins = self.curve.get(c) or {}
        for k in sorted(bins, key=int):
            n, mean, m2 = bins[k]
            if int(k) < self.floor[0] or n < 5:
                continue
            se = math.sqrt(m2 / (n - 1) / n) if n > 1 else 1.0
            if mean + 2 * se < gain_min:
                return float(k)
        return None

    # ---------------- drift (§12.9)
    def check_drift(self, now, P, E, T):
        if self.baseline is None:
            if self.cpu.rls.updates >= 600 and self.cpu.conf() > 0.6:
                self.baseline = list(self.cpu.rls.th)
            return
        steady = E[30.0] is not None and abs(E[30.0] - (E[120.0] or E[30.0])) <= 5
        if not steady:
            self.drift_hist = []
            return
        t = self.baseline
        x = cpu_regressors(P, E, 0.0, 0.0, 0.0, 0.0)
        base_pred = sum(a * b for a, b in zip(t, x))
        self.drift_hist.append((now, T - base_pred))
        self.drift_hist = [d for d in self.drift_hist if now - d[0] <= 60]
        if len(self.drift_hist) >= 20:
            avg = sum(d for _, d in self.drift_hist) / len(self.drift_hist)
            self.drift = avg if avg >= 3 else None

    # ---------------- estimates (§12.4, §12.5)
    def margins(self, user_target=None):
        m_T = clamp(1.0 + 2 * self.cpu.sig15 + self.m_evt, 2.0, 8.0)
        t_lim = min(self.trip - m_T, 96.0)
        if user_target is not None:
            t_lim = min(t_lim, user_target)
        t_static = self.trip - max(4.0, m_T + 2.0)
        return m_T, t_lim, min(t_static, 96.0)

    def estimates(self, E, kappa, rho1, rho2, s, now, t_lim, pct=None, duty=0.0):
        cpu = self.cpu
        out = {}
        rt = cpu.r_tot(kappa, rho1, rho2, s)
        if rt > 0.002:
            out['thermal_sus'] = (t_lim - cpu.th('T0') - cpu.r_slow) / rt
        best = None
        for h in (1, 2, 4, 8, 12, 20):
            a, b = cpu.alpha_beta(h, E, kappa, rho1, rho2, s)
            if b > 1e-6:
                v = (t_lim - a) / b
                best = v if best is None else min(best, v)
        out['thermal_burst'] = best
        ec = self.ec_cap(pct, now)
        if ec is not None:
            out['ec'] = ec
        vr = self.vr_cap(duty * 100, now)
        if vr is not None:
            out['vrhot'] = vr
        if self.charger.get('w0') is not None:
            out['charger'] = self.charger['w0'] - 2
        out['proven_sus'] = self.ledger.sus
        out['proven_burst'] = self.ledger.burst
        return out

    def build_status(self, now, P, T, E, kappa, rho1, rho2, sd, c):
        m_T, t_lim, t_static = self.margins()
        est = self.estimates(E, kappa, rho1, rho2, sd, now, t_lim, duty=sd)
        fc = [[h, round(self.cpu.forecast(h, P, E, kappa, rho1, rho2, sd), 2)] for h in (1, 2, 5, 10, 15, 20)]
        stable_c = None
        for k in CLASSES:
            if self.cls.conf(k, 60, now) >= 0.8:
                stable_c = k
        return {'ok': True, 't': now, 'T': T, 'P': P, 'trip': self.trip, 'tgt': t_lim, 't_static': t_static, 'm': m_T,
                'fc': fc, 'sig': [round(self.cpu.sig5, 2), round(self.cpu.sig15, 2)], 'conf': round(self.cpu.conf(), 3),
                'r': round(self.cpu.r_fast, 2), 'job': {'raw': c, 'stable_s': round(self.cls.stable, 1), 'class': stable_c,
                                                        'conf': round(self.cls.conf(c, T_ENTER.get(c, 60), now), 2)},
                'est': {k: round(v, 1) for k, v in est.items() if v is not None},
                'model': {n: [round(v, 3), round(sdv, 3)] for n, v, sdv in zip(P_NAMES, self.cpu.rls.th, self.cpu.rls.sds())},
                'led': self.ledger.dump(), 'ec': self.ec, 'vr': self.vr, 'chg': dict(self.charger), 'drift': self.drift,
                'n': self.cpu.rls.updates, 'E': {str(int(k)): round(v, 2) for k, v in E.items()}}

    # ---------------- persistence
    def dump(self):
        return {'version': 1, 'cpu': self.cpu.dump(), 'ledger': self.ledger.dump(), 'ec': self.ec, 'vr': self.vr,
                'charger': self.charger, 'm_evt': self.m_evt, 'curve': self.curve, 'baseline': self.baseline,
                'stats': {'thermal_events': self.thermal_events}}

    def load(self, d):
        if not isinstance(d, dict) or d.get('version') != 1:
            return False
        self.fresh = True                            # power filters are re-seeded from the first temperature
        self.cpu.load(d.get('cpu') or {})
        self.ledger.load(d.get('ledger') or {})
        for k in ('ec', 'vr'):
            v = d.get(k)
            if isinstance(v, dict):
                setattr(self, k, {kk: vv for kk, vv in v.items() if isinstance(vv, dict) and finite(vv.get('w'))})
        if isinstance(d.get('charger'), dict):
            self.charger.update({k: v for k, v in d['charger'].items() if k in self.charger and (v is None or finite(v))})
        if finite(d.get('m_evt')):
            self.m_evt = clamp(d['m_evt'], 0, 3)
        if isinstance(d.get('curve'), dict):
            self.curve = d['curve']
        b = d.get('baseline')
        if isinstance(b, list) and len(b) == len(P_NAMES) and all(finite(v) for v in b):
            self.baseline = b
        return True


# ---------------- profiles: "never below the script" by construction (§13.3)
def profile_ok(main, script, ledger_sus=None, ledger_burst=None, max_pl1=95.0, max_pl2=115.0, late=False):
    """None if the triple is acceptable, else the reason"""
    if not isinstance(main, dict):
        return 'not a profile'
    p1, p2, tau = main.get('pl1'), main.get('pl2'), main.get('tau')
    if not (finite(p1) and finite(p2)) or tau not in (8, 16, 28, 56, 112, 224, 448):
        return 'bad numbers'
    if p1 * 2 != int(p1 * 2) or p2 * 2 != int(p2 * 2):
        return '0.5 W steps'
    P1s, P2s, Ts = script
    if p1 < P1s or p2 < P2s:
        return 'below the script'
    if p2 - p1 < (4 if late else 5):
        return 'PL2 must be at least 4-5 W above PL1'
    if p1 > max_pl1 or p2 > max_pl2:
        return 'above the hard maximum'
    if not late and not (p1 >= P2s or tau >= Ts):
        return 'would allow less than the script at some instant'
    if not late and not never_below(p1, p2, tau, script):
        return 'its burst would run out before the script\'s does'
    if ledger_sus is not None and p1 > ledger_sus + 1e-9:
        return 'PL1 above the proven ledger'
    if ledger_burst is not None and p2 > ledger_burst + 1e-9:
        return 'PL2 above the proven ledger'
    return None


def never_below(p1, p2, tau, script, secs=1800):
    """full demand from idle: the profile's power is >= the script's at every second"""
    a1 = a2 = 0.0
    for _ in range(secs):
        x, a1 = limiter_power(1e9, p1, p2, tau, a1, 1.0)
        y, a2 = limiter_power(1e9, script[0], script[1], script[2], a2, 1.0)
        if x < y - 1e-6:
            return False
    return True


def limiter_power(demand, pl1, pl2, tau, avg, dt):
    """hardware limiter step: power = min(demand, PL2), clamped so the tau-average stays <= PL1"""
    p = min(demand, pl2)
    a = math.exp(-dt / tau)
    nxt = a * avg + (1 - a) * p
    if nxt > pl1:
        p = max(min(demand, pl1), (pl1 - a * avg) / (1 - a))
        p = min(p, pl2, demand)
        nxt = a * avg + (1 - a) * p
    return p, nxt


# ---------------- auto switching (§15): the gate enforces these too
AUTO = {'dwell_s': 600.0, 'reapply_s': 1800.0, 'release_s': 600.0, 'lockout_s': 1800.0, 'per_hour': 4, 'fan_per_hour': 2,
        'fan_gap_s': 600.0, 'min_w': 20.0, 'conf_min': 0.90, 'model_conf': 0.6, 'switch_steady_s': 300.0}


class AutoSwitch:
    """decides at most one change; never acts at idle; never A -> B -> A within 30 min"""
    def __init__(self, cfg=None):
        self.c = dict(AUTO, **(cfg or {}))
        self.active = None           # {'cls','id','since'}
        self.changes = []            # times of profile changes
        self.fan_changes = {1: [], 2: []}
        self.left = {}               # profile id -> time it was left
        self.lockout_until = -1e9
        self.quiet_since = None
        self.last_change = -1e9

    def decide(self, now, st, profiles, healthy=True):
        """st: brain status; profiles: {class: {'id','validated','main','fan1','fan2','epp'}}
        returns ('apply', class, profile) | ('release', reason) | ('hold', code, left_s)"""
        c = self.c
        job = st.get('job') or {}
        raw = job.get('raw')
        E30 = float((st.get('E') or {}).get('30') or 0)
        if not healthy:
            return ('hold', 'not_healthy', None)
        if self.active and (raw in ('idle', 'light') or E30 < c['min_w']):
            self.quiet_since = self.quiet_since if self.quiet_since is not None else now
            left = c['release_s'] - (now - self.quiet_since)
            if c['release_s'] and left <= 0:
                return ('release', 'quiet')
            return ('hold', 'release_wait', max(0.0, left))
        self.quiet_since = None
        if raw in ('idle', 'light') or E30 < c['min_w']:
            return ('hold', 'idle', None)
        if now < self.lockout_until:
            return ('hold', 'lockout', self.lockout_until - now)
        p = profiles.get(raw)
        if not p or not p.get('validated'):
            return ('hold', 'not_validated', None)
        if st.get('conf', 0) < c['model_conf'] or st.get('drift'):
            return ('hold', 'not_confident', None)
        need = T_ENTER.get(raw, 120.0)
        if job.get('stable_s', 0) < need or job.get('conf', 0) < c['conf_min']:
            return ('hold', 'wait_steady', max(0.0, need - job.get('stable_s', 0)))
        if self.active and self.active['id'] == p['id']:
            return ('hold', 'active', None)
        if self.active:
            if job.get('stable_s', 0) < c['switch_steady_s']:
                return ('hold', 'wait_steady', c['switch_steady_s'] - job.get('stable_s', 0))
            if not material(self.active.get('prof'), p):
                return ('hold', 'not_material', None)
        if now - self.last_change < c['dwell_s']:
            return ('hold', 'wait_dwell', c['dwell_s'] - (now - self.last_change))
        if now - self.left.get(p['id'], -1e9) < c['reapply_s']:
            return ('hold', 'recently_left', c['reapply_s'] - (now - self.left[p['id']]))
        if len([t for t in self.changes if now - t < 3600]) >= c['per_hour']:
            return ('hold', 'hourly_limit', None)
        return ('apply', raw, p)

    def fans_allowed(self, now, fan):
        recent = [t for t in self.fan_changes[fan] if now - t < 3600]
        return len(recent) < self.c['fan_per_hour'] and (not recent or now - recent[-1] >= self.c['fan_gap_s'])

    def applied(self, now, cls, p, fans_changed=()):
        if self.active:
            self.left[self.active['id']] = now
        self.active = {'cls': cls, 'id': p['id'], 'since': now, 'prof': p}
        self.changes.append(now)
        self.last_change = now
        for f in fans_changed:
            self.fan_changes[f].append(now)

    def released(self, now, fallback=False, fans_changed=()):
        if self.active:
            self.left[self.active['id']] = now
        self.active = None
        self.quiet_since = None
        self.last_change = now
        if fallback:
            self.lockout_until = now + self.c['lockout_s']
        for f in fans_changed:
            self.fan_changes[f].append(now)


def material(a, b):
    if not a or not b:
        return True
    ma, mb = a.get('main') or {}, b.get('main') or {}
    return (abs((ma.get('pl1') or 0) - (mb.get('pl1') or 0)) >= 3 or abs((ma.get('pl2') or 0) - (mb.get('pl2') or 0)) >= 5
            or a.get('fan1') != b.get('fan1') or a.get('fan2') != b.get('fan2') or a.get('epp') != b.get('epp'))


def supervisor(st, s, budget_ok=True):
    """reasons to fall back to the script now (§15.4); [] = fine"""
    out = []
    T, trip = st.get('T'), st.get('trip')
    lim = s.get('lim') or {}
    if T is not None and trip is not None and T >= trip - 1:
        out.append('at the throttle point')
    if lim.get('THERMAL') or s.get('throttle_delta'):
        out.append('thermal throttling')
    if lim.get('EC-PROCHOT'):
        out.append('EC throttled')
    if lim.get('VR-HOT'):
        out.append('VR-HOT')
    fc20 = dict((h, v) for h, v in (st.get('fc') or []))
    if fc20.get(20) is not None and st.get('tgt') is not None and fc20[20] > st['tgt'] + 1.0:
        out.append('forecast above target')
    if st.get('drift'):
        out.append('running hotter than baseline')
    if not budget_ok:
        out.append('battery assist beyond budget')
    return out
