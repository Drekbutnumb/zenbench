"""Sensor hub (Phase 5): turns the sample, helper `read_sensors` groups and user-side readers into one {id: value} map
for the catalogue, keeps min/max/avg, and decides which helper groups and user readers are needed for what is on
screen (open categories + pinned). Nothing is read for a closed, unpinned category. No GTK."""
import time, os
from zb.core import sensor_catalog as C
from zb.core.sensors_user import UserSensors, rd, SYS

CAT_TIER = {n: t for n, _o, t in C.CATEGORIES}
# user readers needed per category
USER_OF = {'Temperatures': ['thermal_zones', 'hwmon_temps'], 'Throttling': ['throttle_counters', 'cooling_devices'],
           'CPU usage': ['cpu_usage'], 'Fans and cooling': ['platform', 'cooling_devices'], 'iGPU': ['igpu'],
           'Storage': ['block'], 'Battery and charger': ['battery'], 'Network': ['network'], 'System info': ['system', 'platform'],
           'Memory': []}
TIER_S = {'fast': 0, 'slow': 5, 'static': 1e9}


def _pct_line(path):
    for line in (rd(path) or '').splitlines():
        if line.startswith('some'):
            for p in line.split():
                if p.startswith('avg10='):
                    return float(p[6:])
    return None


