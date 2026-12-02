"""Test plant: a virtual ZenBook (pure Python, virtual time). Power limiter, multi-pole thermals, fans, blower,
throttle point, charger, EC trip, VRM plate, work. Used by the brain tests (Amendment B §7)."""
import math, random


class Plant:
    def __init__(self, seed=1, **kw):
        self.p = dict(Tamb=33.0, R_f=0.10, R_c=0.12, R=(0.08, 0.30, 0.10, 0.06), fan1=0.92, fan2=1.03, zc=1.0,
                      tjmax=100, offset=2, charger_w=100.0, ec_trip_w=999.0, vrhot_c=60.0, rv=0.25, knee_w=None,
                      tdc_a=999.0, degrade=1.0, threads=20)
        self.p.update(kw)
        self.rnd = random.Random(seed)
        self.E = [0.0, 0.0, 0.0, 0.0]
        self.taus = (8.0, 30.0, 120.0, 480.0)
        self.avg = 0.0                 # limiter tau-average
        self.plate = 30.0
        self.t = 0.0
        self.work = 0.0
        self.throttle_count = 0
        self.ec_until = -1
        self.T = self.p['Tamb'] + 2
        self.batt = float(self.p.get('batt0', 80.0))
        self.bt = 30.0

    def step(self, dt, pl1, pl2, tau, demand, threads=20, fan1=False, fan2=False, zc_duty=0, batt_pct=80, ac=True):
        P = self.p
        lim = {}
        p = min(demand, pl2)
        a = math.exp(-dt / tau)
        if a * self.avg + (1 - a) * p > pl1:
            p = max(min(demand, pl1), (pl1 - a * self.avg) / (1 - a))
            p = min(p, pl2, demand)
            lim['PL1'] = True
        elif demand > pl2:
            lim['PL2'] = True
        trip = P['tjmax'] - P['offset']
        if self.T >= trip:
            p *= 0.85
            lim['THERMAL'] = True
            self.throttle_count += 1
        if self.t < self.ec_until:
            p = min(p, 12.0)
            lim['EC-PROCHOT'] = True
        assist = 0.0
        need = p / 0.88 + 12
        if ac and need > P['charger_w']:
            assist = need - P['charger_w']
            if P.get('ec_rule') == 'sustain':          # Amendment D: EC trips on long assist or a low battery
                self.assist_s = getattr(self, 'assist_s', 0.0) + dt if assist > P.get('ec_assist_w', 22) else 0.0
                if self.assist_s >= P.get('ec_assist_s', 15) or self.batt < 25:
                    self.ec_until = self.t + 3
            elif assist > 25 or p > P['ec_trip_w']:
                self.ec_until = self.t + 3
        if P.get('batt_model'):
            self.batt = min(100.0, max(0.0, self.batt - assist * dt / 2.0e3 * 100 / 60 + (0.02 * dt if assist < 1 else 0)))
            self.bt = self.bt + dt / 300 * ((30 + assist * 0.6) - self.bt)
        if self.plate >= P['vrhot_c']:
            p *= 0.7
            lim['VR-HOT'] = True
        self.avg = a * self.avg + (1 - a) * p
        for i, tau_f in enumerate(self.taus):
            k = math.exp(-dt / tau_f)
            self.E[i] = k * self.E[i] + (1 - k) * p
        kappa = 1 - threads / P['threads']
        f = P['degrade'] * (P['fan1'] if fan1 else 1.0) * (P['fan2'] if fan2 else 1.0)
        Tt = P['Tamb'] + f * ((P['R_f'] + P['R_c'] * kappa) * p + sum(r * e for r, e in zip(P['R'], self.E)))
        self.T = Tt + self.rnd.gauss(0, 0.15)
        kp = math.exp(-dt / 120)
        self.plate = kp * self.plate + (1 - kp) * (30 + P['rv'] * (1 - 0.85 * zc_duty / 100) * p)
        eff = max(0.0, p - 7) ** 0.35 if P['knee_w'] is None or p <= P['knee_w'] else \
            (P['knee_w'] - 7) ** 0.35 + P.get('knee_slope', 0.02) * (p - P['knee_w'])
        self.work += eff * dt
        self.t += dt
        rpm1 = 7600 if fan1 else int(2000 + 60 * max(0, self.T - 40))
        rpm2 = 7400 if fan2 else int(1500 + 50 * max(0, self.T - 45))
        return {'t': self.t, 'dt': dt, 'P': p, 'T': float(int(self.T + 0.5)), 'T_exact': self.T, 'lim': lim, 'trip': trip,
                'ac': ac, 'bat_status': 'Discharging' if assist > 1 or not ac else 'Charging', 'bat_w': assist,
                'bat_pct': self.batt if P.get('batt_model') else batt_pct, 'bat_temp': self.bt, 'fan1_rpm': rpm1, 'fan2_rpm': rpm2, 'fan1_full': fan1, 'fan2_full': fan2,
                'busy': threads, 'threads': P['threads'], 'zc_duty': zc_duty, 'plate': self.plate,
                'ti': eff, 'throttle_delta': 1 if lim.get('THERMAL') else 0}


# load generators: demand watts per second
def steady(W, threads=20):
    return lambda t: (W, threads)


def bursty(on_s=20, off_s=70, W=90, idle=8):
    return lambda t: (W if (t % (on_s + off_s)) < on_s else idle, 20 if (t % (on_s + off_s)) < on_s else 2)


def idle_spikes(seed=2):
    rnd = random.Random(seed)
    sched = []
    t = 0.0
    while t < 7200:
        t += rnd.uniform(20, 60)
        sched.append((t, rnd.uniform(1, 5), rnd.uniform(60, 90)))

    def f(now):
        for s0, d, w in sched:
            if s0 <= now < s0 + d:
                return (w, 20)
        return (6 + 2 * math.sin(now / 7), 2)
    return f


def alternate(a, b, period):
    return lambda t: a(t) if int(t // period) % 2 == 0 else b(t)
