"""Graph widgets."""
from collections import deque
from zb.perf import PERF
from zb.ui import HAVE_CAIRO
from gi.repository import Gtk


PANES = [  # key, title, weight, series (key, legend, token, dashed), unit, fixed range or None
    ('temp', 'Temperature', 3, [('tc', 'CPU', 'tc', False), ('tb', 'Board', 'tb', False), ('zt', 'Probe max', 'probe', True)], '°C', (30, 105)),
    ('power', 'Power', 2, [('w', 'Package', 'power', False)], 'W', None),
    ('clocks', 'Clocks', 2, [('pm', 'P', 'clock', False), ('em', 'E', 'clock2', True)], 'MHz', (0, 5000)),
    ('volt', 'Voltage', 1, [('v', 'Core', 'volt', False)], 'V', (0.5, 1.5)),
    ('fans', 'Fans', 1, [('f1', 'Fan 1', 'fan', False), ('f2', 'Fan 2', 'fan2', True), ('zr', 'Blower', 'probe', False)], 'rpm', None),
    ('mem', 'Memory', 1, [('ram', 'Used', 'mem', False)], 'GB', None),
]
PANE_KEYS = [p[0] for p in PANES]
PREC = {'°C': 0, 'W': 1, 'MHz': 0, 'V': 3, 'rpm': 0, 'GB': 1}


