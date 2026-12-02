"""AI page (`ai`), Amendment C §C3.10 / Amendment B §1.9b. Built on first show; updated only while visible."""
import time, math, copy, threading
from collections import deque
from zb.ui import HAVE_CAIRO  # noqa: F401
import gi
gi.require_version('PangoCairo', '1.0')
from gi.repository import Gtk, Adw, GLib, Pango
from zb.ui import tokens as T, fmt
from zb.core.ai import explain
from zb.core.ai.profile import synthesize, label as plabel

CLS = [('sustained_multi', 'Steady, all cores'), ('sustained_few', 'Steady, few cores'), ('bursty', 'Bursts: builds and dev work')]
CLS_LABEL = dict(CLS, idle='Idle', light='Light use')
MODES = [('manual', 'Manual'), ('advise', 'AI recommends'), ('ai', 'AI auto')]
STATE_TEXT = {'off': 'Off', 'observing': 'Observing', 'auto_script': 'Auto · your script', 'auto_profile': 'Auto · profile active',
              'standby_battery': 'Standby (battery)', 'paused': 'Paused', 'failsafe': 'Stopped', 'contested': 'Stopped (contested)',
              'unavailable': 'Unavailable', 'exploring': 'Calibrating'}
EST = [('thermal_sus', 'Thermal (sustained)'), ('thermal_burst', 'Thermal (20 s burst)'), ('charger', 'Charger'), ('ec', 'EC throttle'),
       ('vrhot', 'VRM hot'), ('proven_sus', 'Proven sustained'), ('proven_burst', 'Proven burst')]


class AiGraph(Gtk.DrawingArea):
    def __init__(self):
        super().__init__(hexpand=True, vexpand=True, content_height=150)
        self.hist = deque(maxlen=180)       # (t, T, P, pl1, pl2)
        self.st = None
        self.set_draw_func(self.draw)

    def push(self, st, pl1, pl2):
        if st and st.get('T') is not None:
            self.hist.append((time.monotonic(), st['T'], st.get('P'), pl1, pl2))
        self.st = st
        if self.get_mapped():
            self.queue_draw()

    def draw(self, da, cr, W, H):
        cr.set_source_rgb(*T.c('surface'))
        cr.paint()
        L, R_, top = 40, 12, 8
        pw = W - L - R_
        th = H - 100
        now = time.monotonic()
        x = lambda t: L + pw * (t + 120) / 150
        lo, hi = 30.0, 105.0
        y = lambda v: top + th * (1 - (v - lo) / (hi - lo))
        cr.set_font_size(11)
        for v in (40, 60, 80, 100):
            cr.set_source_rgb(*T.c('line'))
            cr.set_line_width(1)
            cr.move_to(L, y(v)); cr.line_to(W - R_, y(v)); cr.stroke()
            cr.set_source_rgb(*T.c('muted'))
            cr.move_to(4, y(v) + 4); cr.show_text(f'{v} °C')
        st = self.st or {}
        for key, colk, lab in (('trip', 'crit', 'throttle'), ('tgt', 'warn', 'target')):
            v = st.get(key)
            if v:
                cr.set_source_rgba(*T.c(colk), 0.7)
                cr.set_dash([4, 3]); cr.move_to(L, y(v)); cr.line_to(W - R_, y(v)); cr.stroke(); cr.set_dash([])
                cr.move_to(W - R_ - 90, y(v) - 3); cr.show_text(f'{lab} {v:.0f}')
        nx = x(0)
        cr.set_source_rgb(*T.c('ink2')); cr.move_to(nx, top); cr.line_to(nx, top + th); cr.stroke()
        pts = [(x(t - now), y(Tv)) for t, Tv, *_ in self.hist if t - now >= -120]
        if len(pts) > 1:
            cr.set_source_rgb(*T.c('tc')); cr.set_line_width(2)
            for i, p in enumerate(pts):
                (cr.line_to if i else cr.move_to)(*p)
            cr.stroke()
        fc = st.get('fc') or []
        sig = st.get('sig') or [2, 3]
        if fc and self.hist:
            T0 = self.hist[-1][1]
            band = []
            for h, v in [(0, T0)] + [tuple(p) for p in fc]:
                s = 0 if h == 0 else 2 * (sig[0] if h <= 5 else sig[1])
                band.append((h, v, s))
            cr.set_source_rgba(*T.c('tc'), 0.16)
            for i, (h, v, s) in enumerate(band):
                (cr.line_to if i else cr.move_to)(x(h), y(v + s))
            for h, v, s in reversed(band):
                cr.line_to(x(h), y(v - s))
            cr.close_path(); cr.fill()
            cr.set_source_rgb(*T.c('tc')); cr.set_dash([6, 3]); cr.set_line_width(2)
            for i, (h, v, s) in enumerate(band):
                (cr.line_to if i else cr.move_to)(x(h), y(v))
            cr.stroke(); cr.set_dash([])
        # power pane
        py0 = top + th + 14
        ph = H - py0 - 18
        pmax = 120.0
        yp = lambda v: py0 + ph * (1 - min(v, pmax) / pmax)
        cr.set_source_rgb(*T.c('muted')); cr.move_to(4, py0 + 10); cr.show_text('W')
        pp = [(x(t - now), yp(P or 0)) for t, _T, P, *_ in self.hist if t - now >= -120]
        if len(pp) > 1:
            cr.move_to(pp[0][0], py0 + ph)
            for p in pp:
                cr.line_to(*p)
            cr.line_to(pp[-1][0], py0 + ph); cr.close_path()
            cr.set_source_rgba(*T.c('power'), 0.25); cr.fill()
        for idx, colk in ((3, 'warn'), (4, 'crit')):
            q = [(x(h[0] - now), yp(h[idx])) for h in self.hist if h[idx] and h[0] - now >= -120]
            if len(q) > 1:
                cr.set_source_rgba(*T.c(colk), 0.8); cr.set_line_width(1)
                for i, p in enumerate(q):
                    (cr.line_to if i else cr.move_to)(*p)
                cr.stroke()
        cr.set_source_rgb(*T.c('muted'))
        for t, lab in ((-120, '−120 s'), (-60, '−60 s'), (0, 'now'), (30, '+30 s')):
            cr.move_to(x(t) - 12, H - 4); cr.show_text(lab)