class SensorHub:
    def __init__(self):
        self.user = UserSensors()
        self.entries = {e['id']: e for e in C.STATIC}
        self.order = [e['id'] for e in C.STATIC]
        self.values = {}
        self.stats = {}                 # id -> [min, max, sum, n]
        self.reset_t = time.time()
        self.last_cat = {}              # category -> monotonic of last refresh
        self.prev_pw = None
        self.user_cache = {}
        self.unavailable = list(C.NOT_AVAILABLE)
        self.changed = True             # entry list changed (dynamic sensors appeared)

    # ---------------- what to read
    def due(self, cats, now):
        return [c for c in cats if now - self.last_cat.get(c, -1e9) >= TIER_S.get(CAT_TIER.get(c, 'fast'), 0) - 0.05]

    def groups_for(self, cats):
        g = []
        for c in cats:
            for x in C.GROUP_OF.get(c, []):
                if x not in g:
                    g.append(x)
        if 'Power' in cats and 'limits' not in g:
            g.append('limits')
        return g[:8]

    def cats_for_ids(self, ids):
        out = []
        for i in ids:
            e = self.entries.get(i)
            if e and e['cat'] not in out:
                out.append(e['cat'])
        return out

    # ---------------- ingest
    def _add(self, e):
        if e['id'] not in self.entries:
            self.entries[e['id']] = e
            self.order.append(e['id'])
            self.changed = True

    def _set(self, k, v):
        self.values[k] = v
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            s = self.stats.get(k)
            if s is None:
                self.stats[k] = [v, v, v, 1]
            else:
                if v < s[0]:
                    s[0] = v
                if v > s[1]:
                    s[1] = v
                s[2] += v
                s[3] += 1

    def reset_stats(self):
        self.stats = {}
        self.reset_t = time.time()

    def stat(self, k):
        s = self.stats.get(k)
        return (s[0], s[1], s[2] / s[3]) if s else (None, None, None)

    def update(self, cats, sample, groups, power=None, now=None):
        """cats: categories to refresh now; sample: GUI sample dict; groups: helper read_sensors 'groups' (or {})"""
        now = time.monotonic() if now is None else now
        s = sample or {}
        g = groups or {}
        U = {}
        for c in cats:
            for r in USER_OF.get(c, []):
                if r in U:
                    continue
                f = getattr(self.user, r)
                try:
                    U[r] = f(now) if r in ('cpu_usage', 'throttle_counters', 'block', 'network') else f()
                except Exception:
                    U[r] = None
            self.last_cat[c] = now
        S = self._set
        if 'Temperatures' in cats or 'Throttling' in cats:
            S('t.cpu_ec', s.get('tc'))
            S('t.board', s.get('tb'))
            t = g.get('temps') or {}
            cores = t.get('cores') or {}
            for k in sorted(cores, key=lambda x: (x[0], int(x[1:]) if x[1:].isdigit() else 0)):
                self._add(C.dynamic(cores=[k])[0])
                self._add(C.dynamic(cores=[k])[1])
                S(f't.core.{k}', cores[k])
            vals = list(cores.values())
            S('t.pkg', t.get('package'))
            S('t.hot', max(vals) if vals else None)
            S('t.avg', sum(vals) / len(vals) if vals else None)
            pv = [v for k, v in cores.items() if k.startswith('P')]
            ev = [v for k, v in cores.items() if k.startswith('E')]
            S('t.pmax', max(pv) if pv else None)
            S('t.emax', max(ev) if ev else None)
            tc = (power or {}).get('tcc') or {}
            tj = t.get('tjmax') or tc.get('tjmax')
            S('t.margin', (tj - (tc.get('offset') or 0) - max(vals)) if tj and vals else None)
            zc = s.get('zc') or {}
            for i, v in enumerate(zc.get('t') or []):
                self._add(C.S(f't.zc{i}', 'Temperatures', f'ZenCool probe {i + 1}', 'Temperature at a ZenCool probe.', '°C', 1,
                              'ZenCool', 70, 85))
                S(f't.zc{i}', v)
            for name, v in (U.get('thermal_zones') or {}).items():
                self._add(C.dynamic(zones=[name])[0])
                S(f'tz.{name}', v)
            for name, v in (U.get('hwmon_temps') or {}).items():
                self._add(C.dynamic(hwmon=[name])[0])
                S(f'hw.{name}', v)
        if 'Throttling' in cats:
            th = g.get('throttle') or {}
            now_ = th.get('now')
            on = [n for n, b in (now_ or {}).items() if b]
            S('thr.any', ', '.join(on) if on else ('none' if now_ is not None else None))
            for n in (now_ or {}):
                self._add(C.S(f'thr.r.{n}', 'Throttling', n, f'Limit reason "{n}" is active right now.', '', 0, 'MSR 0x64F',
                              kind='bool'))
                S(f'thr.r.{n}', bool(now_[n]))
            for k in ('seen', 'igpu', 'ring'):
                v = th.get(k)
                S(f'thr.{k}', (', '.join(v) or 'none') if v is not None else None)
            tc_ = U.get('throttle_counters') or {}
            S('thr.pkg_events_s', tc_.get('pkg_events_s'))
            fl = (g.get('temps') or {}).get('flags_any') or {}
            for n, b in fl.items():
                self._add(C.S(f'thr.f.{n}', 'Throttling', f"Core flag: {n.replace('_', ' ')}",
                              'Set when any core reports this flag right now (MSR 0x19C).', '', 0, 'MSR 0x19C', kind='bool'))
                S(f'thr.f.{n}', bool(b))
            for name, v in (U.get('cooling_devices') or {}).items():
                self._add(C.S(f'cd.{name}', 'Throttling', f'Cooling device {name}', 'Kernel cooling device state, now / max (0 = not acting).',
                              '', 0, '/sys/class/thermal', kind='text'))
                S(f'cd.{name}', v)
        if 'Power' in cats:
            S('p.pkg', s.get('w'))
            pw = g.get('power') or {}
            w = {}
            if self.prev_pw and pw.get('t') and self.prev_pw.get('t') and pw['t'] > self.prev_pw['t']:
                dt = pw['t'] - self.prev_pw['t']
                for n, d in pw.items():
                    if n == 't' or not isinstance(d, dict):
                        continue
                    p = self.prev_pw.get(n)
                    if not isinstance(p, dict) or d.get('uj') is None or p.get('uj') is None:
                        continue
                    de = d['uj'] - p['uj']
                    if de < 0:
                        de += (d.get('range') or 0) + 1
                    w[n] = de / dt / 1e6
            if pw:
                self.prev_pw = pw
            S('p.core', w.get('core'))
            S('p.gpu', w.get('uncore'))
            S('p.psys', w.get('psys'))
            pk = s.get('w') if s.get('w') is not None else w.get('package-0')
            S('p.rest', pk - (w.get('core') or 0) - (w.get('uncore') or 0) if pk is not None and 'core' in w else None)
            z = ((g.get('limits') or {}).get('zones') or {}) or (s.get('zones') or {})
            pl1 = min([x['pl1'] for x in z.values() if x and x.get('pl1')] or [0]) or s.get('pl1')
            pl2 = min([x['pl2'] for x in z.values() if x and x.get('pl2')] or [0]) or s.get('pl2')
            S('p.pl1pct', 100 * pk / pl1 if pk is not None and pl1 else None)
            S('p.pl2pct', 100 * pk / pl2 if pk is not None and pl2 else None)
        if 'Power limits' in cats:
            L = g.get('limits') or {}
            z = L.get('zones') or s.get('zones') or {}
            p1 = [x['pl1'] for x in z.values() if x and x.get('pl1')]
            p2 = [x['pl2'] for x in z.values() if x and x.get('pl2')]
            S('l.eff_pl1', min(p1) if p1 else None)
            S('l.eff_pl2', min(p2) if p2 else None)
            m = L.get('msr_pkg') or {}
            S('l.msr_pl1', (m.get('pl1') or {}).get('w'))
            S('l.msr_tau', (m.get('pl1') or {}).get('tau'))
            S('l.msr_pl2', (m.get('pl2') or {}).get('w'))
            S('l.lock', m.get('lock') if m else None)
            S('l.pl4', L.get('pl4'))
            S('l.tdp', L.get('tdp'))
            S('l.mmio_pl1', (z.get('mmio') or {}).get('pl1'))
            S('l.mmio_pl2', (z.get('mmio') or {}).get('pl2'))
        if 'Clocks' in cats or 'Voltage' in cats:
            th = g.get('threads') or {}
            T = th.get('threads') or {}
            effs, acts, vids = [], [], []
            for k in sorted(T, key=lambda x: int(x)):
                o = T[k] or {}
                e_c, e_u = C.dynamic(threads=[k])
                self._add(e_c)
                S(f'c.thr.{k}', o.get('eff'))
                if o.get('eff') is not None:
                    effs.append(o['eff'])
                if o.get('act') is not None:
                    acts.append(o['act'])
                if o.get('vid'):
                    vids.append(o['vid'])
            S('c.ring', th.get('ring_mhz'))
            S('c.avg_eff', sum(effs) / len(effs) if effs else None)
            S('c.max_act', max(acts) if acts else None)
            S('v.max', max(vids) if vids else s.get('vcore'))
            S('v.avg', sum(vids) / len(vids) if vids else None)
        if 'CPU usage' in cats:
            cu = U.get('cpu_usage') or {}
            th = cu.get('threads') or {}
            for k in sorted(th, key=lambda x: int(x)):
                self._add(C.dynamic(threads=[k])[1])
                S(f'u.thr.{k}', th[k])
            S('u.total', cu.get('total', sum(th.values()) / len(th) if th else None))
            for k in ('user', 'system', 'iowait'):
                S(f'u.{k}', cu.get(k))
            S('u.load1', cu.get('load1'))
            S('u.psi_cpu', cu.get('psi_cpu'))
            S('u.psi_io', cu.get('psi_io'))
        if 'C-states' in cats:
            cs = g.get('cstates') or {}
            for k, v in (cs.get('pkg') or {}).items():
                self._add(C.S(f'cs.{k}', 'C-states', f'Package {k.upper()}', 'Share of time the whole package spent in this idle state.',
                              '%', 1, 'MSR'))
                S(f'cs.{k}', v)
            for core, d in (cs.get('cores') or {}).items():
                for k, v in (d or {}).items():
                    self._add(C.S(f'cs.{core}.{k}', 'C-states', f'Core {core} {k.upper()}', 'Share of time this core spent in this idle state.',
                                  '%', 1, 'MSR'))
                    S(f'cs.{core}.{k}', v)
        if 'Fans and cooling' in cats:
            S('f.f1', s.get('rpm'))
            S('f.f2', s.get('f2rpm'))
            zc = s.get('zc') or {}
            S('f.zc_rpm', zc.get('rpm') if zc.get('connected') else None)
            S('f.zc_duty', zc.get('duty') if zc.get('connected') else None)
            pf = U.get('platform') or {}
            pol = {'0': 'balanced', '1': 'turbo', '2': 'silent'}.get(str(pf.get('thermal_policy')), pf.get('thermal_policy'))
            S('f.policy', pol)
            S('f.profile', pf.get('platform_profile'))
        if 'iGPU' in cats:
            ig = U.get('igpu') or {}
            S('g.act', ig.get('act'))
            S('g.rc6', ig.get('rc6_pct'))
        if 'Memory' in cats:
            m = s.get('mem') or {}
            S('m.used', m.get('used'))
            S('m.avail', m.get('avail'))
            S('m.swap', m.get('swap_used'))
            S('m.psi', _pct_line('/proc/pressure/memory'))
        if 'Storage' in cats:
            for n, d in (U.get('block') or {}).items():
                for e in C.dynamic(disks=[n]):
                    self._add(e)
                S(f'd.{n}.r', d.get('read_mbs'))
                S(f'd.{n}.w', d.get('write_mbs'))
                S(f'd.{n}.busy', d.get('active_pct'))
            for n, d in (g.get('nvme') or {}).items():
                if not isinstance(d, dict):
                    continue
                for k, lab, unit, tip, w_, c_ in (('temp_c', 'temperature', '°C', 'Drive temperature from its SMART log (read at most every 30 s).', 70, 80),
                                                  ('used_pct', 'wear used', '%', 'Share of rated write endurance used.', 80, 95),
                                                  ('spare_pct', 'spare left', '%', 'Spare blocks left.', None, None),
                                                  ('data_written_tb', 'written', 'TB', 'Data written over the drive\'s life.', None, None),
                                                  ('power_on_hours', 'power-on hours', 'h', 'Hours the drive has been on.', None, None),
                                                  ('media_errors', 'media errors', '', 'Unrecoverable data errors. Should be 0.', 1, 1)):
                    if k in d:
                        self._add(C.S(f'nv.{n}.{k}', 'Storage', f'{n} {lab}', tip, unit, 1 if unit == 'TB' else 0, 'NVMe SMART', w_, c_))
                        S(f'nv.{n}.{k}', d[k])
        if 'Battery and charger' in cats:
            b = U.get('battery') or {}
            S('b.pct', b.get('pct', s.get('bpct')))
            S('b.w', b.get('w', s.get('bw')))
            S('b.health', b.get('health_pct'))
            S('b.cycles', b.get('cycles'))
            S('b.limit', b.get('limit'))
            S('b.usbc_w', b.get('usbc_w'))
        if 'Network' in cats:
            for n, d in (U.get('network') or {}).items():
                for e in C.dynamic(nets=[n]):
                    self._add(e)
                S(f'n.{n}.down', d.get('down_mbs'))
                S(f'n.{n}.up', d.get('up_mbs'))
        if 'System info' in cats:
            sy = U.get('system') or {}
            pf = U.get('platform') or {}
            S('s.kernel', sy.get('kernel'))
            S('s.bios', sy.get('bios'))
            S('s.cpu', sy.get('cpu_model'))
            S('s.governor', pf.get('governor'))
            S('s.epp', pf.get('epp'))
            tc = (power or {}).get('tcc') or {}
            S('s.tjmax', tc.get('tjmax') or None)
            S('s.tcc', tc.get('offset'))

    # ---------------- presentation helpers
    def text(self, k, with_unit=True):
        e = self.entries.get(k)
        v = self.values.get(k)
        if e is None:
            return k
        if v is None:
            return '—'
        if e['kind'] == 'bool' or isinstance(v, bool):
            return 'yes' if v else 'no'
        if isinstance(v, str) or e['kind'] == 'text':
            return str(v)
        t = f"{v:.{e['prec']}f}"
        return f"{t} {e['unit']}".strip() if with_unit else t

    def pin_text(self, k):
        e = self.entries.get(k)
        if not e:
            return k
        return f"{e['name']} {self.text(k)}"

    def level(self, k):
        e = self.entries.get(k)
        if not e:
            return 0
        v = self.values.get(k)
        if k.startswith('thr.') and e['kind'] == 'bool':
            return 1 if v else 0
        if e['kind'] == 'margin':
            return 0 if v is None else 2 if v <= 2 else 1 if v < 5 else 0
        if k == 'thr.any':
            return 1 if v not in (None, 'none') else 0
        return C.level(e, v)

    def by_cat(self):
        out = {}
        for i in self.order:
            out.setdefault(self.entries[i]['cat'], []).append(i)
        return out

    def as_text(self, ids=None):
        lines = []
        for cat, ids_ in self.by_cat().items():
            ids_ = [i for i in ids_ if ids is None or i in ids]
            if not ids_:
                continue
            lines.append(f'## {cat}')
            for i in ids_:
                mn, mx, av = self.stat(i)
                e = self.entries[i]
                f = lambda v: '—' if v is None else f"{v:.{e['prec']}f}"
                lines.append(f"{e['name']:<34} {self.text(i):>16}   min {f(mn)}  max {f(mx)}  avg {f(av)}")
        lines.append('## Not available on this laptop')
        lines += [f'{n}: {why}' for n, why in self.unavailable]
        return '\n'.join(lines)
