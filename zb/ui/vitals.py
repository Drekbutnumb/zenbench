"""Gauge rail, limits row (+ automation chips) and warning lane (Amendment C §C4.1–C4.3).

Each gauge is one DrawingArea (cairo + Pango): label, big tabular number laid out against a template, unit in the
measurand / band colour, sub-line, scale track with limit marks, 2-minute sparkline. Seven states: normal, warn,
crit, n/a, disconnected, stale, loading. Redraws only when visible and only when something visible changed."""
import time
from collections import deque
from zb.ui import HAVE_CAIRO  # noqa: F401
import gi
gi.require_version('PangoCairo', '1.0')
from gi.repository import Gtk, Pango, PangoCairo, GLib
from zb.perf import PERF
from zb.core.common import LIMITS
from zb.ui import tokens as T

FONT = 'Inter, Adwaita Sans, Ubuntu Sans, Cantarell, sans-serif'
PILL = {'EC-PROCHOT': ('EC throttle', 'crit', 'The embedded controller is forcing the CPU down (PROCHOT).'),
        'THERMAL': ('Thermal', 'crit', 'The CPU reached its throttle point.'),
        'VR-HOT': ('VRM hot', 'crit', "The CPU's voltage regulator is too hot (VR-HOT)."),
        'VR-TDC': ('VRM current', 'warn', "The voltage regulator's sustained current limit (VR-TDC)."),
        'OTHER/IccMax': ('Current max', 'warn', 'Peak current or another electrical limit (IccMax).'),
        'PL1': ('PL1', 'warn', 'Sustained power limit.'),
        'PL2': ('PL2', 'warn', 'Burst power limit.'),
        'MAX-TURBO': ('Turbo max', 'info', 'Running at the highest clock the CPU allows. This is normal at light load.')}
FONTS = {}


def font(size, weight):
    k = (size, weight)
    if k not in FONTS:
        FONTS[k] = Pango.FontDescription.from_string(f'{FONT} {weight} {size}px')
    return FONTS[k]


