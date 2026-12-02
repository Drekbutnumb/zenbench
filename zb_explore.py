"""Adaptive calibration ("Explore"), Amendment D. Pure logic, no I/O: step(sample) -> desired setting.
The helper applies the setting and runs the guards' consequences; the GUI only runs the load when want_load.
Sample keys used: t, T, P, lim{}, bat_w, bat_pct, bat_temp, ac, board, nvme, score (work/s) or ti, sensors_ok."""
import math

STEP = 2.5
FAN_LABEL = {'f1': 'fan 1 full, fan 2 auto', 'f2': 'fan 1 auto, fan 2 full', 'full': 'both fans full', 'auto': 'both fans auto'}
DONE_W = 2.5


def snap(w):
    return round(w / STEP) * STEP


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


class Explorer:
    def __init__(self, floor=(75.0, 90.0, 448), depth='quick', ceiling=100.0, fans=True, blower=False,
                 max_pl1=95.0, max_pl2=115.0):
        self.floor = tuple(floor)
        self.depth = depth
        self.ceiling = min(float(ceiling), max_pl2)
        self.max_pl1 = max_pl1
        self.do_fans = bool(fans) and depth == 'full'
        self.do_blower = bool(blower) and depth == 'full'
        self.cap_s = 45 * 60 if depth == 'quick' else 3 * 3600
        self.done_w = 5.0 if depth == 'quick' else DONE_W
        self.t0 = None
        self.state = 'idle'          # idle soak test recharge done stopped
        self.exp = None
        self.why = ''
        self.phase_t = 0.0
        self.buf = []                # samples of the running test
        self.soak = {}
        self.idle_T = None
        self.tmean = []
        self.bursts = {}             # pl2 -> result
        self.sustains = {}           # (fans) -> {w: result}
        self.br = {}                 # brackets: name -> [ok_hi, bad_lo]
        self.ec_wall = None
        self.ec_soft = None
        self.ec_events = 0
        self.vrm_wall = None
        self.knee = None
        self.no_up = False
        self.thermal_total = 0.0
        self.taus = {}               # tau -> result at knee
        self.events = []
        self.n_done = 0
        self.stopped_why = None
        self.confirm = {}            # key -> [values]
        self.bat_hist = []
        self.soak_min_until = 0.0
        self.soak_drop = None
        self.pin = None              # fan setting you chose during the run ('f1', 'f2', 'full', 'auto') or None

    # ------------------------------------------------------------------ helpers
    def log(self, t, text):
        self.events.append({'t': t, 'text': text})
        self.events = self.events[-20:]

    def script(self, load=False, fans=('auto', 'auto')):
        p1, p2, tau = self.floor
        return {'pl1': p1, 'pl2': p2, 'tau': tau, 'fan1': fans[0], 'fan2': fans[1], 'zc': None, 'load': load}

    def highest_burst(self):
        return max(self.bursts) if self.bursts else self.floor[1]

    def upper_ok(self, w):
        if self.ec_wall is not None and w >= self.ec_wall - STEP:
            return False
        if self.ec_soft is not None and w >= self.ec_soft:
            return False
        if self.vrm_wall is not None and w >= self.vrm_wall:
            return False
        return w <= self.ceiling

    def bracket(self, name):
        return self.br.setdefault(name, [None, None])

    def width(self, name):
        ok, bad = self.bracket(name)
        if ok is None or bad is None:
            return None
        return bad - ok

    # ------------------------------------------------------------------ chooser
    def candidates(self):
        """(priority, cost_s, exp, why)"""
        out = []
        p1, p2, tau0 = self.floor
        # 1. PL2 just above the best sustained PL1 (after PL1 is known): a short boost that backs off to PL1
        base = self.fan_modes()[0]
        sus_known = self.width(f'sus_{base}') is not None and self.width(f'sus_{base}') <= self.done_w
        if sus_known and self.knee is None and not self.no_up:
            pl1 = self.best_pl1()
            lo = max(pl1, snap(pl1))
            top = min(self.ceiling, lo + 20)
            w = snap(max([lo] + [k for k in self.bursts if lo < k]) + 5)
            if w <= top and self.upper_ok(w):
                out.append((2.0, 240, {'kind': 'burst', 'pl1': pl1, 'pl2': w, 'tau': 28, 'fans': base, 'zc': None},
                            f'boost to {w:g} W then back to {pl1:g} W: is it worth it?'))
            else:
                ok = [k for k, r in self.bursts.items() if not r.get('skipped') and lo < k <= top]
                self.set_knee(max(ok) if ok and not any(r.get('low') for r in self.bursts.values()) else
                              (max([k for k, r in self.bursts.items() if not r.get('low') and lo < k] or [lo])))
        # 2. sustained walls (thermal + charger) per fan setting
        for fans in self.fan_modes():
            name = f'sus_{fans}'
            base = self.fan_modes()[0]
            if fans != base and self.bracket(f'sus_{base}')[0] is None:
                continue
            ok, bad = self.bracket(name)
            if ok is not None and bad is not None and bad - ok <= self.done_w:
                continue
            if self.thermal_total > 300 and bad is not None:
                continue
            if bad is None:
                start = ok if ok is not None else (self.bracket(f'sus_{base}')[0] if fans != base else p1)
                w = snap(start + 5) if ok is not None else snap(start)
                if w > self.max_pl1 or not self.upper_ok(w):
                    self.bracket(name)[1] = min(self.max_pl1 + STEP, w)
                    if ok is None:
                        self.bracket(name)[0] = p1 - 5
                    continue
                why = f'finding the highest steady power ({"fans " + fans if fans != "auto" else "fans auto"})'
            else:
                lo = ok if ok is not None else max(5.0, bad - 20)
                w = snap((lo + bad) / 2)
                if w <= lo or w >= bad:
                    self.bracket(name)[0] = bad - self.done_w
                    continue
                why = f'narrowing the steady limit ({lo:g}–{bad:g} W)'
            pr = 2.0 * ((bad - (ok or 0)) / STEP if bad is not None else 4) / 4 + (1 if fans == 'auto' else 0)
            out.append((pr, 300, {'kind': 'sustain', 'pl1': w, 'pl2': w, 'tau': 448, 'fans': fans,
                                  'zc': 100 if fans == 'blower' else None}, why))
        # 3. confirm bests twice
        if True:
            bs = self.best_sustain()
            b0 = f'sus_{self.fan_modes()[0]}'
            if bs and len(self.confirm.get(f"sus:{bs['w']}", [])) < 2 and self.width(b0) is not None \
                    and self.width(b0) <= self.done_w:
                out.append((3.0, 300, {'kind': 'sustain', 'pl1': bs['w'], 'pl2': bs['w'], 'tau': 448, 'fans': self.fan_modes()[0],
                                       'zc': None, 'confirm': True}, f"confirming the best steady power ({bs['w']:g} W)"))
            if self.knee is not None and len(self.confirm.get(f'burst:{self.knee}', [])) < 2:
                out.append((3.0, 240, {'kind': 'burst', 'pl1': self.best_pl1(), 'pl2': self.knee, 'tau': 28, 'fans': self.fan_modes()[0],
                                       'zc': None, 'confirm': True}, f'confirming the best burst ({self.knee:g} W)'))
        # 4. hold time per tau at the knee (full)
        if self.depth == 'full' and self.knee is not None:
            for tau in (56, 448):
                if tau not in self.taus:
                    out.append((1.0, 100, {'kind': 'burst', 'pl1': self.best_pl1(), 'pl2': self.knee, 'tau': tau,
                                           'fans': 'auto', 'zc': None, 'tau_test': True},
                                f'how long {self.knee:g} W holds with a {tau} s window'))
                    break
        return sorted(out, key=lambda c: (-c[0], c[1]))

    def fan_modes(self):
        if self.pin:                 # you set the fans yourself: test with exactly that
            return [self.pin]
        m = ['auto']
        if self.do_fans:
            m.append('full')
        if self.do_blower:
            m.append('blower')
        return m

    def choose(self, t):
        if t - self.t0 > self.cap_s:
            return None
        c = self.candidates()
        if not c:
            return None
        _pr, _cost, exp, why = c[0]
        self.why = why
        return exp

    # ------------------------------------------------------------------ results
    def set_knee(self, w):
        if self.knee is None:
            self.knee = w
            self.log(self.phase_t, f'Best burst found: {w:g} W (more watts stop adding score)')

    def best_pl1(self):
        bs = self.best_sustain()
        return bs['w'] if bs else self.floor[0]

    def best_sustain(self, fans=None):
        fans = fans or self.pin or 'auto'
        rows = [r for w, r in (self.sustains.get(fans) or {}).items() if r['ok']]
        return max(rows, key=lambda r: r['score'] or 0) if rows else None

    def finish_burst(self, e, t):
        b = self.buf
        if len(b) < 10:
            return
        s30 = mean([x['score'] for x in b if x['rel'] <= 30])
        s75 = mean([x['score'] for x in b])               # whole test: boost + back-off to PL1
        W = mean([x['P'] for x in b if x['rel'] <= 30])
        held = next((x['rel'] for x in b if x['limit']), None)
        limit = next((x['limit'] for x in b if x['limit']), None)
        r = {'w': e['pl2'], 'tau': e['tau'], 'score30': s30, 'score75': s75, 'W': W, 'held_s': held, 'limit': limit,
             'peak_T': max(x['T'] for x in b), 'bat_w': max(x['bat_w'] for x in b)}
        if e.get('tau_test'):
            self.taus[e['tau']] = r
            return
        if e.get('confirm'):
            self.confirm.setdefault(f"burst:{e['pl2']}", []).append(s75)
            return
        prev = self.bursts.get(snap(e['pl2'] - 5))
        self.bursts[e['pl2']] = r
        if e['tau'] == 28:
            self.taus.setdefault(28, r)
        if prev is None:
            bs = self.best_sustain()
            if bs and bs.get('score') and abs(bs['w'] - e['pl1']) < 0.1:
                prev = {'w': bs['w'], 'score75': bs['score'], 'W': bs.get('W'), 'low': False}
        if prev and prev.get('score75') and s75 is not None:
            gain = (s75 - prev['score75']) / prev['score75'] * 100 / max(1.0, e['pl2'] - prev['w'])
            r['gain'] = gain
            dw = (W or 0) - (prev['W'] or 0)
            low = gain < 0.25 or dw < 1.0
            if low and prev.get('low'):
                self.set_knee(snap(prev['w'] - 5) if prev['w'] - 5 in self.bursts else prev['w'])
            r['low'] = low
        self.log(t, f"Boost {e['pl2']:g} W then {e['pl1']:g} W: {r['W'] or 0:.0f} W in the boost, "
                    f"{'limit after %.0f s' % held if held is not None else 'no limit hit'}")

    def finish_sustain(self, e, t, bad_why=None):
        b = self.buf[-120:]
        W = mean([x['P'] for x in b[-60:]])
        th = sum(1 for x in b if x['lim'].get('THERMAL')) / max(1, len(b))
        batw = mean([x['bat_w'] for x in b[-60:]]) or 0
        r = {'w': e['pl1'], 'W': W, 'T': mean([x['T'] for x in b[-30:]]), 'score': mean([x['score'] for x in b[-60:]]),
             'thermal': th, 'bat_w': batw}
        fans = e['fans']
        thermal_bad = th > 0.05 or bad_why == 'thermal'
        charger_bad = batw > 3
        r['ok'] = not (thermal_bad or charger_bad or bad_why)
        if e.get('confirm'):
            self.confirm.setdefault(f"sus:{e['pl1']}", []).append(r['score'])
            return
        self.sustains.setdefault(fans, {})[e['pl1']] = r
        name = f'sus_{fans}'
        ok, bad = self.bracket(name)
        if r['ok']:
            self.bracket(name)[0] = max(ok or 0, e['pl1'])
        else:
            self.bracket(name)[1] = min(bad if bad is not None else 1e9, e['pl1'])
            if charger_bad:
                c = self.bracket('charger')
                c[1] = min(c[1] if c[1] is not None else 1e9, e['pl1'])
            if thermal_bad:
                c = self.bracket('thermal_' + fans)
                c[1] = min(c[1] if c[1] is not None else 1e9, e['pl1'])
        if r['ok']:
            for nm in ('charger', 'thermal_' + fans):
                c = self.bracket(nm)
                c[0] = max(c[0] or 0, e['pl1'])
        self.log(t, f"Steady {e['pl1']:g} W ({fans}): " + ('held' if r['ok'] else
                    'too hot' if thermal_bad else 'battery had to help' if charger_bad else bad_why))

    # ------------------------------------------------------------------ guards
    def guard(self, s, t):
        """None = fine; ('stop', why) ends the run; ('end', why, kind) ends the test; ('back', why) pre-EC"""
        if not s.get('ac', True):
            return ('stop', 'the charger was unplugged')
        if not s.get('sensors_ok', True) or s.get('T') is None:
            self.missing = getattr(self, 'missing', 0) + 1
            if self.missing >= 3:
                return ('stop', 'a sensor stopped answering')
            return ('wait',)
        self.missing = 0
        lim = s.get('lim') or {}
        if lim.get('EC-PROCHOT'):
            return ('end', 'the EC throttled the CPU', 'ec')
        if lim.get('VR-HOT'):
            return ('end', 'the power stage got hot', 'vrm')
        for k, lab, lim_ in (('board', 'board', 70), ('nvme', 'SSD', 70), ('bat_temp', 'battery', 45)):
            v = s.get(k)
            if v is not None and v > lim_:
                return ('end', f'the {lab} reached {v:.0f} °C', 'hot')
        bw = s.get('bat_w') or 0
        self.bat_hist.append((t, bw))
        self.bat_hist = [x for x in self.bat_hist if t - x[0] <= 20]
        if self.exp and self.state == 'test':
            if bw > 30:
                return ('back', 'the battery was supplying over 30 W')
            if len(self.bat_hist) >= 18 and min(x[1] for x in self.bat_hist) > 20:
                return ('back', 'the battery supplied over 20 W for 20 s')
            if len(self.bat_hist) >= 3 and (self.bat_hist[-1][1] - self.bat_hist[-3][1]) / max(0.5, self.bat_hist[-1][0] - self.bat_hist[-3][0]) > 2 \
                    and bw > 12:
                return ('back', 'battery draw was climbing fast')
        if (s.get('bat_pct') or 100) < 30 and self.state == 'test':
            return ('recharge', 'battery below 30 %')
        return None

    # ------------------------------------------------------------------ main step
    def start(self, t):
        self.t0 = t
        self.phase_t = t
        self.state = 'soak'
        self.exp = None
        self.why = 'cooling down to a known start'
        self.soak = {'t': t, 'hist': []}
        self.log(t, 'Calibration started')

    def stop(self, t, why):
        if self.state not in ('done', 'stopped'):
            self.state = 'stopped'
            self.stopped_why = why
            self.exp = None
            self.log(t, f'Stopped: {why}')

    def resume(self, t):
        if self.state == 'stopped':
            self.stopped_why = None
            self.cap_s += t - (self.t0 or t)      # time stopped does not count
            self.t0 = t
            self.state = 'soak'
            self.exp = None
            self.soak = {'t': t, 'hist': []}
            self.log(t, 'Resumed')

    def skip(self, t):
        if self.state == 'test' and self.exp:
            self.log(t, 'Test skipped')
            self.mark_skip(self.exp)
            self.to_soak(t, 0)

    def abort_test(self, t, why):
        """a setting changed under a running test: its data is mixed, so it is thrown away and run again"""
        if self.state == 'test' and self.exp:
            self.log(t, f'Test restarted ({why})')
            n = self.n_done
            self.to_soak(t, 0)
            self.n_done = n

    def mark_skip(self, e):
        if e['kind'] in ('burst', 'ramp') and not e.get('confirm') and not e.get('tau_test'):
            self.bursts[e['pl2']] = {'w': e['pl2'], 'score30': None, 'score75': None, 'W': None, 'held_s': None,
                                     'limit': 'skipped', 'skipped': True}
            self.no_up = True
        elif e.get('tau_test'):
            self.taus[e['tau']] = {'skipped': True}
        elif e.get('confirm'):
            key = f"sus:{e['pl1']}" if e['kind'] == 'sustain' else f"burst:{e['pl2']}"
            self.confirm.setdefault(key, []).extend([None, None])
        else:
            self.bracket(f"sus_{e['fans']}")[1] = e['pl1']

    def to_soak(self, t, min_s):
        self.state = 'soak'
        self.exp = None
        self.buf = []
        self.soak = {'t': t, 'hist': []}
        self.soak_min_until = t + min_s
        self.n_done += 1
        self.phase_t = t

    def step(self, s):
        t = s['t']
        T = s.get('T')
        if T is not None:
            self.tmean.append((t, T))
            self.tmean = [x for x in self.tmean if t - x[0] <= 60]
            if len(self.tmean) >= 50:
                m = mean([x[1] for x in self.tmean])
                self.idle_T = m if self.idle_T is None else min(self.idle_T, m)
        if self.state in ('idle', 'done', 'stopped'):
            return None
        pin = s.get('fan_pin')
        if pin != self.pin:
            self.pin = pin
            self.log(t, 'Fans changed by you: ' + (FAN_LABEL.get(pin, pin) if pin else 'back to AI control'))
            self.abort_test(t, 'fans changed')
        if s.get('changed'):
            self.abort_test(t, s['changed'])
        g = self.guard(s, t)
        if g and g[0] == 'wait':
            return None
        if g and g[0] == 'stop':
            self.stop(t, g[1])
            return self.script()
        if self.state == 'recharge':
            if (s.get('bat_pct') or 0) >= 55:
                self.log(t, 'Battery recharged')
                self.to_soak(t, 0)
                self.n_done -= 1
            return self.script()
        if g and g[0] == 'recharge':
            self.state = 'recharge'
            self.exp = None
            self.why = 'letting the battery recharge'
            self.log(t, 'Battery below 30 %: recharging before the next test')
            return self.script()
        if self.state == 'test' and g:
            e = self.exp
            w = e['pl2'] if e['kind'] != 'sustain' else e['pl1']
            if g[0] == 'back':
                self.ec_soft = min(self.ec_soft or 1e9, w)
                if e['kind'] == 'sustain':
                    self.finish_sustain(e, t, 'battery')
                else:
                    self.finish_burst(e, t)
                self.log(t, f'Backed off at {w:g} W: {g[1]}')
                self.to_soak(t, 0)
                return self.script()
            kind = g[2]
            if kind == 'ec':
                self.ec_events += 1
                self.ec_wall = min(self.ec_wall or 1e9, snap(w - 5) if e['kind'] != 'sustain' else w)
                self.log(t, f'Found the EC limit near {w:g} W. Staying below it.')
                if self.ec_events >= 3:
                    self.no_up = True
            elif kind == 'vrm':
                self.vrm_wall = min(self.vrm_wall or 1e9, w)
                self.log(t, f'Power stage hot at {w:g} W')
            else:
                self.log(t, f'Test ended: {g[1]}')
            if e['kind'] == 'sustain':
                self.finish_sustain(e, t, kind)
            self.to_soak(t, 180 if kind == 'vrm' else 0)
            if kind == 'hot':
                self.soak_drop = (T or 60) - 8
            return self.script()
        if self.state == 'soak':
            return self.step_soak(s, t)
        return self.step_test(s, t)

    def step_soak(self, s, t):
        T = s.get('T')
        h = self.soak['hist']
        h.append((t, T))
        h[:] = [x for x in h if t - x[0] <= 30]
        el = t - self.soak['t']
        target = (self.idle_T or 40) + 4
        if self.soak_drop is not None:
            target = min(target, self.soak_drop)
        slope = (h[-1][1] - h[0][1]) if len(h) > 1 and h[-1][0] - h[0][0] >= 25 else 99
        cool = T is not None and T <= target and abs(slope) < 0.5
        if (cool or el > 180) and t >= self.soak_min_until:
            if 'settle' not in self.soak:
                nxt = self.choose(t)
                if nxt is None:
                    self.state = 'done'
                    self.log(t, 'Calibration finished')
                    return self.script()
                if nxt['kind'] in ('burst', 'ramp') and (s.get('bat_pct') or 100) < 40:
                    self.state = 'recharge'
                    self.log(t, 'Battery below 40 %: recharging before a burst test')
                    return self.script()
                self.soak['settle'] = t
                self.soak['next'] = nxt
                self.soak['why'] = self.why
                self.soak_drop = None
            if t - self.soak['settle'] >= 20:
                self.exp = self.soak['next']
                self.why = self.soak.get('why', '')
                self.state = 'test'
                self.buf = []
                self.phase_t = t
                self.bat_hist = []
                return self.setting(self.exp, 0)
            e = self.soak['next']
            self.why = 'settling before the next test'
            return self.script(fans=self.fans_of(e))
        self.why = f'cooling down to start the next test ({T:.0f} → {target:.0f} °C)' if T is not None else 'cooling down'
        return self.script(fans=('full', 'full'))

    def fans_of(self, e):
        return ('full', 'full') if e['fans'] == 'full' else ('auto', 'auto')

    def setting(self, e, rel):
        f1, f2 = self.fans_of(e)
        if e['kind'] == 'ramp':
            start = self.highest_burst()
            pl2 = min(e['pl2'], snap(start + 5 * (1 + int(rel // 12))))
        else:
            pl2 = e['pl2']
        pl1 = min(e['pl1'], pl2)
        return {'pl1': pl1, 'pl2': pl2, 'tau': e['tau'], 'fan1': f1, 'fan2': f2, 'zc': e.get('zc'), 'load': True}

    def step_test(self, s, t):
        e = self.exp
        rel = t - self.phase_t
        lim = s.get('lim') or {}
        limit = 'THERMAL' if lim.get('THERMAL') else 'charger' if (s.get('bat_w') or 0) > 3 else None
        sc = s.get('score', s.get('ti'))
        self.buf.append({'rel': rel, 'P': s.get('P'), 'T': s.get('T') or 0, 'lim': lim, 'bat_w': s.get('bat_w') or 0,
                         'score': sc, 'limit': limit})
        if lim.get('THERMAL'):
            self.thermal_total += s.get('dt') or 1
        if e['kind'] in ('burst', 'ramp'):
            dur = 180                                      # the boost plus the back-off to PL1, scored as a whole
            if rel >= dur:
                self.finish_burst(e, t)
                self.to_soak(t, 0)
                return self.script()
            return self.setting(e, rel)
        # sustain
        th60 = len(self.buf) >= 60 and all(x['lim'].get('THERMAL') for x in self.buf[-60:])
        if th60:
            self.finish_sustain(e, t, 'thermal')
            self.to_soak(t, 0)
            return self.script()
        Ts = [x['T'] for x in self.buf[-60:]]
        steady = rel >= 240 and len(Ts) >= 55 and max(Ts) - min(Ts) < 1.2 and abs(Ts[-1] - Ts[0]) < 0.3 + 1.0
        if steady or rel >= 600:
            self.finish_sustain(e, t)
            self.to_soak(t, 0)
            return self.script()
        return self.setting(e, rel)

    # ------------------------------------------------------------------ outputs
    def progress(self, t):
        if self.t0 is None:
            return 0.0, None
        el = t - self.t0
        c = len(self.candidates()) if self.state not in ('done', 'stopped') else 0
        left = c * 360
        pct = 1.0 if self.state == 'done' else min(0.97, el / max(1.0, el + left))
        return pct, min(left, max(0, self.cap_s - el))

    def walls(self):
        out = {}
        for nm in ('sus_auto', 'sus_full', 'sus_f1', 'sus_f2', 'sus_blower', 'charger', 'thermal_auto', 'thermal_full',
                   'thermal_f1', 'thermal_f2'):
            ok, bad = self.br.get(nm, [None, None])
            if ok is not None or bad is not None:
                out[nm] = {'ok': ok, 'bad': bad}
        if self.ec_wall is not None:
            out['ec'] = {'bad': self.ec_wall + 5, 'ok': self.ec_wall}
        if self.ec_soft is not None:
            out['ec_soft'] = {'bad': self.ec_soft}
        if self.vrm_wall is not None:
            out['vrm'] = {'bad': self.vrm_wall}
        return out

    def results(self):
        bs = self.best_sustain()
        res = {'knee': self.knee, 'best_sustain': bs['w'] if bs else None,
               'best_sustain_T': bs['T'] if bs else None, 'walls': self.walls(), 'bursts': {}, 'sustains': {}}
        for w, r in sorted(self.bursts.items()):
            if not r.get('skipped'):
                res['bursts'][str(w)] = {k: r.get(k) for k in ('W', 'score30', 'score75', 'held_s', 'limit')}
        for fans, d in self.sustains.items():
            res['sustains'][fans] = {str(w): {k: r.get(k) for k in ('W', 'T', 'score', 'ok')} for w, r in sorted(d.items())}
        ta = {k: v for k, v in self.taus.items() if not v.get('skipped')}
        if ta:
            res['best_tau'] = max(ta, key=lambda k: ta[k].get('score75') or 0)
        a = self.best_sustain('auto')
        for fans in ('full', 'blower'):
            b = self.best_sustain(fans)
            if a and b:
                res[f'{fans}_worth_w'] = b['w'] - a['w']
        prof = {}
        if bs:
            prof['sustained_multi'] = {'pl1': bs['w'], 'pl2': max(bs['w'], self.floor[1]), 'tau': 448}
        if self.knee:
            prof['bursty'] = {'pl1': max(self.floor[0], bs['w'] if bs else self.floor[0]),
                              'pl2': max(self.knee, self.floor[1]), 'tau': res.get('best_tau', 28)}
        res['profiles'] = prof
        res['fans'] = self.pin or 'auto'
        return res

    def status(self, t):
        pct, eta = self.progress(t)
        e = self.exp
        return {'state': self.state, 'exp': e, 'why': self.why, 'n_done': self.n_done, 'pct': round(pct, 3),
                'eta_s': eta, 'want_load': self.state == 'test', 'elapsed': (t - self.t0) if self.t0 else 0,
                'rel': (t - self.phase_t) if self.state == 'test' else None, 'walls': self.walls(), 'knee': self.knee,
                'best': {'sustain': self.best_pl1() if self.best_sustain() else None, 'burst': self.knee},
                'events': self.events[-8:], 'stopped_why': self.stopped_why, 'depth': self.depth, 'fan_pin': self.pin,
                'points': [{'w': w, 's': r.get('score75'), 'k': 'b'} for w, r in sorted(self.bursts.items()) if r.get('score75')] +
                          [{'w': w, 's': r.get('score'), 'k': 's', 'ok': r['ok']} for w, r in sorted((self.sustains.get('auto') or {}).items())]}

    # ------------------------------------------------------------------ persistence
    KEEP = ('pin', 'floor', 'depth', 'ceiling', 'do_fans', 'do_blower', 'cap_s', 'done_w', 'state', 'idle_T', 'br', 'ec_wall',
            'ec_soft', 'ec_events', 'vrm_wall', 'knee', 'no_up', 'thermal_total', 'events', 'n_done', 'stopped_why',
            'confirm', 'max_pl1')

    def dump(self):
        d = {k: getattr(self, k) for k in self.KEEP}
        d['floor'] = list(self.floor)
        d['bursts'] = {str(k): v for k, v in self.bursts.items()}
        d['sustains'] = {f: {str(k): v for k, v in dd.items()} for f, dd in self.sustains.items()}
        d['taus'] = {str(k): v for k, v in self.taus.items()}
        d['version'] = 1
        return d

    @classmethod
    def load(cls, d):
        x = cls()
        if not isinstance(d, dict) or d.get('version') != 1:
            return None
        for k in cls.KEEP:
            if k in d:
                setattr(x, k, d[k])
        x.floor = tuple(x.floor)
        x.bursts = {float(k): v for k, v in (d.get('bursts') or {}).items()}
        x.sustains = {f: {float(k): v for k, v in dd.items()} for f, dd in (d.get('sustains') or {}).items()}
        x.taus = {int(k): v for k, v in (d.get('taus') or {}).items()}
        if x.state in ('soak', 'test', 'recharge'):
            x.state = 'stopped'
            x.stopped_why = x.stopped_why or 'the helper restarted'
        return x