class Graph(Gtk.DrawingArea):
    """Live: stacked panes sharing one time axis (Amendment C §C3.3). Data is always kept; drawn only when mapped."""
    N = 300
    CAP = 3600                         # up to 60 min at 1 s
    KEYS = ('w', 'tc', 'tb', 'v', 'pm', 'em', 'f1', 'f2', 'zr', 'zt', 'ram')

    def __init__(self):
        super().__init__(vexpand=True, hexpand=True, content_height=200)
        self.d = {k: deque(maxlen=self.CAP) for k in self.KEYS}
        self.w, self.tc, self.tb, self.v, self.pm = (self.d[k] for k in ('w', 'tc', 'tb', 'v', 'pm'))   # legacy names
        self.view = self.N
        self.show = {'w', 'tc', 'tb', 'vcore', 'p_mhz'}          # legacy (series names); panes decide now
        self.panes = ['temp', 'power', 'clocks', 'volt']
        self.refs = {}                 # trip, pl1, pl2, ram_total
        self.count = 0
        self.events = deque(maxlen=200)   # (count, severity, text)
        self.hover = None
        self.period = 1.0
        if HAVE_CAIRO:
            self.set_draw_func(self.draw)
            mot = Gtk.EventControllerMotion()
            mot.connect('motion', self._motion)
            mot.connect('leave', lambda *_: self._motion(None, None, None))
            self.add_controller(mot)
            self.set_has_tooltip(True)
            self.connect('query-tooltip', self._tooltip)

    def add_event(self, sev, text):
        self.events.append((self.count, sev, text))

    def push(self, w, tc, tb, v=None, pm=None, **kw):
        self.count += 1
        for k, x in (('w', w), ('tc', tc), ('tb', tb), ('v', v), ('pm', pm)):
            self.d[k].append(x)
        for k in ('em', 'f1', 'f2', 'zr', 'zt', 'ram'):
            self.d[k].append(kw.get(k))
        if self.get_mapped():
            PERF['queue_draws'] += 1
            self.queue_draw()

    def save_png(self, path, W=1400, H=640):
        import cairo
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
        cr = cairo.Context(surf)
        self.draw(None, cr, W, H)
        surf.write_to_png(path)

    # ---------------- geometry
    L, R, TOP, AX = 64, 92, 6, 22

    def _span(self):
        return max(60, min(max(2, self.view), len(self.d['w'])))

    def _layout(self, H):
        ps = [p for p in PANES if p[0] in self.panes] or [PANES[0]]
        tot = sum(p[2] for p in ps)
        avail = H - self.TOP - self.AX - 6 * (len(ps) - 1)
        hs = [max(56, avail * p[2] / tot) for p in ps]
        k = avail / sum(hs) if sum(hs) > avail else 1
        out, y = [], self.TOP
        for p, h in zip(ps, hs):
            out.append((p, y, h * k))
            y += h * k + 6
        return out

    def _x(self, i, n, span, pw):
        return self.L + pw * (span - n + i) / (span - 1)

    def _motion(self, c, x, y):
        self.hover = x
        if self.get_mapped():
            self.queue_draw()

    def _index_at(self, x, W):
        span = self._span()
        n = min(span, len(self.d['w']))
        pw = W - self.L - self.R
        if n < 2 or x is None or x < self.L or x > self.L + pw:
            return None
        i = round((x - self.L) / pw * (span - 1)) - (span - n)
        return i if 0 <= i < n else None

    def _tooltip(self, w, x, y, kb, tip):
        W = self.get_width()
        lines = []
        ev = self.event_at(x, W)
        i = self._index_at(x, W)
        if i is not None:
            span = self._span()
            n = min(span, len(self.d['w']))
            ago = (n - 1 - i) * self.period
            lines.append('now' if ago < 1 else f'−{ago:.0f} s' if ago < 120 else f'−{ago / 60:.1f} min')
            for key, title, _w, series, unit, _r in PANES:
                if key not in self.panes:
                    continue
                for k, lab, _t, _d in series:
                    v = list(self.d[k])[-n:][i]
                    if v is not None:
                        lines.append(f"{title} {lab}: {v:.{PREC.get(unit, 1)}f} {unit}")
        if ev:
            lines.append(ev)
        if not lines:
            return False
        tip.set_text('\n'.join(lines))
        return True

    def draw(self, da, cr, W, H, fg=None):
        import gi
        gi.require_version('PangoCairo', '1.0')
        from gi.repository import Pango, PangoCairo
        from zb.ui import tokens as T
        cr.set_source_rgb(*T.c('surface'))
        cr.paint()
        L, R = self.L, self.R
        pw = W - L - R
        span = self._span()
        n_have = len(self.d['w'])

        def text(t, x, y, rgb, a=1.0, right=False, size=8.5, bold=False):
            lay = PangoCairo.create_layout(cr)
            lay.set_font_description(Pango.FontDescription.from_string(f"Inter {'Semi-Bold ' if bold else ''}{size}"))
            lay.set_text(t, -1)
            _i, lg = lay.get_pixel_extents()
            cr.set_source_rgba(*rgb, a)
            cr.move_to(x - (lg.width if right else 0), y - lg.height / 2)
            PangoCairo.show_layout(cr, lay)
            return lg.width
        muted, ink, line_c = T.c('muted'), T.c('ink'), T.c('line')
        hi_i = self._index_at(self.hover, W)
        for (key, title, _wt, series, unit, fixed), y0, h in self._layout(H):
            datas = {k: list(self.d[k])[-span:] for k, *_ in series}
            vals = [v for k in datas for v in datas[k] if v is not None]
            if fixed:
                lo, hi = fixed
            else:
                lo = 0.0
                top = max(vals) if vals else 1.0
                if key == 'power':
                    top = max(top, self.refs.get('pl2') or 0, 20)
                    hi = 20 * int(top * 1.08 / 20 + 0.999)
                elif key == 'fans':
                    hi = max(1000.0, 1000 * int(top * 1.08 / 1000 + 0.999))
                elif key == 'mem':
                    hi = self.refs.get('ram_total') or max(1.0, top * 1.2)
                else:
                    hi = top * 1.1 or 1
            yv = lambda v: y0 + h * (1 - (min(max(v, lo), hi) - lo) / (hi - lo))
            cr.set_source_rgba(*line_c, 1)
            cr.set_line_width(1)
            cr.rectangle(L + 0.5, y0 + 0.5, pw - 1, h - 1)
            cr.stroke()
            text(f"{hi:g} {unit}" if unit != 'MHz' else f"{hi:g}", L - 6, y0 + 7, muted, right=True, size=7.5)
            text(f"{lo:g}", L - 6, y0 + h - 7, muted, right=True, size=7.5)
            # refs
            refs = []
            if key == 'temp' and self.refs.get('trip'):
                refs.append((self.refs['trip'], 'crit', f"throttle {self.refs['trip']:.0f}"))
            if key == 'power':
                for nm in ('pl2', 'pl1'):
                    if self.refs.get(nm):
                        refs.append((self.refs[nm], 'warn' if nm == 'pl1' else 'crit', f"{nm.upper()} {self.refs[nm]:g}"))
            for v, ck, lab in refs:
                if lo < v < hi:
                    cr.set_source_rgba(*T.c(ck), 0.75)
                    cr.set_dash([4, 3])
                    cr.move_to(L, yv(v))
                    cr.line_to(L + pw, yv(v))
                    cr.stroke()
                    cr.set_dash([])
                    text(lab, L + pw + 6, yv(v), T.c(ck), size=7.5)
            # series + legend (on a backing plate so reference lines never strike through the text)
            cr.set_source_rgba(*T.c('surface'), 0.92)
            cr.rectangle(L + 2, y0 + 2, 96 + 74 * len(series), 16)
            cr.fill()
            text(title, L + 8, y0 + 10, T.c('ink2'), bold=True, size=8.5)
            lx = L + 8 + 90
            cur = []
            for k, lab, tok, dashed in series:
                data = datas[k]
                if not any(v is not None for v in data):
                    continue
                rgb = T.c(tok)
                n = len(data)
                pts = [None if v is None else (self._x(i, n, span, pw), yv(v)) for i, v in enumerate(data)]
                if key == 'power':
                    seg = [p for p in pts if p]
                    if len(seg) > 1:
                        cr.move_to(seg[0][0], y0 + h)
                        for p in seg:
                            cr.line_to(*p)
                        cr.line_to(seg[-1][0], y0 + h)
                        cr.close_path()
                        cr.set_source_rgba(*rgb, 0.14)
                        cr.fill()
                cr.set_source_rgba(*rgb, 1)
                cr.set_line_width(2 if not dashed else 1.5)
                cr.set_dash([5, 3] if dashed else [])
                st = False
                for p in pts:
                    if p is None:
                        st = False
                        continue
                    (cr.line_to if st else cr.move_to)(*p)
                    st = True
                cr.stroke()
                cr.set_dash([])
                cr.set_source_rgba(*rgb, 1)
                cr.rectangle(lx, y0 + 9, 10, 2.5 if not dashed else 1.5)
                cr.fill()
                lx += 14 + text(lab, lx + 14, y0 + 10, T.c('ink2'), size=8) + 12
                last = next((v for v in reversed(data) if v is not None), None)
                if hi_i is not None and hi_i < n:
                    last = data[hi_i]
                cur.append((last, rgb))
            # current values at the right edge, one per series
            yy = y0 + 10
            for v, rgb in cur:
                if v is None:
                    continue
                text(f"{v:.{PREC.get(unit, 1)}f}", W - 8, yy, rgb, right=True, bold=True, size=10)
                yy += 15
            text(unit, W - 8, yy, muted, right=True, size=7.5)
        # time axis
        ay = H - self.AX / 2
        per = self.period or 1.0
        for k in range(6):
            x = L + pw * k / 5
            secs = (span - 1) * per * (5 - k) / 5
            lab = 'now' if k == 5 else (f'−{secs / 60:.0f} min' if secs >= 120 else f'−{secs:.0f} s')
            text(lab, x, ay, muted, right=k == 5, size=7.5)
        for c, sev, _t in self.events:
            age = self.count - c
            if age >= span:
                continue
            x = L + pw * (span - 1 - age) / (span - 1)
            cr.set_source_rgba(*T.c('crit' if sev >= 2 else 'warn' if sev == 1 else 'ink2'), 1)
            cr.rectangle(x - 1, H - self.AX - 9, 2, 9)
            cr.fill()
        if hi_i is not None:
            n = min(span, n_have)
            x = self._x(hi_i, n, span, pw)
            cr.set_source_rgba(*ink, 0.5)
            cr.set_line_width(1)
            cr.move_to(x + 0.5, self.TOP)
            cr.line_to(x + 0.5, H - self.AX)
            cr.stroke()
        self._spanv = span

    def event_at(self, x, W):
        L, R = self.L, self.R
        N = self._span()
        best = None
        for c, sev, t in self.events:
            age = self.count - c
            if age >= N:
                continue
            ex = L + (W - L - R) * (N - 1 - age) / (N - 1)
            if abs(ex - x) <= 4:
                best = t
        return best


