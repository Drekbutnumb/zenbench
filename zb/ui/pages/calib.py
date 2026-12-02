"""Calibration card (Amendment D §D7) on the AI page, plus the load runner it drives. The helper decides every
setting; this card only shows the run and starts/stops the built-in load when the helper asks for it."""
import time
from gi.repository import Gtk, Adw, GLib
from zb.ui import tokens as T, fmt

KIND = {'burst': 'Burst', 'ramp': 'Ramp', 'sustain': 'Steady'}
WALL = {'sus_auto': 'Steady limit', 'sus_full': 'Steady limit, fans full', 'sus_blower': 'Steady limit, blower',
        'charger': 'Charger limit (battery starts helping)', 'thermal_auto': 'Cooling limit', 'ec': 'EC hard limit',
        'ec_soft': 'Backed off (battery draw)', 'vrm': 'Power stage limit'}


class CinebenchLoad:
    """Cinebench R23 multi-core as the calibration load (closest to real heavy work). It runs as one long test and
    is stopped between tests. Its own score only appears per finished pass, so the per-second score the AI uses
    is the delivered all-core throughput (active clocks x cores), and real pass scores are kept alongside."""
    def __init__(self, win):
        self.win = win
        self.p = None
        self.passes = []
        self.work = []
        self.error = None

    def available(self):
        import os, shutil
        c = self.win.cfg
        exe = os.path.join(c['cinebench_dir'], c['cinebench_exe'])
        return os.path.exists(exe) and bool(shutil.which(c['wine']) or os.path.exists(c['wine']))

    def start(self, secs):
        import subprocess, threading
        from zb.core.benchdefs import bench_def
        self.stop()
        b = bench_def('cb10', self.win.cfg, secs)
        cmd = b['cmd'].replace('g_CinebenchMinimumTestDuration=600', f'g_CinebenchMinimumTestDuration={int(secs)}')
        try:
            self.p = subprocess.Popen(['bash', '-c', cmd], cwd=b['cwd'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      stdin=subprocess.DEVNULL, start_new_session=True, text=True, errors='replace')
        except OSError as e:
            self.error = str(e)
            self.p = None
            return False
        p = self.p

        def read():
            import re
            for line in p.stdout:
                m = re.match(r'\s*CB\s+([\d.]+)', line)
                if m:
                    v = float(m.group(1))
                    GLib.idle_add(lambda v=v: (self.passes.append(v), False)[1])
        threading.Thread(target=read, daemon=True).start()
        return True

    def running(self):
        return self.p is not None and self.p.poll() is None

    def feed(self, s):
        """per-second throughput from EFFECTIVE clocks: 6 P-cores + 8 E-cores (E ~ 0.6 of a P-core at equal clock)"""
        pm = s.get('peff') or s.get('p_mhz')            # effective clocks (APERF/MPERF) first: real work done
        em = s.get('eeff') or s.get('e_mhz')
        if pm:
            self.work.append((6 * pm + 0.6 * 8 * (em or 0)) / 100.0)
            self.work = self.work[-5:]

    def stop(self):
        import os, signal
        p, self.p = self.p, None
        if p and p.poll() is None:
            try:
                os.killpg(p.pid, signal.SIGTERM)
                GLib.timeout_add(2500, lambda: (self._kill(p), False)[1])
            except OSError:
                pass

    def _kill(self, p):
        import os, signal
        if p.poll() is None:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                pass


class Chart(Gtk.DrawingArea):
    """score against watts: bursts ○, steady ●, walls as dashed lines, knee ★"""
    def __init__(self):
        super().__init__(hexpand=True, content_height=190)
        self.x = {}
        self.set_draw_func(self.draw)

    def set(self, x):
        self.x = x or {}
        if self.get_mapped():
            self.queue_draw()

    def draw(self, da, cr, W, H):
        cr.set_source_rgb(*T.c('surface'))
        cr.paint()
        pts = [p for p in (self.x.get('points') or []) if p.get('s')]
        L, R_, top, bot = 40, 12, 10, 22
        cr.set_font_size(11)
        if not pts:
            cr.set_source_rgb(*T.c('muted'))
            cr.move_to(L, H / 2)
            cr.show_text('Results appear here as each test finishes.')
            return
        walls = self.x.get('walls') or {}
        ws = [p['w'] for p in pts] + [v.get('bad') for v in walls.values() if v.get('bad')]
        wlo, whi = min(ws) - 5, max(ws) + 5
        smax = max(p['s'] for p in pts) * 1.1
        x = lambda w: L + (W - L - R_) * (w - wlo) / max(1e-9, whi - wlo)
        y = lambda s: top + (H - top - bot) * (1 - s / max(1e-9, smax))
        for k, v in walls.items():
            w = v.get('bad')
            if not w or k.startswith('sus_') or k == 'thermal_auto':
                continue
            cr.set_source_rgba(*T.c('crit' if k in ('ec', 'vrm') else 'warn'), 0.8)
            cr.set_dash([4, 3])
            cr.move_to(x(w), top)
            cr.line_to(x(w), H - bot)
            cr.stroke()
            cr.set_dash([])
            cr.move_to(x(w) + 3, top + 10)
            cr.show_text({'ec': 'EC', 'charger': 'Charger', 'vrm': 'VRM', 'ec_soft': 'battery'}.get(k, k))
        for p in pts:
            cr.set_source_rgb(*T.c('power' if p['k'] == 'b' else 'tc'))
            cr.arc(x(p['w']), y(p['s']), 4, 0, 6.3)
            (cr.fill if p['k'] == 's' and p.get('ok', True) else cr.stroke)()
        k = self.x.get('knee')
        if k:
            kp = [p for p in pts if p['k'] == 'b' and p['w'] == k]
            if kp:
                cr.set_source_rgb(*T.c('accent'))
                cr.move_to(x(k) + 7, y(kp[0]['s']) - 6)
                cr.show_text('★ best burst')
        cr.set_source_rgb(*T.c('muted'))
        for w in sorted({p['w'] for p in pts}):
            cr.move_to(x(w) - 9, H - 6)
            cr.show_text(f'{w:g}')
        cr.move_to(W - R_ - 70, H - 6)
        cr.show_text('watts')
        cr.move_to(4, top + 8)
        cr.show_text('score')


class CalibCard:
    def __init__(self, page):
        self.page = page
        self.win = page.win
        self.load = None
        self.last = None
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.add_css_class('zb-card')
        self.stack = Gtk.Stack(vhomogeneous=False, hhomogeneous=False)
        # idle
        idle = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        idle.append(Gtk.Label(label='Calibrate this laptop', xalign=0, css_classes=['zb-heading']))
        idle.append(Gtk.Label(label='The AI runs its own tests to find how much power your cooling and charger can really '
                                    'hold. It will be loud and hot, and the battery will help at times. It stops before '
                                    'the laptop protects itself.', xalign=0, wrap=True, css_classes=['zb-ink2']))
        row = Gtk.Box(spacing=10)
        self.depth = {}
        seg = Gtk.Box(css_classes=['zb-seg'], homogeneous=True)
        first = None
        for k, lab in (('quick', 'Quick (45 min)'), ('full', 'Full (up to 3 h)')):
            b = Gtk.ToggleButton(label=lab, active=k == 'quick')
            if first:
                b.set_group(first)
            first = first or b
            seg.append(b)
            self.depth[k] = b
        row.append(seg)
        row.append(Gtk.Box(hexpand=True))
        row2 = Gtk.Box(spacing=10)
        self.c115 = Gtk.CheckButton(label='Test up to 115 W')
        self.cfans = Gtk.CheckButton(label='Test fans on full', active=True)
        self.cblow = Gtk.CheckButton(label='Test the blower')
        for c in (self.c115, self.cfans, self.cblow):
            row2.append(c)
        self.start_btn = Gtk.Button(label='Start calibration')
        self.start_btn.add_css_class('suggested-action')
        self.start_btn.connect('clicked', lambda *_: self.start())
        row.append(self.start_btn)
        idle.append(row)
        idle.append(row2)
        self.idle_msg = Gtk.Label(xalign=0, wrap=True, css_classes=['zb-caption'])
        idle.append(self.idle_msg)
        self.stack.add_named(idle, 'idle')
        # running / done / stopped share one layout
        run = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        hdr = Gtk.Box(spacing=10)
        self.title = Gtk.Label(xalign=0, hexpand=True, css_classes=['zb-heading'])
        hdr.append(self.title)
        self.skip_btn = Gtk.Button(label='Skip this test')
        self.skip_btn.connect('clicked', lambda *_: self.win.helper.request('explore_skip', lambda m: None))
        self.stop_btn = Gtk.Button(label='Stop')
        self.stop_btn.add_css_class('destructive-action')
        self.stop_btn.connect('clicked', lambda *_: self.stop())
        self.resume_btn = Gtk.Button(label='Resume')
        self.resume_btn.add_css_class('suggested-action')
        self.resume_btn.connect('clicked', lambda *_: self.resume())
        self.again_btn = Gtk.Button(label='Run again')
        self.again_btn.connect('clicked', lambda *_: self.stack.set_visible_child_name('idle'))
        for b in (self.skip_btn, self.stop_btn, self.resume_btn, self.again_btn):
            hdr.append(b)
        run.append(hdr)
        self.now = Gtk.Label(xalign=0, wrap=True, css_classes=['zb-strong'])
        run.append(self.now)
        self.why = Gtk.Label(xalign=0, wrap=True, css_classes=['zb-ink2'])
        run.append(self.why)
        pr = Gtk.Box(spacing=10)
        self.bar = Gtk.ProgressBar(hexpand=True, valign=Gtk.Align.CENTER)
        pr.append(self.bar)
        self.eta = Gtk.Label(css_classes=['zb-caption'])
        pr.append(self.eta)
        run.append(pr)
        body = Gtk.Box(spacing=12)
        self.chart = Chart()
        body.append(self.chart)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        right.set_size_request(250, -1)
        right.append(Gtk.Label(label='Learned so far', xalign=0, css_classes=['zb-label']))
        self.learned = Gtk.Grid(column_spacing=12, row_spacing=3)
        right.append(self.learned)
        right.append(Gtk.Label(label='Last events', xalign=0, css_classes=['zb-label'], margin_top=6))
        self.events = Gtk.Label(xalign=0, yalign=0, wrap=True, css_classes=['zb-caption'])
        right.append(self.events)
        body.append(right)
        run.append(body)
        self.stack.add_named(run, 'run')
        box.append(self.stack)
        self.widget = box
        self.sig = None

    # ------------------------------------------------------------ actions
    def start(self):
        W = self.win
        zc = getattr(W, 'zencool', None)
        kw = {'depth': 'full' if self.depth['full'].get_active() else 'quick', 'ceiling': 115 if self.c115.get_active() else 100,
              'fans': self.cfans.get_active(), 'blower': self.cblow.get_active() and bool(zc and zc.connected)}
        if W.bench:
            self.idle_msg.set_text('Not started: a benchmark is running.')
            return

        def done(m):
            if m and m.get('ok'):
                W.ai_mode = W.ai_mode if W.ai_mode != 'manual' else 'advise'
                self.update(m.get('explore'))
                W.wake_sample()
            else:
                self.idle_msg.set_text('Not started: ' + ((m or {}).get('error') or "the helper isn't running") + '.')
        W.helper.request('explore_start', done, **kw)

    def stop(self):
        self.win.helper.request('explore_stop', lambda m: self.update((m or {}).get('explore')))

    def resume(self):
        def done(m):
            if m and m.get('ok'):
                self.update(m.get('explore'))
            else:
                self.why.set_text('Not resumed: ' + ((m or {}).get('error') or "the helper isn't running") + '.')
        self.win.helper.request('explore_resume', done)

    # ------------------------------------------------------------ every sample (from window, cheap)
    def tick(self, x):
        """called on every sample with ai.explore (or None): drives the load and reports the score"""
        W = self.win
        want = bool(x and x.get('want_load'))
        if want:
            if self.load is None:
                cb = CinebenchLoad(W)
                if cb.available():
                    self.load = cb
                else:
                    from zb.ui.pages.lab import LoadRunner
                    self.load = LoadRunner()
                    W.toast('Cinebench R23 not found: calibrating with the built-in load instead.')
            if not self.load.running():
                self.load.start(3 * 3600)
            if isinstance(self.load, CinebenchLoad):
                self.load.feed(W.last or {})
            if self.load.work:
                W.helper.request('explore_report', lambda m: None, score=float(self.load.work[-1]))
        elif self.load and self.load.running():
            self.load.stop()

    def running(self, x):
        return bool(x and x.get('state') in ('soak', 'test', 'recharge'))

    def update(self, x):
        self.last = x
        if not x:
            self.stack.set_visible_child_name('idle')
            return
        st = x.get('state')
        self.stack.set_visible_child_name('run')
        run = self.running(x)
        for b, vis in ((self.skip_btn, st == 'test'), (self.stop_btn, run), (self.resume_btn, st == 'stopped'),
                       (self.again_btn, st in ('done', 'stopped'))):
            b.set_visible(vis)
        e = x.get('exp') or {}
        if st == 'test':
            w = e.get('pl2') if e.get('kind') != 'sustain' else e.get('pl1')
            fans = {'full': ' · fans full', 'blower': ' · blower'}.get(e.get('fans'), '')
            dur = 75 if e.get('kind') != 'sustain' else 600
            self.now.set_text(f"{KIND.get(e.get('kind'), '')} {w:g} W{fans} · {fmt.duration(x.get('rel'))}"
                              + (f' of {fmt.duration(dur)}' if e.get('kind') != 'sustain' else ' (until steady)'))
            self.why.set_text('Why: ' + (x.get('why') or ''))
        elif st == 'soak':
            self.now.set_text('Cooling down')
            self.why.set_text((x.get('why') or '').capitalize())
        elif st == 'recharge':
            self.now.set_text('Letting the battery recharge')
            self.why.set_text('Tests continue at 55 %.')
        elif st == 'done':
            self.now.set_text('')
            self.why.set_text('')
        else:
            self.now.set_text(f"Stopped: {x.get('stopped_why') or 'stopped'}. Your script is back.")
            self.why.set_text('Resume continues from where it stopped.')
        n = x.get('n_done') or 0
        if st == 'done':
            self.title.set_text(f"Calibration finished · {n} tests · {fmt.duration(x.get('elapsed'))}")
        elif run:
            self.title.set_text(f"Calibrating · test {n + 1}")
        else:
            self.title.set_text('Calibration stopped')
        self.bar.set_fraction(x.get('pct') or 0)
        self.bar.set_visible(run)
        self.eta.set_text(f"about {fmt.duration(x.get('eta_s'))} left" if run and x.get('eta_s') else '')
        self.chart.set(x)
        sig = (repr(x.get('walls')), x.get('knee'), repr(x.get('best')), n, st)
        if sig != self.sig:
            self.sig = sig
            self.fill_learned(x)
        ev = [f"{e_['text']}" for e_ in (x.get('events') or [])[::-1][:6]]
        if isinstance(self.load, CinebenchLoad) and self.load.passes:
            ev.insert(0, 'Cinebench passes: ' + ', '.join(f'{v:.0f}' for v in self.load.passes[-4:]))
        self.events.set_text('\n'.join(ev))

    def fill_learned(self, x):
        g = self.learned
        while (c := g.get_first_child()) is not None:
            g.remove(c)
        rows = []
        res = x.get('results') or {}
        if x.get('knee'):
            rows.append(('Best burst', f"{x['knee']:g} W"))
        b = (x.get('best') or {}).get('sustain') or res.get('best_sustain')
        if b:
            rows.append(('Best steady', f"{b:g} W" + (f" at {res['best_sustain_T']:.0f} °C" if res.get('best_sustain_T') else '')))
        for k, v in (x.get('walls') or {}).items():
            if k in WALL and v.get('bad') is not None:
                ok = v.get('ok')
                rows.append((WALL[k], f"{ok:g}–{v['bad']:g} W" if ok is not None and k not in ('ec',) else f"{v['bad']:g} W"))
        for k, lab in (('full_worth_w', 'Fans full are worth'), ('blower_worth_w', 'The blower is worth')):
            if res.get(k) is not None:
                rows.append((lab, f"{res[k]:+g} W"))
        if res.get('best_tau'):
            rows.append(('Best burst window', f"{res['best_tau']} s"))
        if not rows:
            rows = [('Nothing yet', '')]
        for i, (a, v) in enumerate(rows):
            g.attach(Gtk.Label(label=a, xalign=0, css_classes=['zb-ink2']), 0, i, 1, 1)
            g.attach(Gtk.Label(label=v, xalign=1, hexpand=True, css_classes=['zb-num', 'zb-strong']), 1, i, 1, 1)
        if x.get('state') == 'done' and res.get('profiles'):
            i = len(rows)
            g.attach(Gtk.Label(label='Profiles appear under Job profiles; allow them there for AI auto.', xalign=0,
                               wrap=True, css_classes=['zb-caption'], margin_top=6), 0, i, 2, 1)