class Gauge(Gtk.DrawingArea):
    def __init__(self, key, label, unit, lo, hi, hue='power', fmt='{:.0f}', heat_at=None, tooltip='', template='0000'):
        super().__init__(hexpand=True, content_height=84, focusable=True)
        self.key, self.label, self.unit, self.lo, self.hi = key, label, unit, lo, hi
        self.hue, self.fmt, self.heat_at, self.template = hue, fmt, heat_at, template
        self.value = None
        self.sub = ''
        self.marks = []
        self.hist = deque(maxlen=120)
        self.state = 0
        self.mode = 'loading'            # normal | na | disc | stale | loading
        self.reason = ''
        self.sig = None
        self.set_tooltip_text(tooltip)
        self.set_draw_func(self.draw)

    def set(self, value, sub='', marks=None, state=None, mode=None, reason=''):
        self.value = value
        self.sub = sub
        if marks is not None:
            self.marks = marks
        self.hist.append(value)
        self.mode = mode or ('normal' if value is not None else self.mode if self.mode in ('na', 'disc') else 'normal')
        if state is not None:
            self.state = state
        elif self.heat_at and value is not None:
            w, h = self.heat_at
            self.state = 2 if value >= h else 1 if value >= w else 0
        else:
            self.state = 0
        self.reason = reason
        sig = (None if value is None else self.fmt.format(value), sub, self.state, self.mode, tuple(m[0] for m in self.marks),
               len(self.hist) >= 10 and self.hist[-1])
        if sig == self.sig:
            return
        self.sig = sig
        if self.get_mapped():
            PERF['queue_draws'] += 1
            self.queue_draw()

    def band(self):
        if self.heat_at:
            if self.value is None:
                return T.c('muted')
            w, h = self.heat_at
            return T.c('crit') if self.value >= h else T.c('tb') if self.value >= w else T.c('probe')
        return T.c({'power': 'power', 'volt': 'volt', 'clock': 'clock', 'fan': 'fan', 'mem': 'mem'}.get(self.hue, 'ink'))

    def _t(self, cr, txt, size, weight, rgb, x, y, alpha=1.0, width=None):
        lay = PangoCairo.create_layout(cr)
        lay.set_font_description(font(size, weight))
        attrs = Pango.AttrList()
        try:
            attrs.insert(Pango.attr_font_features_new('tnum 1'))
        except (AttributeError, TypeError):
            pass
        lay.set_attributes(attrs)
        lay.set_text(txt, -1)
        if width:
            lay.set_width(int(width * Pango.SCALE))
            lay.set_ellipsize(Pango.EllipsizeMode.END)
        _i, log = lay.get_pixel_extents()
        cr.set_source_rgba(*rgb, alpha)
        cr.move_to(x, y)
        PangoCairo.show_layout(cr, lay)
        return log.width, log.height

    def draw(self, da, cr, W, H):
        r = 10
        cr.new_sub_path()
        for (cx, cy, a0) in ((W - r - 0.5, r + 0.5, -1.5708), (W - r - 0.5, H - r - 0.5, 0), (r + 0.5, H - r - 0.5, 1.5708),
                             (r + 0.5, r + 0.5, 3.1416)):
            cr.arc(cx, cy, r, a0, a0 + 1.5708)
        cr.close_path()
        mode = self.mode
        if self.state == 2 and mode == 'normal':
            s = T.c('surface'); c = T.c('crit')
            cr.set_source_rgb(*(s[i] * 0.86 + c[i] * 0.14 for i in range(3)))
        else:
            cr.set_source_rgb(*T.c('surface'))
        cr.fill_preserve()
        if mode == 'disc':
            cr.set_dash([4, 3])
            cr.set_source_rgb(*T.c('ctl'))
            cr.set_line_width(1)
        elif self.state == 2 and mode == 'normal':
            cr.set_source_rgb(*T.c('crit'))
            cr.set_line_width(2)
        elif self.state == 1 and mode == 'normal':
            cr.set_source_rgb(*T.c('warn'))
            cr.set_line_width(1.5)
        else:
            cr.set_source_rgb(*T.c('line'))
            cr.set_line_width(1)
        cr.stroke()
        cr.set_dash([])
        alpha = 0.6 if mode == 'disc' else 1.0
        col = self.band()
        # sparkline (hidden until 10 samples)
        vals = [v for v in self.hist if v is not None]
        if len(vals) >= 10 and mode == 'normal':
            n, mx = len(self.hist), self.hist.maxlen
            pts = []
            for i, v in enumerate(self.hist):
                if v is None:
                    continue
                x = 10 + (W - 20) * (mx - n + i) / (mx - 1)
                y = 72 - 46 * max(0.0, min(1.0, (v - self.lo) / (self.hi - self.lo)))
                pts.append((x, y))
            cr.move_to(pts[0][0], 72)
            for x, y in pts:
                cr.line_to(x, y)
            cr.line_to(pts[-1][0], 72)
            cr.close_path()
            cr.set_source_rgba(*col, 0.10)
            cr.fill()
            for i, (x, y) in enumerate(pts):
                (cr.line_to if i else cr.move_to)(x, y)
            cr.set_source_rgba(*col, 0.35)
            cr.set_line_width(1.5)
            cr.stroke()
        icon = {2: ' ‼', 1: ' !'}.get(self.state, '') if mode == 'normal' else (' ◷' if mode == 'stale' else '')
        self._t(cr, self.label + icon, 12, 'Medium', T.c('muted'), 10, 6, alpha, width=W - 20)
        if mode == 'loading':
            cr.set_source_rgb(*T.c('raised'))
            cr.rectangle(10, 28, 56, 22)
            cr.fill()
            self._t(cr, 'reading…', 12, 'Regular', T.c('muted'), 10, 56)
            return
        vtxt = '—' if self.value is None or mode in ('na', 'disc') else self.fmt.format(self.value)
        big = 28 if len(vtxt) <= 5 else 22
        ink = T.c('muted') if mode in ('na', 'disc', 'stale') or self.value is None else T.c('ink')
        vw, vh = self._t(cr, vtxt, big, 'Bold', ink, 10, 22, alpha)
        if mode == 'normal' and self.value is not None:
            self._t(cr, self.unit, 14, 'Medium', col, 10 + vw + 4, 22 + vh - 20, alpha)
        sub = {'na': 'not available', 'disc': self.reason or 'not connected',
               'stale': self.reason or 'no fresh data'}.get(mode) or (self.reason if self.state and self.reason else self.sub)
        if sub:
            rgb = T.c('warn_tint_fg') if (self.state == 1 and self.reason and mode == 'normal') else T.c('muted')
            self._t(cr, sub, 12, 'Regular', rgb, 10, 56, alpha, width=W - 20)
        if mode in ('na', 'disc'):
            return
        ty = H - 7
        cr.set_line_cap(1)
        cr.set_line_width(4)
        cr.set_source_rgb(*T.c('line'))
        cr.move_to(10, ty)
        cr.line_to(W - 10, ty)
        cr.stroke()
        if self.value is not None:
            f = max(0.0, min(1.0, (self.value - self.lo) / (self.hi - self.lo)))
            cr.set_source_rgba(*col, 0.5 if mode == 'stale' else 1)
            cr.move_to(10, ty)
            cr.line_to(10 + max(0.5, (W - 20) * f), ty)
            cr.stroke()
        for v, mc, _t in self.marks:
            if v is None:
                continue
            f = max(0.0, min(1.0, (v - self.lo) / (self.hi - self.lo)))
            x = 10 + (W - 20) * f
            cr.set_line_width(2)
            cr.set_source_rgb(*T.c(mc) if isinstance(mc, str) else mc)
            cr.move_to(x, ty - 5)
            cr.line_to(x, ty + 5)
            cr.stroke()