class MemGraph(Gtk.DrawingArea):
    N = 300

    def __init__(self):
        super().__init__(hexpand=True, content_height=200)
        self.d = deque(maxlen=self.N)
        if HAVE_CAIRO:
            self.set_draw_func(self.draw)

    def push(self, m):
        self.d.append(m)
        if self.get_mapped():
            PERF['queue_draws'] += 1
            self.queue_draw()

    def draw(self, da, cr, W, H):
        L, R, T, B = 44, 44, 10, 22
        pw, ph = W - L - R, H - T - B
        try:
            c = self.get_color()
            fg = (c.red, c.green, c.blue)
        except AttributeError:
            fg = (0.9, 0.9, 0.9)
        tot = next((m['total'] for m in reversed(self.d) if m), 16.0)
        cr.select_font_face('monospace')
        cr.set_font_size(10)
        for i in range(5):
            y = T + ph * i / 4
            cr.set_source_rgba(*fg, 0.10)
            cr.set_line_width(1)
            cr.move_to(L, y)
            cr.line_to(L + pw, y)
            cr.stroke()
            cr.set_source_rgba(0.45, 0.65, 1.0, 0.9)
            cr.move_to(4, y + 4)
            cr.show_text(f'{tot * (4 - i) / 4:.0f}G')
            cr.set_source_rgba(1.0, 0.45, 0.45, 0.9)
            cr.move_to(L + pw + 6, y + 4)
            cr.show_text(f'{100 * (4 - i) / 4:.0f}%')
        cr.set_source_rgba(*fg, 0.6)
        cr.move_to(L, H - 6)
        cr.show_text(f'last {self.N // 60} min  ·  blue = used   grey = page cache (on top)   green = available   '
                     f'purple = swap used   red = pressure % (right axis)')
        n = len(self.d)

        def x(i):
            return L + pw * (self.N - n + i) / (self.N - 1)

        def y(v, hi):
            return T + ph * (1 - min(max(v, 0), hi) / hi)
        # filled used area + cache stacked on top
        for key, rgba in ((lambda m: m['used'] + m['cache'], (0.6, 0.6, 0.6, 0.18)), (lambda m: m['used'], (0.21, 0.52, 0.89, 0.35))):
            pts = [(x(i), y(key(m), tot)) for i, m in enumerate(self.d) if m and m.get('used') is not None]
            if len(pts) > 1:
                cr.move_to(pts[0][0], T + ph)
                for p in pts:
                    cr.line_to(*p)
                cr.line_to(pts[-1][0], T + ph)
                cr.close_path()
                cr.set_source_rgba(*rgba)
                cr.fill()

        def line(k, hi, rgb, wdt):
            cr.set_source_rgba(*rgb, 0.95)
            cr.set_line_width(wdt)
            started = False
            for i, m in enumerate(self.d):
                v = m.get(k) if m else None
                if v is None:
                    started = False
                    continue
                (cr.line_to if started else cr.move_to)(x(i), y(v, hi))
                started = True
            cr.stroke()
        line('used', tot, (0.35, 0.62, 1.0), 2)
        line('avail', tot, (0.35, 0.85, 0.45), 1.5)
        line('swap_used', tot, (0.75, 0.45, 0.95), 1.5)
        line('psi_some', 100, (1.0, 0.33, 0.33), 1.5)
