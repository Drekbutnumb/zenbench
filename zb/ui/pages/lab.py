"""Mod Lab page (`lab`), plan §1.8 / Amendment C §C3.7: ZB-Lab v1 protocol, before/after report, sweep.
Built on first show. The built-in load (zb_load.py) runs as the user; its work rate is the sweep score."""
import os, sys, json, time
from gi.repository import Gtk, Gio, GLib, Adw, Pango
from zb.ui import tokens as T, fmt
from zb.core.lab import Lab, Sweep, LAB_STEPS, STEP_LABEL, best_sweep_row
from zb.core.metrics import summarize

LOAD = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'zb_load.py')
STATE_MARK = {'pending': '○', 'running': '●', 'done': '✓', 'failed': '✕', 'flag': '⚑'}
ALL_PRESETS = ['90_45', '90_55', '90_65', '90_75', '75_75', '65_65', '55_55', '45_45']


class LoadRunner:
    """zb_load.py --secs N as a child; work units per second collected for the score"""
    def __init__(self):
        self.proc = None
        self.work = []

    def start(self, secs):
        self.stop()
        self.work = []
        try:
            self.proc = Gio.Subprocess.new([sys.executable, '-I', LOAD, '--secs', str(int(secs))],
                                           Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error:
            self.proc = None
            return False
        self.exited = False
        proc = self.proc
        proc.wait_async(None, lambda *_: setattr(self, 'exited', True) if self.proc is proc else None)
        self.stream = Gio.DataInputStream.new(self.proc.get_stdout_pipe())
        self._read()
        return True

    def _read(self):
        p = self.proc
        if not p:
            return

        def got(st, res):
            try:
                line, _n = st.read_line_finish_utf8(res)
            except GLib.Error:
                return
            if line is None or self.proc is not p:
                return
            try:
                self.work.append(json.loads(line)['work'])
            except (ValueError, KeyError, TypeError):
                pass
            self._read()
        self.stream.read_line_async(GLib.PRIORITY_DEFAULT, None, got)

    def running(self):
        return self.proc is not None and not getattr(self, 'exited', False)

    def stop(self):
        if self.proc:
            try:
                self.proc.force_exit()
            except GLib.Error:
                pass
        self.proc = None

    def score(self):
        w = self.work[len(self.work) // 3:]          # skip the first third (turbo window)
        return sum(w) / len(w) if w else None


class LabPage:
    def __init__(self, win):
        self.win = win
        W = win
        self.load = LoadRunner()
        self.lab = None
        self.sweep = None
        self.lab_sid = None
        self.sweep_sids = {}
        self.sweep_prev = None
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=12, margin_bottom=12, margin_start=12,
                       margin_end=12)
        top = Gtk.Box(spacing=10)
        # protocol card
        pc = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        pc.add_css_class('zb-card')
        pc.set_size_request(290, -1)
        pc.append(Gtk.Label(label='Protocol', xalign=0, css_classes=['zb-heading']))
        g = Gtk.Grid(column_spacing=10, row_spacing=6)
        self.setup_dd = Gtk.DropDown.new_from_strings(['No setup'])
        self.scene_dd = Gtk.DropDown.new_from_strings(['None'])
        self.amb = Gtk.SpinButton.new_with_range(0, 50, 0.5)
        self.amb.set_value(0)
        self.amb.set_tooltip_text('Room temperature. Leave at 0 if unknown: thermal resistance (°C/W) needs it.')
        self.mins = Gtk.SpinButton.new_with_range(1, 60, 1)
        self.mins.set_value(W.settings.get('lab.load_min'))
        for i, (lab, wd) in enumerate((('Setup', self.setup_dd), ('Scene', self.scene_dd), ('Ambient °C', self.amb),
                                       ('Load min', self.mins))):
            g.attach(Gtk.Label(label=lab, xalign=0, css_classes=['zb-caption']), 0, i, 1, 1)
            wd.set_hexpand(True)
            g.attach(wd, 1, i, 1, 1)
        pc.append(g)
        self.cb_chk = Gtk.CheckButton(label='Add Cinebench 10 min', active=W.settings.get('lab.cinebench'))
        pc.append(self.cb_chk)
        bb = Gtk.Box(spacing=6)
        self.run_btn = Gtk.Button(label='Run protocol', hexpand=True)
        self.run_btn.connect('clicked', lambda *_: self.run_protocol())
        self.cancel_btn = Gtk.Button(label='Cancel', sensitive=False)
        self.cancel_btn.connect('clicked', lambda *_: self.cancel())
        bb.append(self.run_btn)
        bb.append(self.cancel_btn)
        pc.append(bb)
        self.pmsg = Gtk.Label(xalign=0, wrap=True, css_classes=['zb-caption'])
        pc.append(self.pmsg)
        top.append(pc)
        # steps card
        sc = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sc.add_css_class('zb-card')
        sc.set_size_request(250, -1)
        sc.append(Gtk.Label(label='Steps', xalign=0, css_classes=['zb-heading']))
        self.step_rows = {}
        sg = Gtk.Grid(column_spacing=10, row_spacing=4)
        for i, st in enumerate(LAB_STEPS):
            m = Gtk.Label(label='○', css_classes=['zb-muted'])
            n = Gtk.Label(label=STEP_LABEL[st], xalign=0, hexpand=True, css_classes=['zb-muted'])
            t = Gtk.Label(label='', xalign=1, css_classes=['zb-num', 'zb-muted'])
            sg.attach(m, 0, i, 1, 1)
            sg.attach(n, 1, i, 1, 1)
            sg.attach(t, 2, i, 1, 1)
            self.step_rows[st] = (m, n, t)
        sc.append(sg)
        self.step_note = Gtk.Label(xalign=0, wrap=True, css_classes=['zb-caption'])
        sc.append(self.step_note)
        top.append(sc)
        # runs card
        rc = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True)
        rc.add_css_class('zb-card')
        rc.append(Gtk.Label(label='Lab runs', xalign=0, css_classes=['zb-heading']))
        hh = Gtk.Box(spacing=12, margin_start=6, margin_end=6)
        for t, wc, xa, hx in (('Date', 7, 0, False), ('Setup', 10, 0, True), ('Steady', 6, 1, False), ('Power', 5, 1, False),
                              ('°C/W', 5, 1, False)):
            hh.append(Gtk.Label(label=t, width_chars=wc, xalign=xa, hexpand=hx, css_classes=['zb-th']))
        rc.append(hh)
        self.runs = Gtk.ListBox(selection_mode=Gtk.SelectionMode.MULTIPLE)
        self.runs.add_css_class('zb-runs')
        self.runs.connect('selected-rows-changed', lambda *_: self.sel_changed())
        rsw = Gtk.ScrolledWindow(vexpand=True, min_content_height=200)
        rsw.set_child(self.runs)
        rc.append(rsw)
        self.rep_btn = Gtk.Button(label='Before / after report', sensitive=False, halign=Gtk.Align.START)
        self.rep_btn.connect('clicked', lambda *_: self.report())
        rc.append(self.rep_btn)
        rc.append(Gtk.Label(label='Select two runs: the older one is "before".', xalign=0, css_classes=['zb-caption']))
        top.append(rc)
        root.append(top)
        # sweep
        sw = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sw.add_css_class('zb-card')
        sh = Gtk.Box(spacing=10)
        sh.append(Gtk.Label(label='Sweep', xalign=0, css_classes=['zb-heading']))
        sh.append(Gtk.Label(label='Sustained / burst limits to test', css_classes=['zb-caption']))
        self.sweep_checks = {}
        chosen = W.settings.get('sweep.presets')
        from zb.ui.window import preset_label
        fb = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=8, min_children_per_line=2,
                         column_spacing=4, row_spacing=2, homogeneous=True)
        for p in ALL_PRESETS:
            c = Gtk.CheckButton(label=preset_label(p), active=p in chosen)
            c.connect('toggled', lambda *_: self.save_presets())
            self.sweep_checks[p] = c
            fb.append(c)
        sh.append(Gtk.Box(hexpand=True))
        self.step_min = Gtk.SpinButton.new_with_range(1, 30, 1)
        self.step_min.set_value(W.settings.get('sweep.step_min'))
        sh.append(self.step_min)
        sh.append(Gtk.Label(label='min per step', css_classes=['zb-caption']))
        self.sweep_btn = Gtk.Button(label='Run sweep')
        self.sweep_btn.connect('clicked', lambda *_: self.run_sweep())
        sh.append(self.sweep_btn)
        sw.append(sh)
        sw.append(fb)
        self.sweep_msg = Gtk.Label(xalign=0, wrap=True, css_classes=['zb-caption'])
        sw.append(self.sweep_msg)
        body = Gtk.Box(spacing=10)
        self.sweep_grid = Gtk.Grid(column_spacing=16, row_spacing=4)
        self.sweep_grid.set_size_request(380, -1)
        body.append(self.sweep_grid)
        self.chart = Gtk.DrawingArea(hexpand=True, content_height=200)
        self.chart.set_draw_func(self.draw_chart)
        body.append(self.chart)
        sw.append(body)
        root.append(sw)
        scr = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        scr.set_child(root)
        self.widget = scr
        self.sweep_rows = []
        self.primary(W.settings.get('lab.last_action') or 'protocol')
        self.refresh_lists()
        self.fill_sweep()

    # ------------------------------------------------------------ lists
    def primary(self, which):
        for b, k in ((self.run_btn, 'protocol'), (self.sweep_btn, 'sweep')):
            (b.add_css_class if k == which else b.remove_css_class)('suggested-action')

    def refresh_lists(self):
        W = self.win
        self.setups = [None] + [s['id'] for s in W.store.setups()]
        names = ['No setup'] + [s['name'] for s in W.store.setups()]
        self.setup_dd.set_model(Gtk.StringList.new(names))
        cur = W.settings.get('sessions.last_setup')
        if cur in self.setups:
            self.setup_dd.set_selected(self.setups.index(cur))
        self.scene_ids = [None] + [s['id'] for s in W.scenes()]
        self.scene_dd.set_model(Gtk.StringList.new(['None'] + [s['name'] for s in W.scenes()]))
        self.fill_runs()

    def fill_runs(self):
        W = self.win
        while (r := self.runs.get_first_child()) is not None:
            self.runs.remove(r)
        self.run_ids = []
        rows = W.store.sessions(kind='lab', limit=60)
        if not rows:
            e = Gtk.Label(label='No lab runs yet. Run the protocol once before and once after a cooling change.', wrap=True,
                          css_classes=['zb-caption'], margin_top=12, margin_bottom=12)
            self.runs.append(e)
            e.get_parent().set_selectable(False)
            return
        for s in rows:
            sm = s.get('summary') or {}
            amb = (s.get('conditions') or {}).get('ambient')
            sw_, st = sm.get('sustained_w'), sm.get('steady_tc')
            cpw = (st - amb) / sw_ if st is not None and amb and sw_ else None
            box = Gtk.Box(spacing=12, margin_top=4, margin_bottom=4, margin_start=6, margin_end=6)
            box.append(Gtk.Label(label=fmt.date(s['t_start']), xalign=0, width_chars=7, css_classes=['zb-num']))
            setup = W.store.setup_name(s.get('setup_id')) or 'no setup'
            sl = Gtk.Label(label=setup + (' · cancelled' if s.get('cancelled') else ''), xalign=0, hexpand=True,
                           width_chars=10, ellipsize=Pango.EllipsizeMode.END)
            sl.add_css_class('zb-muted' if s.get('cancelled') or not s.get('setup_id') else 'zb-ink2')
            box.append(sl)
            box.append(Gtk.Label(label=f"{fmt.num(st, 0)} °C", xalign=1, width_chars=6, css_classes=['zb-num']))
            box.append(Gtk.Label(label=f"{fmt.num(sw_, 0)} W", xalign=1, width_chars=5, css_classes=['zb-num']))
            box.append(Gtk.Label(label=fmt.num(cpw, 2) if cpw else '—', xalign=1, width_chars=5,
                                 css_classes=['zb-num', 'zb-ink2'], tooltip_text='Thermal resistance, °C per W (needs ambient)'))
            self.runs.append(box)
            self.run_ids.append(s['id'])

    def sel_changed(self):
        self.rep_btn.set_sensitive(len(self.runs.get_selected_rows()) == 2)

    def save_presets(self):
        self.win.settings.set('sweep.presets', [p for p, c in self.sweep_checks.items() if c.get_active()])

    # ------------------------------------------------------------ protocol
    def busy(self):
        return bool((self.lab and not self.lab.done) or (self.sweep and not self.sweep.done))

    def precheck(self):
        W = self.win
        if (W.power or {}).get('ac_online') is not True:
            return 'the charger is unplugged'
        if not W.helper.ready:
            return 'the helper isn\'t running'
        if W.bench:
            return 'a benchmark is running'
        return None

    def run_protocol(self):
        W = self.win
        if self.busy():
            return
        W.settings.set('lab.last_action', 'protocol')
        W.settings.set('lab.load_min', int(self.mins.get_value()))
        W.settings.set('lab.cinebench', self.cb_chk.get_active())
        self.primary('protocol')
        sc = self.scene_ids[self.scene_dd.get_selected()] if self.scene_dd.get_selected() < len(self.scene_ids) else None
        if sc:
            s = next((x for x in W.scenes() if x.get('id') == sc), None)
            if s:
                W.apply_scene(s)
        cfg = {k: W.settings.get('lab.' + k) for k in ('cool_c', 'idle_s', 'recovery_s')}
        cfg.update(load_min=self.mins.get_value(), cinebench=self.cb_chk.get_active())
        if os.environ.get('ZENBENCH_LAB_FAST'):                 # tests: seconds instead of minutes
            cfg.update(idle_s=2, recovery_s=2, load_min=float(os.environ['ZENBENCH_LAB_FAST']) / 60, cool_c=99, cool_timeout_s=2)
        acts = {'precheck': self.precheck, 'start_load': self.load.start, 'stop_load': self.load.stop,
                'start_cinebench': lambda: W.run_bench('cb10'), 'bench_running': lambda: bool(W.bench),
                'mark': lambda t: W.recorder.marker(t), 'record': self.record}
        self.lab = Lab(cfg, acts)
        for st, (m, n, t) in self.step_rows.items():
            vis = st in self.lab.steps
            for w_ in (m, n, t):
                w_.set_visible(vis)
        self.run_btn.set_sensitive(False)
        self.sweep_btn.set_sensitive(False)
        self.cancel_btn.set_sensitive(True)
        self.pmsg.set_text('')
        self.lab.start()
        W.wake_sample()
        self.show_steps()

    def record(self, what):
        W = self.win
        if what == 'start':
            setup = self.setups[self.setup_dd.get_selected()] if self.setup_dd.get_selected() < len(self.setups) else None
            amb = self.amb.get_value() or None
            self.lab_sid = W.recorder.start('lab', f"Lab {W.store.setup_name(setup) or 'run'}", setup_id=setup,
                                            interval_s=W.sample_period(), conditions=W.conditions(ambient=amb, protocol='ZB-Lab v1'))
        elif what == 'stop' and self.lab_sid:
            sid, self.lab_sid = self.lab_sid, None
            W.recorder.stop(sid, cancelled=1 if self.lab and self.lab.result not in (None, 'ok') and self.lab.done else 0,
                            notes=', '.join(self.lab.flags) if self.lab and self.lab.flags else None)
            GLib.idle_add(lambda: (self.fill_runs(), False)[1])

    def cancel(self):
        if self.lab and not self.lab.done:
            self.lab.cancel()
        if self.sweep and not self.sweep.done:
            self.sweep.abort('cancelled')
        self.after_stop()

    def after_stop(self):
        self.load.stop()
        self.run_btn.set_sensitive(True)
        self.sweep_btn.set_sensitive(True)
        self.cancel_btn.set_sensitive(False)
        self.show_steps()

    def show_steps(self):
        L = self.lab
        if not L:
            return
        pr = L.progress()
        for st in L.steps:
            m, n, t = self.step_rows[st]
            state = L.state[st]
            if state == 'done' and st == 'cooldown' and 'cooldown timed out' in L.flags:
                state = 'flag'
            m.set_text(STATE_MARK.get(state, '○'))
            for c in ('zb-muted', 'zb-strong', 'zb-v-warn', 'zb-v-crit'):
                m.remove_css_class(c)
                n.remove_css_class(c)
            cls = {'pending': 'zb-muted', 'running': 'zb-strong', 'flag': 'zb-v-warn', 'failed': 'zb-v-crit'}.get(state)
            if cls:
                m.add_css_class(cls)
                n.add_css_class(cls)
            if pr and pr[0] == st:
                el, tot = pr[1], pr[2]
                t.set_text(f"{fmt.duration(el)}" + (f" / {fmt.duration(tot)}" if tot else ''))
            elif state == 'pending':
                tot = {'idle': L.cfg['idle_s'], 'load': L.cfg['load_min'] * 60, 'recovery': L.cfg['recovery_s']}.get(st)
                t.set_text(fmt.duration(tot) if tot else '')
        s = self.win.last or {}
        if pr and pr[0] == 'cooldown' and L.cool:
            self.step_note.set_text(L.cool.text(s.get('tc')).capitalize())
        elif L.done:
            self.step_note.set_text('Done. The run is in Lab runs.' if L.result == 'ok' else f'Stopped: {L.result}.')
            if L.result != 'ok':
                m, n, t = self.step_rows[L.steps[min(L.i, len(L.steps) - 1)]]
                t.set_text(L.result[:28])
        else:
            self.step_note.set_text('')

    # ------------------------------------------------------------ sweep
    def run_sweep(self):
        W = self.win
        if self.busy():
            return
        items = [p for p, c in self.sweep_checks.items() if c.get_active()]
        if not items:
            self.sweep_msg.set_text('Choose at least one power limit.')
            return
        why = self.precheck()
        if why:
            self.sweep_msg.set_text(f'Not started: {why}.')
            return
        W.settings.set('lab.last_action', 'sweep')
        W.settings.set('sweep.step_min', int(self.step_min.get_value()))
        self.primary('sweep')
        from zb.ui.window import PRESET_PL
        prev = ((W.power or {}).get('override') or {}).get('name')
        self.sweep_prev = prev if prev in PRESET_PL else 'script'
        step = self.step_min.get_value()
        cool = W.settings.get('lab.cool_c')
        cto = 600
        if os.environ.get('ZENBENCH_LAB_FAST'):
            step, cool, cto = float(os.environ['ZENBENCH_LAB_FAST']) / 60, 99, 2
        acts = {'apply': lambda it, cb: W.set_profile(it, 'sweep', cb=lambda m: cb(bool(m and m.get('ok')), (m or {}).get('error'))),
                'start_load': self.load.start, 'stop_load': self.load.stop,
                'restore': lambda: W.set_profile(self.sweep_prev or 'script', 'sweep'),
                'record': self.sweep_record}
        self.sweep = Sweep(items, step, acts, cool_c=cool, cool_timeout_s=cto)
        self.sweep_rows = []
        self.run_btn.set_sensitive(False)
        self.sweep_btn.set_sensitive(False)
        self.cancel_btn.set_sensitive(True)
        self.sweep_msg.set_text('')
        self.sweep.start()
        W.wake_sample()
        self.fill_sweep()

    def sweep_record(self, item, what):
        W = self.win
        from zb.ui.window import preset_label
        if what == 'start':
            self.sweep_sids[item] = W.recorder.start('sweep', f'Sweep {preset_label(item)}', interval_s=W.sample_period(),
                                                     conditions=W.conditions())
            return None
        sid = self.sweep_sids.pop(item, None)
        sm = W.recorder.stop(sid) if sid else {}
        sc = self.load.score()
        if sid and sc is not None:
            W.store.update_session(sid, score=sc, unit='work/s')
        lp = (sm or {}).get('limits_pct') or {}
        row = {'item': item, 'label': preset_label(item), 'score': sc, 'steady': (sm or {}).get('steady_tc'),
               'w': (sm or {}).get('sustained_w'), 'thermal_pct': lp.get('THERMAL'), 'prochot_pct': lp.get('EC-PROCHOT'),
               'assist_s': (sm or {}).get('assist_s')}
        self.sweep_rows.append(row)
        GLib.idle_add(lambda: (self.fill_sweep(), False)[1])
        return row

    def fill_sweep(self):
        g = self.sweep_grid
        while (c := g.get_first_child()) is not None:
            g.remove(c)
        for j, h in enumerate(('Limits', 'Score', 'Steady', 'Sustained', 'Thermal')):
            g.attach(Gtk.Label(label=h, xalign=0 if j == 0 else 1, css_classes=['zb-th']), j, 0, 1, 1)
        best = best_sweep_row(self.sweep_rows)
        if not self.sweep_rows:
            g.attach(Gtk.Label(label='Runs each limit in turn, cooling down between steps, and marks the best one that '
                                     'never hit the thermal limit.', wrap=True, max_width_chars=50, xalign=0,
                               css_classes=['zb-caption']), 0, 1, 5, 1)
        for i, r in enumerate(self.sweep_rows, 1):
            star = r is best
            vals = ((('★ ' if star else '') + r['label']), fmt.num(r['score'], 0), f"{fmt.num(r['steady'], 0)} °C",
                    f"{fmt.num(r['w'], 0)} W", fmt.pct(r['thermal_pct']) if r['thermal_pct'] is not None else '—')
            for j, v in enumerate(vals):
                l = Gtk.Label(label=v, xalign=0 if j == 0 else 1, css_classes=['zb-num'] + (['zb-strong'] if star else []))
                g.attach(l, j, i, 1, 1)
        self.chart.queue_draw()

    def draw_chart(self, da, cr, W, H):
        cr.set_source_rgb(*T.c('surface'))
        cr.paint()
        rows = [r for r in self.sweep_rows if r.get('w')]
        L, R_, top, bot = 44, 44, 10, 22
        cr.set_font_size(11)
        if len(rows) < 1:
            cr.set_source_rgb(*T.c('muted'))
            cr.move_to(L, H / 2)
            cr.show_text('Score and steady °C against sustained watts appear here.')
            return
        ws = [r['w'] for r in rows]
        wlo, whi = min(ws) - 5, max(ws) + 5
        sc = [r['score'] for r in rows if r['score'] is not None] or [1]
        slo, shi = 0, max(sc) * 1.1
        x = lambda w: L + (W - L - R_) * (w - wlo) / max(1e-9, whi - wlo)
        ys = lambda v: top + (H - top - bot) * (1 - (v - slo) / max(1e-9, shi - slo))
        yt = lambda v: top + (H - top - bot) * (1 - (v - 40) / 65)
        cr.set_source_rgb(*T.c('line'))
        cr.set_line_width(1)
        cr.move_to(L, H - bot)
        cr.line_to(W - R_, H - bot)
        cr.stroke()
        for key, col, yf in (('score', 'ink', ys), ('steady', 'tc', yt)):
            pts = [(x(r['w']), yf(r[key])) for r in sorted(rows, key=lambda r: r['w']) if r.get(key) is not None]
            cr.set_source_rgb(*T.c(col))
            cr.set_line_width(2)
            for i, p in enumerate(pts):
                (cr.line_to if i else cr.move_to)(*p)
            cr.stroke()
            for p in pts:
                cr.arc(p[0], p[1], 3, 0, 6.3)
                cr.fill()
        best = best_sweep_row(self.sweep_rows)
        if best and best.get('w') and best.get('score') is not None:
            cr.set_source_rgb(*T.c('accent'))
            cr.arc(x(best['w']), ys(best['score']), 6, 0, 6.3)
            cr.set_line_width(2)
            cr.stroke()
            cr.move_to(x(best['w']) + 8, ys(best['score']) - 6)
            cr.show_text('★ best')
        cr.set_source_rgb(*T.c('muted'))
        for r in rows:
            cr.move_to(x(r['w']) - 10, H - 6)
            cr.show_text(f"{r['w']:.0f} W")
        cr.move_to(4, top + 10)
        cr.show_text('score')
        cr.set_source_rgb(*T.c('tc'))
        cr.move_to(W - R_ + 4, top + 10)
        cr.show_text('°C')

    # ------------------------------------------------------------ report
    def report(self):
        W = self.win
        idx = sorted(r.get_index() for r in self.runs.get_selected_rows())
        if len(idx) != 2:
            return
        a, b = (W.store.session(self.run_ids[i]) for i in idx[::-1])   # list is newest first: older = A
        from zb.core import report
        d = os.path.join(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOCUMENTS) or os.path.expanduser('~'), 'ZenBench')
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, f"before-after-{time.strftime('%Y%m%d-%H%M%S')}.pdf")
        try:
            report.write_pdf(path, a, b, W.store.samples(a['id']), W.store.samples(b['id']),
                             (W.store.setup_name(a.get('setup_id')), W.store.setup_name(b.get('setup_id'))),
                             (W.hw_info or {}).get('product') if getattr(W, 'hw_info', None) else '')
        except Exception as e:
            W.log_error('report', e)
            W.toast(f'Report not saved: {e}')
            return
        W.toast(f'Report saved: Documents/ZenBench/{os.path.basename(path)}')
        try:
            Gtk.FileLauncher.new(Gio.File.new_for_path(path)).launch(W, None, None, None)
        except Exception:
            pass

    # ------------------------------------------------------------ tick (from on_sample)
    def tick(self, s, ac, helper_ok):
        if self.lab and not self.lab.done:
            self.lab.tick(s)
            if self.lab.done:
                self.after_stop()
            if self.win.stack.get_visible_child_name() == 'lab':
                self.show_steps()
        if self.sweep and not self.sweep.done:
            self.sweep.tick(s, ac=ac, helper_ok=helper_ok)
            if self.sweep.phase == 'cool' and self.sweep.cool:
                self.sweep_msg.set_text(f"{self.sweep.items[self.sweep.i]}: " + self.sweep.cool.text(s.get('tc')))
            elif self.sweep.phase == 'load':
                el = time.monotonic() - self.sweep.t
                self.sweep_msg.set_text(f"Step {self.sweep.i + 1} of {len(self.sweep.items)}: load "
                                        f"{fmt.duration(el)} / {fmt.duration(self.sweep.step_s)}")
            if self.sweep.done:
                best = best_sweep_row(self.sweep_rows)
                self.sweep_msg.set_text(('Sweep finished.' if self.sweep.result == 'ok' else f'Sweep stopped: {self.sweep.result}. '
                                         'Your previous power limits were restored.') +
                                        (f" Best: {best['label']}." if best else ''))
                self.after_stop()