LANE_ACTIONS = [('Calibration running', 'Stop', 'explore_stop'), ('helper', 'Start helper', 'start_helper'), ('Hold is paused', 'Open Control', 'go:ctl'),
                ('charger can', 'Open Control', 'go:ctl'), ('memory', 'Open Memory', 'go:mem'),
                ('Swapping', 'Open Memory', 'go:mem'), ('ZenCool', 'Open Control', 'go:ctl'), ('AI', 'Open AI', 'go:ai'),
                ('database', 'Health check', 'win.health'), ('throttle point', 'Open Live', 'go:log'),
                ('throttling', 'Open Live', 'go:log'), ('voltage regulator', 'Open Live', 'go:log')]


class Vitals:
    def __init__(self, win):
        self.win = win
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_start=10, margin_end=10,
                           margin_top=8, margin_bottom=6)
        self.box.add_css_class('zb-rail')
        row = Gtk.Box(spacing=8, homogeneous=True)
        G = {}
        G['w'] = Gauge('w', 'Package', 'W', 0, 115, 'power', '{:.1f}', template='000.0',
                       tooltip='CPU package power. Ticks: sustained (PL1) and burst (PL2) limits in force.')
        G['tc'] = Gauge('tc', 'CPU temp', '°C', 30, 105, fmt='{:.0f}', heat_at=(85, 95),
                        tooltip='CPU temperature as the embedded controller reads it. Red tick: throttle point.')
        G['tb'] = Gauge('tb', 'Board temp', '°C', 25, 85, fmt='{:.0f}', heat_at=(60, 72), tooltip='Motherboard temperature')
        G['vid'] = Gauge('vid', 'Core voltage', 'V', 0.5, 1.5, 'volt', '{:.3f}', template='0.000',
                         tooltip='Highest voltage a core requested, and the estimated current')
        G['peff'] = Gauge('peff', 'P-core clock', 'MHz', 0, 5000, 'clock', '{:.0f}',
                          tooltip='Effective clock of the performance cores: real work, idle time included')
        G['eeff'] = Gauge('eeff', 'E-core clock', 'MHz', 0, 4000, 'clock', '{:.0f}', tooltip='Effective clock of the efficiency cores')
        G['f1'] = Gauge('f1', 'Fan 1', 'rpm', 0, 8000, 'fan', '{:.0f}', tooltip='CPU fan')
        G['f2'] = Gauge('f2', 'Fan 2', 'rpm', 0, 8000, 'fan', '{:.0f}', tooltip='Second fan')
        G['ram'] = Gauge('ram', 'Memory', 'GB', 0, 16, 'mem', '{:.1f}', template='00.0', tooltip='RAM in use, page cache excluded')
        G['zc'] = Gauge('zc', 'ZenCool', '°C', 20, 70, fmt='{:.1f}', heat_at=(45, 60), template='00.0',
                        tooltip='Hottest external probe on the ZenCool controller, and the blower')
        self.g = G
        for k in ('w', 'tc', 'tb', 'vid', 'peff', 'eeff', 'f1', 'f2', 'ram', 'zc'):
            row.append(G[k])
        self.box.append(row)
        lim = Gtk.Box(spacing=6)
        lim.add_css_class('zb-limits')
        self.limbox = lim
        t = Gtk.Label(label='Limited by')
        t.add_css_class('zb-caption')
        lim.append(t)
        self.lim = {}
        self.lim_since = {}
        for n in LIMITS:
            disp, sev, tip = PILL[n]
            b = Gtk.Label(label=disp, tooltip_text=f'{n}: {tip}')
            b.add_css_class('zb-pill')
            b.add_css_class(f'sev-{sev}')
            b.set_width_chars(len(disp) + (5 if n in ('PL1', 'PL2', 'THERMAL', 'EC-PROCHOT', 'VR-HOT') else 0))
            lim.append(b)
            self.lim[n] = b
        self.lim_none = Gtk.Label(label='Not limited')
        self.lim_none.add_css_class('zb-caption')
        lim.append(self.lim_none)
        lim.append(Gtk.Box(hexpand=True))
        at = Gtk.Label(label='Automation')
        at.add_css_class('zb-caption')
        lim.append(at)
        self.auto_box = Gtk.Box(spacing=4)
        lim.append(self.auto_box)
        self.auto_none = Gtk.Label(label='none active')
        self.auto_none.add_css_class('zb-caption')
        self.auto_box.append(self.auto_none)
        self.auto_chips = []
        self.box.append(lim)
        self.lane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.box.append(self.lane)
        self.lane_rows = []
        self.lane_since = {}
        self.lane_lbls = []          # compatibility: label per visible row

    # ---------------- per sample (visible only)
    def update(self, s):
        W = self.win
        G = self.g
        z = s.get('zones') or {}
        mm = z.get('mmio') or {}
        helper = W.helper.ready
        lim = s.get('limits') or {}
        if not helper:
            for k in ('w', 'tc', 'tb', 'vid', 'peff', 'eeff', 'f1', 'f2'):
                G[k].set(None, mode='disc', reason='helper not running')
        else:
            G['w'].set(s.get('w'), f"limits {self._n(mm.get('pl1'))} / {self._n(mm.get('pl2'))} W",
                       [(mm.get('pl1'), 'warn', 'PL1'), (mm.get('pl2'), 'crit', 'PL2')],
                       state=2 if lim.get('EC-PROCHOT') else 1 if s.get('assist') is not None else 0,
                       reason='EC throttle active' if lim.get('EC-PROCHOT') else 'battery assisting' if s.get('assist') is not None else '')
            trip = getattr(W, 'trip_c', None)
            tc = s.get('tc')
            st = None
            if tc is not None:
                st = 2 if trip and tc >= trip - 3 else 1 if tc >= 85 else 0
            G['tc'].set(tc, f"throttles at {trip:.0f} °C" if trip else '', [(trip, 'crit', 'trip')] if trip else [], state=st)
            G['tb'].set(s.get('tb'))
            G['vid'].set(s.get('vcore'), f"≈ {s['amps']:.0f} A" if s.get('amps') else '',
                         state=2 if lim.get('VR-HOT') else 0, reason='VRM hot' if lim.get('VR-HOT') else '')
            G['peff'].set(s.get('peff'), f"active {self._n(s.get('pact'))}" if s.get('pact') else '')
            G['eeff'].set(s.get('eeff'), f"active {self._n(s.get('eact'))}" if s.get('eact') else '')
            pol = getattr(W, 'policy', None)
            fm = {0: 'full', 2: 'auto', 1: 'manual'}
            m1 = 'policy: ' + fm.get(s.get('fan'), '') if pol and pol.active.get('fan1') else fm.get(s.get('fan'), '')
            m2 = s.get('f2mode') or ''
            if pol and pol.active.get('fan2'):
                m2 = 'policy: ' + m2
            stop = s.get('rpm') == 0 and (s.get('tc') or 0) >= 70
            G['f1'].set(s.get('rpm'), m1, state=2 if stop else 0, reason='0 rpm with a hot CPU' if stop else '')
            G['f2'].set(s.get('f2rpm'), m2)
        m = s.get('mem') or {}
        tot = (m.get('used') or 0) + (m.get('avail') or 0)
        if tot:
            G['ram'].hi = round(tot)
        av = m.get('avail')
        G['ram'].set(m.get('used'), f"{av:.1f} GB available" if av is not None else '',
                     state=2 if (av is not None and av < 1.0) else 1 if ((m.get('psi_some') or 0) >= 10 or (tot and av is not None and av < 0.15 * tot)) else 0,
                     reason='under 1 GB available' if av is not None and av < 1.0 else 'memory pressure' if (m.get('psi_some') or 0) >= 10 else '')
        zc = s.get('zc') or {}
        Z = getattr(W, 'zencool', None)
        if not W.settings.get('zencool.enabled'):
            G['zc'].set(None, mode='disc', reason='off in Settings')
        elif zc.get('connected'):
            tz = [x for x in (zc.get('t') or []) if x is not None]
            al = zc.get('alarm') or 0
            crit = bool(al & 0b101) or (tz and max(tz) >= 60)
            G['zc'].set(max(tz) if tz else None, f"blower {self._n(zc.get('rpm'))} rpm · {str(zc.get('mode') or '').lower()}",
                        [(45, 'warn', ''), (60, 'crit', '')],
                        mode='stale' if zc.get('state') == 'stale' else 'normal',
                        state=2 if crit else 1 if (al & 0b10 or (tz and max(tz) >= 45)) else 0,
                        reason='blower stopped' if al & 1 else 'no probe' if al & 4 else 'no rpm signal' if al & 2 else '')
        else:
            G['zc'].set(None, mode='disc', reason=(Z.state_text() if Z else 'not plugged in'))
        # limits row
        now = time.monotonic()
        anyon = False
        self.limbox.remove_css_class('unknown') if helper else self.limbox.add_css_class('unknown')
        for n, b in self.lim.items():
            on = bool(lim.get(n))
            anyon |= on
            if on:
                self.lim_since.setdefault(n, now)
                d = now - self.lim_since[n]
                b.set_text(PILL[n][0] + (f' · {int(d) // 60}:{int(d) % 60:02d}' if d >= 5 else ''))
            else:
                self.lim_since.pop(n, None)
                b.set_text(PILL[n][0])
            (b.add_css_class if on else b.remove_css_class)('on')
        self.lim_none.set_visible(not anyon and bool(lim))
        self.update_auto()
        self.update_lane()

    def update_auto(self):
        W = self.win
        chips = []
        R = getattr(W, 'rules', None)
        if R:
            for r in R.rules:
                st = R.st.get(r['id'])
                if st and st.get('on'):
                    chips.append(('Rule: ' + r['name'], 'ctl'))
        pol = getattr(W, 'policy', None)
        if pol:
            for f in ('fan1', 'fan2'):
                if pol.active.get(f) and pol.state.get(f) == 'full':
                    chips.append((f"{f.replace('fan', 'Fan ')} policy: full", 'ctl'))
        if getattr(W, 'zc_heavy', False):
            chips.append(('ZenCool: heavy work, 100 %', 'ctl'))
        Z = getattr(W, 'zencool', None)
        if Z and Z.sw:
            chips.append((f'ZenCool curve: {Z.sw.last_sent if Z.sw.last_sent is not None else "—"} %', 'ctl'))
        if getattr(W, 'hold_when', None) and W.hold_count:
            chips.append((f'Hold: re-applied {W.hold_when[:5]}', 'ctl'))
        ai = getattr(W, 'ai_auto_chip', None)
        if ai:
            chips.append((ai, 'ai'))
        shown = chips[:2]
        if len(chips) > 2:
            shown.append((f'+{len(chips) - 2}', 'ctl'))
        while len(self.auto_chips) < len(shown):
            b = Gtk.Button()
            b.add_css_class('zb-chip')
            b.connect('clicked', lambda bb: bb.target and W.stack.set_visible_child_name(bb.target) if bb.target in W.pages else None)
            self.auto_box.append(b)
            self.auto_chips.append(b)
        for i, b in enumerate(self.auto_chips):
            if i < len(shown):
                b.set_label(shown[i][0])
                b.target = shown[i][1]
                b.set_visible(True)
            else:
                b.set_visible(False)
        self.auto_none.set_visible(not shown)

    @staticmethod
    def _n(v):
        return '—' if v is None else f'{v:.0f}'

    def warnings(self):
        W = self.win
        out = []
        for lab, sev in ((W.assist, 1), (W.mem_warn, 1), (W.pw_warn, 1)):
            if lab.get_visible() and lab.get_text():
                for line in lab.get_text().split('\n'):
                    if line.strip():
                        out.append((sev, line.strip()))
        if not W.helper.ready:
            out.append((2, "The helper isn't running. Temperatures, fans and limits are unavailable."))
        if getattr(W, 'zb_brain', False) and not any('zenbrain' in t for _, t in out):
            out.append((1, 'zenbrain is setting the power limits. Hold is paused while it runs.'))
        shown = {'assist': W.assist.get_visible(), 'mem_pressure': W.mem_warn.get_visible(),
                 'hold_failing': W.pw_warn.get_visible(), 'helper_lost': not W.helper.ready}
        for a in getattr(W, 'active_alerts', lambda: [])():
            if not shown.get(a['id']) and not any(a['text'] == t for _, t in out):
                out.append((a['severity'], a['text']))
        if getattr(W.store, 'fallback', None):
            out.append((1, 'The database is not writable; this run is kept in memory only.'))
        if getattr(W, 'exploring', False):
            out.append((1, 'Calibration running: limits and fans are controlled by the AI.'))
        extra = getattr(W, 'extra_warnings', None)
        if extra:
            out += extra()
        out.sort(key=lambda x: -x[0])
        return out

    def update_lane(self):
        ws = self.warnings()
        now = time.time()
        keys = {t for _, t in ws}
        for t in list(self.lane_since):
            if t not in keys:
                self.lane_since.pop(t)
        rows = ws[:3]
        more = len(ws) - 3
        if more > 0:
            rows = ws[:3] + [(0, f"{more} more warning{'s' if more > 1 else ''}")]
        while len(self.lane_rows) < len(rows):
            self.lane_rows.append(self._row())
        self.lane_lbls = []
        for i, r in enumerate(self.lane_rows):
            if i < len(rows):
                sev, txt = rows[i]
                r.lbl.set_text(txt)
                r.lbl.set_tooltip_text(txt)
                since = self.lane_since.setdefault(txt, now)
                r.since.set_text('since ' + time.strftime('%H:%M', time.localtime(since)) if not txt.endswith('more warnings')
                                 and not txt.endswith('more warning') else '')
                r.icon.set_from_icon_name({2: 'zb-crit-symbolic', 1: 'zb-warn-symbolic'}.get(sev, 'zb-info-symbolic'))
                for c in ('crit', 'warn', 'info'):
                    r.remove_css_class(c)
                r.add_css_class({2: 'crit', 1: 'warn'}.get(sev, 'info'))
                act = next(((lab, a) for k, lab, a in LANE_ACTIONS if k.lower() in txt.lower()), None)
                if 'more warning' in txt:
                    act = ('Show all', 'bell')
                r.btn.set_visible(bool(act))
                if act:
                    r.btn.set_label(act[0])
                    r.btn.action = act[1]
                r.set_visible(True)
                self.lane_lbls.append(r.lbl)
            else:
                r.set_visible(False)

    def _row(self):
        r = Gtk.Box(spacing=8)
        r.add_css_class('zb-lane-row')
        r.icon = Gtk.Image()
        r.append(r.icon)
        r.lbl = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        r.append(r.lbl)
        r.since = Gtk.Label()
        r.since.add_css_class('zb-since')
        r.append(r.since)
        r.btn = Gtk.Button(valign=Gtk.Align.CENTER)
        r.btn.action = None
        r.btn.connect('clicked', lambda b: self.do(b.action))
        r.append(r.btn)
        self.lane.append(r)
        return r

    def do(self, a):
        W = self.win
        if not a:
            return
        if a == 'explore_stop':
            W.ai_page.calib.stop()
        elif a == 'start_helper':
            W.helper.start()
        elif a.startswith('go:'):
            p = a[3:]
            if p in W.pages:
                W.stack.set_visible_child_name(p)
        elif a == 'bell':
            W.strip.bell.popup()
        elif a.startswith('win.'):
            W.activate_action(a, None)