class AiPage:
    def __init__(self, win):
        self.win = win
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=12, margin_bottom=12, margin_start=12,
                       margin_end=12)
        top = Gtk.Box(spacing=8)
        self.mode_seg = Gtk.Box(spacing=0, homogeneous=True)
        self.mode_seg.add_css_class('zb-seg')
        self.mode_btns = {}
        first = None
        for k, lab in MODES:
            b = Gtk.ToggleButton(label=lab)
            if first:
                b.set_group(first)
            else:
                first = b
            b.connect('toggled', lambda bb, k=k: bb.get_active() and not self._sync and self.set_mode(k))
            self.mode_seg.append(b)
            self.mode_btns[k] = b
        self._sync = False
        top.append(self.mode_seg)
        self.state = Gtk.Label(label='')
        self.state.add_css_class('zb-chip')
        top.append(self.state)
        top.append(Gtk.Box(hexpand=True))
        self.pause_btn = Gtk.Button(label='Pause')
        self.pause_btn.connect('clicked', lambda *_: self.toggle_pause())
        top.append(self.pause_btn)
        lb = self.learn_btn = Gtk.Button(label='Learn now…')
        lb.connect('clicked', lambda *_: self.learn_dialog())
        top.append(lb)
        menu = Gtk.MenuButton(icon_name='zb-more-symbolic', tooltip_text='More')
        pm = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
        rb = Gtk.Button(label='Reset learning…')
        rb.add_css_class('flat')
        rb.connect('clicked', lambda *_: self.reset())
        pm.append(rb)
        pop = Gtk.Popover()
        pop.set_child(pm)
        menu.set_popover(pop)
        top.append(menu)
        root.append(top)
        self.stack = Gtk.Stack(vexpand=True)
        # manual: empty state
        e = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        e.add_css_class('zb-empty')
        im = Gtk.Image.new_from_icon_name('zb-ai-symbolic')
        im.set_pixel_size(32)
        e.append(im)
        h = Gtk.Label(label='AI is off')
        h.add_css_class('zb-title')
        e.append(h)
        for t in ('AI recommends watches how the laptop heats up and what kind of work you do, and suggests the best proven '
                  'power and fan profile for it. It changes nothing by itself.',
                  'AI auto (optional) switches profiles for you, never below your script, never at idle, at most once per 10 min, '
                  'and goes back to your script when unsure.'):
            l = Gtk.Label(label=t, wrap=True, max_width_chars=60, justify=Gtk.Justification.CENTER)
            l.add_css_class('zb-ink2')
            e.append(l)
        b = Gtk.Button(label='Turn on AI recommends', halign=Gtk.Align.CENTER)
        b.add_css_class('suggested-action')
        b.connect('clicked', lambda *_: self.set_mode('advise'))
        e.append(b)
        self.stack.add_named(e, 'off')
        # on
        on = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        now = Gtk.Grid(column_spacing=16, row_spacing=6)
        now.add_css_class('zb-card')
        self.now = {}
        for i, (k, lab) in enumerate((('job', "You're doing"), ('run', 'Running'), ('best', 'Best known'), ('next', 'Next'))):
            l = Gtk.Label(label=lab, xalign=0)
            l.add_css_class('zb-caption')
            now.attach(l, 0, i, 1, 1)
            v = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
            v.add_css_class('zb-strong' if k in ('job', 'best') else 'zb-body')
            now.attach(v, 1, i, 1, 1)
            self.now[k] = v
        self.apply_btn = Gtk.Button(label='Apply')
        self.apply_btn.add_css_class('suggested-action')
        self.apply_btn.connect('clicked', lambda *_: self.apply_best())
        self.scene_btn = Gtk.Button(label='Save as scene…')
        self.scene_btn.connect('clicked', lambda *_: self.save_scene())
        bb = Gtk.Box(spacing=6)
        bb.append(self.apply_btn)
        bb.append(self.scene_btn)
        now.attach(bb, 2, 2, 1, 1)
        self.back_btn = Gtk.Button(label='Back to my script')
        self.back_btn.connect('clicked', lambda *_: self.win.set_profile('script', 'button'))
        now.attach(self.back_btn, 2, 1, 1, 1)
        from zb.ui.pages.calib import CalibCard
        self.calib = CalibCard(self)
        on.append(self.calib.widget)
        on.append(now)
        mid = Gtk.Box(spacing=8, vexpand=True)
        g = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True)
        g.add_css_class('zb-card')
        t = Gtk.Label(label='Forecast', xalign=0)
        t.add_css_class('zb-heading')
        g.append(t)
        self.graph = AiGraph()
        g.append(self.graph)
        mid.append(g)
        m = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        m.add_css_class('zb-card')
        m.set_size_request(280, -1)
        t = Gtk.Label(label='Model', xalign=0)
        t.add_css_class('zb-heading')
        m.append(t)
        self.conf_bar = Gtk.LevelBar(min_value=0, max_value=1)
        m.append(self.conf_bar)
        self.model_lbl = Gtk.Label(xalign=0, yalign=0, wrap=True)
        m.append(self.model_lbl)
        mid.append(m)
        lim = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        lim.add_css_class('zb-card')
        lim.set_size_request(260, -1)
        t = Gtk.Label(label='What limits you', xalign=0)
        t.add_css_class('zb-heading')
        lim.append(t)
        self.ladder = Gtk.Grid(column_spacing=12, row_spacing=4)
        lim.append(self.ladder)
        self.ladder_note = Gtk.Label(xalign=0, wrap=True)
        self.ladder_note.add_css_class('zb-caption')
        lim.append(self.ladder_note)
        mid.append(lim)
        on.append(mid)
        bot = Gtk.Box(spacing=8)
        pc = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True)
        pc.add_css_class('zb-card')
        t = Gtk.Label(label='Job profiles', xalign=0)
        t.add_css_class('zb-heading')
        pc.append(t)
        self.prof_grid = Gtk.Grid(column_spacing=14, row_spacing=6)
        pc.append(self.prof_grid)
        pc.append(Gtk.Label(label='Profiles use only watts this laptop has already held cleanly. "Allow in AI auto" means you '
                                  'trust it; AI auto never uses a profile you have not allowed.', xalign=0, wrap=True,
                            css_classes=['zb-caption']))
        bot.append(pc)
        tl = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        tl.add_css_class('zb-card')
        tl.set_size_request(320, -1)
        t = Gtk.Label(label='Timeline', xalign=0)
        t.add_css_class('zb-heading')
        tl.append(t)
        self.timeline = Gtk.Label(xalign=0, yalign=0, wrap=True)
        self.timeline.add_css_class('zb-caption')
        tl.append(self.timeline)
        bot.append(tl)
        on.append(bot)
        self.stack.add_named(on, 'on')
        root.append(self.stack)
        sw = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        sw.set_child(root)
        self.widget = sw
        self.synth = {}
        self.synth_t = 0
        self.prof_rows = None
        self.refresh_mode()

    # ---------------- mode
    def refresh_mode(self):
        W = self.win
        mode = getattr(W, 'ai_mode', 'manual')
        self._sync = True
        self.mode_btns[mode].set_active(True)
        self._sync = False
        self.stack.set_visible_child_name('off' if mode == 'manual' else 'on')
        self.pause_btn.set_visible(mode == 'ai')
        self.state.set_visible(mode != 'manual')
        self.learn_btn.set_visible(mode != 'manual')

    def set_mode(self, mode):
        W = self.win
        if mode == 'ai':
            d = Adw.AlertDialog(heading='Let the AI switch profiles?',
                                body='It applies only profiles you allowed, never below your script, and returns to your script '
                                     'when unsure. You can take back control at any time (F8).')
            d.add_response('cancel', 'Cancel')
            d.add_response('ok', 'Turn on AI auto')
            d.set_default_response('cancel')
            d.set_close_response('cancel')
            d.connect('response', lambda _d, r: self._send_mode('ai') if r == 'ok' else self.refresh_mode())
            d.present(W)
            return
        self._send_mode(mode)

    def _send_mode(self, mode):
        W = self.win
        kw = {'mode': mode}
        if mode == 'ai':
            kw['profiles'] = self.allowed_profiles()
            kw['owns'] = ['fans']

        def done(m):
            if m and m.get('ok'):
                W.ai_mode = (m.get('config') or {}).get('mode', mode)
                W.toast({'manual': 'AI is off', 'advise': 'AI recommends is on', 'ai': 'AI auto is on'}[W.ai_mode])
            else:
                W.toast('Not applied: ' + ((m or {}).get('error') or 'the helper isn\'t running').replace('refused: ', ''))
            if m and m.get('power'):
                W.power = m['power']
            self.refresh_mode()
            W.wake_sample()
        W.helper.request('brain_set', done, **kw)

    def toggle_pause(self):
        W = self.win
        on = not getattr(self, 'paused', False)
        W.helper.request('brain_pause', lambda m: (setattr(self, 'paused', on), self.pause_btn.set_label('Resume' if on else 'Pause')),
                         on=on, reason='user')

    def back_to_script(self):
        self.win.set_profile('script', 'button')

    def reset(self):
        W = self.win
        d = Adw.AlertDialog(heading='Forget what the AI learned?', body='Models, proven watts and profiles are cleared. Backups are kept.')
        d.add_response('cancel', 'Cancel')
        d.add_response('ok', 'Reset learning')
        d.set_response_appearance('ok', Adw.ResponseAppearance.DESTRUCTIVE)
        d.set_close_response('cancel')
        d.connect('response', lambda _d, r: r == 'ok' and W.helper.request('brain_reset', lambda m: W.toast('Learning reset'), what=['all']))
        d.present(W)

    def learn_dialog(self):
        W = self.win
        d = Adw.AlertDialog(heading='Learn now',
                            body='Runs a steady all-core load for the chosen time while the AI watches. With the charger in, '
                                 'this proves how much power the cooling can hold under your current limits. '
                                 'The laptop will be loud and hot. You can stop it at any time from Benchmarks (Cancel).')
        sg = Gtk.DropDown.new_from_strings(['10 min', '20 min', '30 min'])
        sg.set_selected(1)
        d.set_extra_child(sg)
        d.add_response('cancel', 'Cancel')
        d.add_response('start', 'Start')
        d.set_response_appearance('start', Adw.ResponseAppearance.SUGGESTED)
        d.set_close_response('cancel')
        d.connect('response', lambda _d, r: r == 'start' and W.run_learn((10, 20, 30)[sg.get_selected()]))
        d.present(W)

    # ---------------- profiles
    def allowed(self):
        return self.win.settings.get('ai.allowed') or {}

    def allowed_profiles(self):
        out = {}
        for c, p in self.allowed().items():
            if p and p.get('main'):
                out[c] = {'id': p.get('id') or c, 'validated': True, 'main': p['main'], 'fan1': p.get('fan1', 'auto'),
                          'fan2': p.get('fan2', 'auto')}
        return out

    def allow(self, cls, on):
        W = self.win
        a = dict(self.allowed())
        r = self.synth.get(cls)
        if on and r and r.get('main'):
            a[cls] = {'id': f"{cls}-{int(time.time())}", 'main': r['main'], 'fan1': r.get('fan1', 'auto'), 'fan2': r.get('fan2', 'auto')}
        else:
            a.pop(cls, None)
        W.settings.set('ai.allowed', a)
        if getattr(W, 'ai_mode', 'manual') != 'manual':
            W.helper.request('brain_set', lambda m: None, profiles=self.allowed_profiles())
        self.fill_profiles()

    def apply_best(self):
        W = self.win
        st = W.ai_status or {}
        c = (st.get('job_full') or {}).get('class') or (st.get('job') or [None])[0]
        r = self.synth.get(c)
        if not r or not r.get('main'):
            W.toast('Your script is the best known for this job.')
            return
        m = r['main']
        W.ctrl.apply({'power': {'pl1': m['pl1'], 'pl2': m['pl2'], 'tau': m['tau']}}, source='user', name='AI profile')

    def save_scene(self):
        W = self.win
        st = W.ai_status or {}
        c = (st.get('job_full') or {}).get('class') or (st.get('job') or [None])[0]
        r = self.synth.get(c)
        if not r or not r.get('main'):
            W.toast('Nothing better than your script to save yet.')
            return
        m = r['main']
        sc = {'id': f'ai-{c}', 'name': f"AI: {CLS_LABEL.get(c, c)} {m['pl1']:g}/{m['pl2']:g}", 'quick': True,
              'set': {'power': {'pl1': m['pl1'], 'pl2': m['pl2'], 'tau': m['tau']}, 'fan1': r.get('fan1', 'auto')}}
        W.settings.set('scenes', [x for x in W.scenes() if x.get('id') != sc['id']] + [sc])
        W.refresh_scene_buttons()
        W.toast(f"Scene saved: {sc['name']}")

    def fill_profiles(self):
        g = self.prof_grid
        while (c := g.get_first_child()) is not None:
            g.remove(c)
        for j, h in enumerate(('Job', 'Best known', 'Gain', 'In AI auto')):
            l = Gtk.Label(label=h, xalign=0)
            l.add_css_class('zb-caption')
            g.attach(l, j, 0, 1, 1)
        al = self.allowed()
        for i, (c, lab) in enumerate(CLS, 1):
            r = self.synth.get(c)
            g.attach(Gtk.Label(label=lab, xalign=0), 0, i, 1, 1)
            txt = plabel(r['main']) if r and r.get('main') else ('your script is best' if r else 'learning…')
            g.attach(Gtk.Label(label=txt, xalign=0), 1, i, 1, 1)
            g.attach(Gtk.Label(label=fmt.pct(r['gain_pct'], delta=True) if r and r.get('main') else '—', xalign=0), 2, i, 1, 1)
            sw = Gtk.Switch(active=c in al, sensitive=bool(r and r.get('main')) or c in al, valign=Gtk.Align.CENTER)
            sw.connect('notify::active', lambda s, _p, c=c: self.allow(c, s.get_active()))
            g.attach(sw, 3, i, 1, 1)

    # ---------------- per sample (visible only)
    def refresh(self):
        W = self.win
        self.refresh_mode()
        st = W.ai_status or {}
        if getattr(W, 'ai_mode', 'manual') == 'manual':
            return
        self.state.set_text(STATE_TEXT.get(st.get('state'), st.get('state') or '—'))
        jf = st.get('job_full') or {}
        raw = jf.get('raw') or (st.get('job') or [None])[0]
        cls = jf.get('class')
        self.now['job'].set_text(f"{CLS_LABEL.get(raw, 'Not sure yet')} · {100 * (jf.get('conf') or 0):.0f} % sure · "
                                 f"{fmt.duration(jf.get('stable_s'))}" if raw else 'Not sure yet')
        act = st.get('active_full')
        o = (W.power or {}).get('override')
        self.now['run'].set_text('a calibration test (the AI is in control)' if getattr(W, 'exploring', False) else
                                 f"AI profile for {CLS_LABEL.get(act.get('cls'), '')}" if act else
                                 (f"applied by you: {W.pw_active.get_text()[5:]}" if o else 'your script (normal fans)'))
        self.back_btn.set_visible(bool(o) and not getattr(W, 'exploring', False))
        if time.monotonic() - self.synth_t > 60 and st.get('model'):
            self.synth_t = time.monotonic()
            floor = tuple(st.get('floor') or (75.0, 90.0, 448))
            for c, _l in CLS:
                try:
                    self.synth[c] = synthesize(st, floor, c)
                except Exception as e:
                    W.log_error('synth', e)
            self.fill_profiles()
        r = self.synth.get(cls or raw)
        if r and r.get('main'):
            self.now['best'].set_text(f"{plabel(r['main'])} · {fmt.pct(r['gain_pct'], delta=True)} against your script")
        elif r and r.get('potential_w'):
            self.now['best'].set_text(explain.say('potential', w=f"{r['potential_w']:g}"))
        else:
            self.now['best'].set_text(explain.say('script_best'))
        self.apply_btn.set_visible(bool(r and r.get('main')))
        self.scene_btn.set_visible(bool(r and r.get('main')))
        why = (st.get('why') or [None])[0]
        left = explain.mmss(st.get('left'))
        nx = {'wait_steady': explain.say('wait_steady', n=2, left=left), 'wait_dwell': explain.say('wait_dwell', n=10, left=left),
              'release_wait': explain.say('release_wait', n=10, left=left)}.get(why) or (explain.say(why, s=f"{(st.get('sig') or [0, 0])[1]:.1f}", left=left, reason='safety')
                                                                                         if why else explain.say(st.get('state') or 'observing'))
        if W.ai_mode == 'advise':
            nx = explain.say('observing')
        self.now['next'].set_text(nx)
        z = (W.power or {}).get('zones', {}).get('mmio') or {}
        self.graph.push(st, z.get('pl1'), z.get('pl2'))
        conf = st.get('conf') or 0
        self.conf_bar.set_value(conf)
        md = st.get('model') or {}
        sig = st.get('sig') or [None, None]

        def g(n):
            v = md.get(n)
            return v[0] / 100 if v else None
        lines = [f"Confidence {100 * conf:.0f} % · {st.get('n') or 0} samples",
                 f"Typical error ±{fmt.num(sig[0], 1)} °C at 5 s, ±{fmt.num(sig[1], 1)} °C at 15 s"]
        for n, lab in (('G_1', 'Fan 1 full'), ('G_2', 'Fan 2 full'), ('G_z', 'Blower')):
            v = g(n)
            if v is not None and abs(v) > 0.001:
                at85 = v * 85 * 0.5
                lines.append(f"{lab}: {at85:+.1f} °C at 85 W · {'helps' if at85 < -0.3 else 'hurts' if at85 > 0.3 else 'no clear effect'}")
        t0 = md.get('T0')
        if t0:
            lines.append(f"Ambient-equivalent {t0[0]:.0f} °C")
        if st.get('drift'):
            lines.append(f"Running {st['drift']:.1f} °C hotter than its baseline")
        self.model_lbl.set_text('\n'.join(lines))
        est = st.get('est') or {}
        rows = sorted(((est[k], lab) for k, lab in EST if est.get(k) is not None), key=lambda x: x[0])
        lg = self.ladder
        while (c := lg.get_first_child()) is not None:
            lg.remove(c)
        for i, (v, lab) in enumerate(rows[:7]):
            a = Gtk.Label(label=lab + (' ◀' if i == 0 else ''), xalign=0)
            b = Gtk.Label(label=f'{v:.0f} W', xalign=1)
            b.add_css_class('zb-num')
            if i:
                a.add_css_class('zb-ink2')
            else:
                a.add_css_class('zb-strong')
            lg.attach(a, 0, i, 1, 1)
            lg.attach(b, 1, i, 1, 1)
        fl = st.get('floor') or [75, 90]
        self.ladder_note.set_text(f"Your script: {fl[0]:g} / {fl[1]:g} W (the floor: the AI never goes below it)." if fl else '')
        j = st.get('journal') or []
        self.timeline.set_text('\n'.join(f"{time.strftime('%H:%M', time.localtime(e['t']))}  {e['text']}" for e in j[::-1]) or
                               'Nothing changed yet.')
