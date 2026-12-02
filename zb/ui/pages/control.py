"""Control page (`ctl`), Amendment C §C3.9: Scenes | Automation | Rules | Laptop | ZenCool.
Built lazily on first show; refreshed only while visible."""
import time, copy
from zb.ui import HAVE_CAIRO  # noqa: F401
from gi.repository import Gtk, Adw, GLib, Pango
from zb.core.controllers import describe, new_id, DEFAULT_SCENES, DEFAULT_POLICY, validate, LABELS
from zb.core.swcurve import VRM_DEFAULT, validate_curve, interp
from zb.ui import tokens as T, fmt

SECTIONS = [('scenes', 'Scenes'), ('auto', 'Automation'), ('rules', 'Rules'), ('laptop', 'Laptop'), ('zencool', 'ZenCool')]
METRICS = [('cpu_temp', 'CPU temperature', '°C'), ('board_temp', 'Board temperature', '°C'), ('pkg_w', 'Package power', 'W'),
           ('zc_t_max', 'Hottest ZenCool probe', '°C'), ('zc_rpm', 'Blower speed', 'rpm'), ('fan1_rpm', 'Fan 1', 'rpm'),
           ('mem_avail_gb', 'Memory available', 'GB'), ('bat_pct', 'Battery', '%'), ('p_eff', 'P-core clock', 'MHz')]
OPS = ['>=', '<=', '>', '<']


def card(title, extra=None):
    c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    c.add_css_class('zb-card')
    r = Gtk.Box(spacing=8)
    t = Gtk.Label(label=title, xalign=0, hexpand=True)
    t.add_css_class('zb-heading')
    r.append(t)
    if extra is not None:
        r.append(extra)
    c.append(r)
    return c


def caption(text):
    l = Gtk.Label(label=text, xalign=0, wrap=True)
    l.add_css_class('zb-caption')
    return l


class CurveEditor(Gtk.DrawingArea):
    """software curve editor (C4.5): drag, double-click add, right-click/Delete remove, keyboard arrows"""
    def __init__(self, on_change):
        super().__init__(content_width=420, content_height=220, focusable=True)
        self.on_change = on_change
        self.curve = dict(VRM_DEFAULT)
        self.sel = None
        self.drag = None
        self.now_x = None
        self.set_draw_func(self.draw)
        g = Gtk.GestureDrag()
        g.connect('drag-begin', self.begin)
        g.connect('drag-update', self.update)
        g.connect('drag-end', lambda *_: self.end())
        self.add_controller(g)
        c = Gtk.GestureClick(button=0)
        c.connect('pressed', self.click)
        self.add_controller(c)
        k = Gtk.EventControllerKey()
        k.connect('key-pressed', self.key)
        self.add_controller(k)

    def xr(self):
        inp = self.curve.get('input', 'zc_t_max')
        return (20, 80) if inp.startswith('zc_t') else (0, 115) if inp == 'pkg_w' else (30, 105)

    def to_px(self, x, d, W, H):
        lo, hi = self.xr()
        return 36 + (W - 48) * (x - lo) / (hi - lo), 10 + (H - 34) * (1 - d / 100)

    def from_px(self, px, py, W, H):
        lo, hi = self.xr()
        return lo + (px - 36) / (W - 48) * (hi - lo), (1 - (py - 10) / (H - 34)) * 100

    def set_curve(self, c):
        self.curve = copy.deepcopy(c)
        self.sel = None
        self.queue_draw()

    def draw(self, da, cr, W, H):
        cr.set_source_rgb(*T.c('base'))
        cr.paint()
        lo, hi = self.xr()
        mr = self.curve.get('min_run', 30)
        x0, y0 = self.to_px(lo, mr, W, H)
        x1, y1 = self.to_px(hi, 0, W, H)
        cr.set_source_rgba(*T.c('ctl'), 0.12)
        cr.rectangle(x0, y0, x1 - x0, y1 - y0)
        cr.fill()
        cr.set_source_rgb(*T.c('line'))
        cr.set_line_width(1)
        for d in (0, 25, 50, 75, 100):
            _x, y = self.to_px(lo, d, W, H)
            cr.move_to(36, y)
            cr.line_to(W - 12, y)
            cr.stroke()
            cr.set_source_rgb(*T.c('muted'))
            cr.move_to(4, y + 4)
            cr.set_font_size(11)
            cr.show_text(f'{d}%')
            cr.set_source_rgb(*T.c('line'))
        for x in range(int(lo), int(hi) + 1, 10):
            px, _ = self.to_px(x, 0, W, H)
            cr.set_source_rgb(*T.c('muted'))
            cr.move_to(px - 8, H - 6)
            cr.show_text(f'{x}')
        if self.curve.get('input', '').startswith('zc_t'):
            px, _ = self.to_px(65, 0, W, H)
            cr.set_source_rgba(*T.c('crit'), 0.7)
            cr.set_dash([4, 3])
            cr.move_to(px, 10)
            cr.line_to(px, H - 24)
            cr.stroke()
            cr.set_dash([])
        pts = self.curve['points']
        cr.set_source_rgb(*T.c('fan'))
        cr.set_line_width(2)
        first = self.to_px(lo, pts[0][1], W, H)
        cr.move_to(*first)
        for x, d in pts:
            cr.line_to(*self.to_px(x, d, W, H))
        cr.line_to(*self.to_px(hi, pts[-1][1], W, H))
        cr.stroke()
        for i, (x, d) in enumerate(pts):
            px, py = self.to_px(x, d, W, H)
            cr.arc(px, py, 5, 0, 6.3)
            cr.set_source_rgb(*T.c('fan'))
            cr.fill()
            if i == self.sel:
                cr.arc(px, py, 8, 0, 6.3)
                cr.set_source_rgb(*T.c('focus'))
                cr.set_line_width(2)
                cr.stroke()
        if self.now_x is not None:
            px, _ = self.to_px(max(lo, min(hi, self.now_x)), 0, W, H)
            cr.set_source_rgb(*T.c('ink'))
            cr.set_line_width(1)
            cr.move_to(px, 10)
            cr.line_to(px, H - 24)
            cr.stroke()
            cr.move_to(min(px + 4, W - 120), 22)
            cr.set_font_size(11)
            cr.show_text(f'now {self.now_x:.1f} → {int(interp(pts, self.now_x))} %')

    def hit(self, x, y):
        W, H = self.get_width(), self.get_height()
        for i, (px_, d) in enumerate(self.curve['points']):
            px, py = self.to_px(px_, d, W, H)
            if (px - x) ** 2 + (py - y) ** 2 <= 14 ** 2:
                return i
        return None

    def begin(self, g, x, y):
        self.grab_focus()
        self.drag = self.hit(x, y)
        self.sel = self.drag
        self.start = (x, y)
        self.queue_draw()

    def update(self, g, dx, dy):
        if self.drag is None:
            return
        W, H = self.get_width(), self.get_height()
        x, d = self.from_px(self.start[0] + dx, self.start[1] + dy, W, H)
        self.move(self.drag, x, d)

    def move(self, i, x, d):
        pts = self.curve['points']
        lo, hi = self.xr()
        xl = pts[i - 1][0] + 1 if i > 0 else lo
        xh = pts[i + 1][0] - 1 if i < len(pts) - 1 else hi
        dl = pts[i - 1][1] if i > 0 else 0
        dh = pts[i + 1][1] if i < len(pts) - 1 else 100
        pts[i] = [round(max(xl, min(xh, x)), 1), int(round(max(dl, min(dh, d))))]
        self.queue_draw()

    def end(self):
        if self.drag is not None:
            self.drag = None
            self.changed()

    def click(self, g, n, x, y):
        btn = g.get_current_button()
        i = self.hit(x, y)
        if btn == 3 and i is not None and len(self.curve['points']) > 2:
            self.curve['points'].pop(i)
            self.sel = None
            self.changed()
        elif n == 2 and i is None and len(self.curve['points']) < 8:
            W, H = self.get_width(), self.get_height()
            xx, d = self.from_px(x, y, W, H)
            pts = self.curve['points'] + [[round(xx, 1), int(d)]]
            pts.sort()
            for k in range(1, len(pts)):                     # keep duty non-decreasing
                pts[k][1] = max(pts[k][1], pts[k - 1][1])
            if all(b[0] > a[0] for a, b in zip(pts, pts[1:])):
                self.curve['points'] = pts
                self.changed()

    def key(self, c, kv, code, state):
        from gi.repository import Gdk
        pts = self.curve['points']
        if kv == Gdk.KEY_Tab:
            self.sel = 0 if self.sel is None else (self.sel + 1) % len(pts)
            self.queue_draw()
            return True
        if self.sel is None:
            return False
        big = bool(state & Gdk.ModifierType.SHIFT_MASK)
        x, d = pts[self.sel]
        if kv in (Gdk.KEY_Left, Gdk.KEY_Right):
            self.move(self.sel, x + (5 if big else 1) * (1 if kv == Gdk.KEY_Right else -1), d)
        elif kv in (Gdk.KEY_Up, Gdk.KEY_Down):
            self.move(self.sel, x, d + (10 if big else 5) * (1 if kv == Gdk.KEY_Up else -1))
        elif kv == Gdk.KEY_Delete and len(pts) > 2:
            pts.pop(self.sel)
            self.sel = None
        elif kv == Gdk.KEY_Escape:
            self.sel = None
        else:
            return False
        self.changed()
        return True

    def changed(self):
        self.queue_draw()
        if validate_curve(self.curve) is None:
            self.on_change(copy.deepcopy(self.curve))


class ControlPage:
    def __init__(self, win):
        self.win = win
        W = win
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=12, margin_bottom=12, margin_start=12,
                       margin_end=12)
        top = Gtk.Box(spacing=8)
        self.secs = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE, vexpand=True)
        sw = Gtk.StackSwitcher(stack=self.secs)
        sw.add_css_class('zb-seg')
        top.append(sw)
        top.append(Gtk.Box(hexpand=True))
        save = Gtk.Button(label='Save current as scene…')
        save.connect('clicked', lambda *_: self.save_current())
        top.append(save)
        u = Gtk.Button(icon_name='zb-undo-symbolic', tooltip_text='Undo the last change')
        u.connect('clicked', lambda *_: W.undo_last())
        top.append(u)
        root.append(top)
        self.last_line = Gtk.Label(xalign=0, label='')
        self.last_line.add_css_class('zb-caption')
        root.append(self.last_line)
        self.built = {}
        for key, title in SECTIONS:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
            sc.set_child(box)
            self.secs.add_titled(sc, key, title)
            self.built[key] = box
        self.secs.connect('notify::visible-child-name', lambda *_: self.on_section())
        root.append(self.secs)
        self.widget = root
        self.made = set()
        W.recorder.listeners.append(self.on_event)
        sec = W.settings.get('ui.control_section') or 'scenes'
        GLib.idle_add(lambda: (self.secs.set_visible_child_name(sec if sec in dict(SECTIONS) else 'scenes'), False)[1])

    def on_event(self, e):
        if e['kind'] in ('control_changed', 'scene_applied', 'rule_on', 'rule_off'):
            self.last_line.set_text(time.strftime('%H:%M:%S ', time.localtime(e['t'])) + '· ' + e['text'])

    def on_section(self):
        k = self.secs.get_visible_child_name()
        self.win.settings.set('ui.control_section', k)
        if k not in self.made:
            self.made.add(k)
            getattr(self, 'build_' + k)(self.built[k])
        self.refresh()

    def refresh(self):
        W = self.win
        if not W.ui_visible() or W.stack.get_visible_child_name() != 'ctl':
            return
        k = self.secs.get_visible_child_name()
        f = getattr(self, 'refresh_' + (k or ''), None)
        if f and k in self.made:
            f()

    # ---------------- Scenes
    def build_scenes(self, box):
        c = card('Scenes', self._btn('New scene', lambda: self.edit_scene(None)))
        self.scene_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        c.append(self.scene_list)
        c.append(caption('A scene changes only the controls it lists. Applying one can be undone (Ctrl+Z).'))
        box.append(c)
        self.fill_scenes()

    def _btn(self, label, cb, primary=False):
        b = Gtk.Button(label=label)
        if primary:
            b.add_css_class('suggested-action')
        b.connect('clicked', lambda *_: cb())
        return b

    def fill_scenes(self):
        W = self.win
        l = self.scene_list
        while (ch := l.get_first_child()) is not None:
            l.remove(ch)
        for sc in W.scenes():
            r = Gtk.Box(spacing=8)
            n = Gtk.Label(label=sc['name'], xalign=0, width_chars=16)
            n.add_css_class('zb-strong')
            r.append(n)
            d = Gtk.Label(label=describe(sc.get('set') or {}), xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
            d.add_css_class('zb-ink2')
            r.append(d)
            q = Gtk.Label(label='quick' if sc.get('quick') else '')
            q.add_css_class('zb-caption')
            r.append(q)
            r.append(self._btn('Apply', lambda sc=sc: W.apply_scene(sc)))
            r.append(self._btn('Edit', lambda sc=sc: self.edit_scene(sc)))
            r.append(self._btn('Delete', lambda sc=sc: self.delete_scene(sc)))
            l.append(r)

    def save_scenes(self, scenes):
        self.win.settings.set('scenes', scenes)
        self.fill_scenes()
        self.win.refresh_scene_buttons()

    def delete_scene(self, sc):
        W = self.win
        old = W.scenes()
        self.save_scenes([x for x in old if x.get('id') != sc.get('id')])
        t = Adw.Toast(title=f"Scene “{sc['name']}” deleted", button_label='Undo', timeout=6)
        t.connect('button-clicked', lambda *_: self.save_scenes(old))
        W.toasts.add_toast(t)

    def save_current(self):
        W = self.win
        cur = {k: W.ctrl_current(k) for k in ('power', 'fan1', 'fan2', 'zc_mode', 'charge')}
        cur = {k: v for k, v in cur.items() if v is not None and validate(k, v) is None}
        self.edit_scene({'id': None, 'name': 'My scene', 'quick': True, 'set': cur})

    def edit_scene(self, sc):
        W = self.win
        sc = copy.deepcopy(sc or {'id': None, 'name': 'New scene', 'quick': False, 'set': {}})
        d = Adw.AlertDialog(heading='Edit scene' if sc.get('id') else 'New scene')
        g = Gtk.Grid(column_spacing=10, row_spacing=6)
        name = Gtk.Entry(text=sc['name'], hexpand=True)
        g.attach(Gtk.Label(label='Name', xalign=0), 0, 0, 1, 1)
        g.attach(name, 1, 0, 2, 1)
        quick = Gtk.CheckButton(label='Show as a quick button', active=bool(sc.get('quick')))
        g.attach(quick, 1, 1, 2, 1)
        rows = {}
        opts = {'power': ['script', '90_75', '80_75', '90_65', '90_55', '90_45', '75_75', '65_65', '55_55', '45_45', '35_35'],
                'fan1': ['auto', 'full', 'policy'], 'fan2': ['auto', 'full', 'policy'],
                'zc_mode': ['AUTO', 'QUIET', 'MAX', 'FIX', 'SW'], 'charge': [60, 80, 100], 'hold': [True, False],
                'epp': ['default', 'performance', 'balance_performance', 'balance_power', 'power']}
        shown = {'power': lambda v: 'your script' if v == 'script' else __import__('zb.ui.window', fromlist=['preset_label']).preset_label(v)}
        for i, (k, vals) in enumerate(opts.items(), 2):
            chk = Gtk.CheckButton(label=LABELS.get(k, k), active=k in sc['set'])
            dd = Gtk.DropDown.new_from_strings([shown.get(k, str)(v) for v in vals])
            cur = sc['set'].get(k)
            if cur in vals:
                dd.set_selected(vals.index(cur))
            dd.set_sensitive(chk.get_active())
            chk.connect('toggled', lambda c, dd=dd: dd.set_sensitive(c.get_active()))
            g.attach(chk, 0, i, 1, 1)
            g.attach(dd, 1, i, 2, 1)
            rows[k] = (chk, dd, vals)
        fix = Gtk.SpinButton.new_with_range(0, 100, 5)
        fix.set_value(sc['set'].get('zc_fix', 50))
        g.attach(Gtk.Label(label='ZenCool fixed %', xalign=0), 0, len(opts) + 2, 1, 1)
        g.attach(fix, 1, len(opts) + 2, 1, 1)
        d.set_extra_child(g)
        d.add_response('cancel', 'Cancel')
        d.add_response('save', 'Save')
        d.set_default_response('save')
        d.set_close_response('cancel')

        def resp(_d, r):
            if r != 'save':
                return
            st = {k: vals[dd.get_selected()] for k, (chk, dd, vals) in rows.items() if chk.get_active()}
            if st.get('zc_mode') == 'FIX':
                st['zc_fix'] = int(fix.get_value())
            new = {'id': sc.get('id') or new_id(), 'name': name.get_text().strip()[:40] or 'Scene', 'quick': quick.get_active(),
                   'set': st}
            scenes = [x for x in W.scenes() if x.get('id') != new['id']] if sc.get('id') else W.scenes()
            scenes.append(new)
            self.save_scenes(scenes)
            W.toast(f"Scene saved: {describe(st)}")
        d.connect('response', resp)
        d.present(W)

    # ---------------- Automation
    def build_auto(self, box):
        W = self.win
        c = card('Automation')
        names = ['None'] + [s['name'] for s in W.scenes()]
        ids = [None] + [s.get('id') for s in W.scenes()]
        for key, lab in (('automation.startup', 'At startup'), ('automation.ac_plug', 'When the charger is plugged in'),
                         ('automation.ac_unplug', 'When the charger is unplugged'),
                         ('bench.default_scene', 'At benchmark start'), ('sessions.default_scene', 'At session start')):
            r = Gtk.Box(spacing=8)
            r.append(Gtk.Label(label=lab, xalign=0, hexpand=True))
            dd = Gtk.DropDown.new_from_strings(names)
            cur = W.settings.get(key)
            if cur in ids:
                dd.set_selected(ids.index(cur))
            dd.connect('notify::selected', lambda d, _p, k=key: W.settings.set(k, ids[d.get_selected()]))
            r.append(dd)
            c.append(r)
        c.append(caption('Your script always runs first when the charger is unplugged. Scenes there can\'t set limits above it.'))
        box.append(c)

    # ---------------- Rules
    def build_rules(self, box):
        c = card('Rules', self._btn('New rule', lambda: self.edit_rule(None)))
        self.rule_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        c.append(self.rule_list)
        c.append(caption('Rules higher in the list win when two want the same control. A hand change always wins.'))
        box.append(c)
        self.fill_rules()

    def fill_rules(self):
        W = self.win
        l = self.rule_list
        while (ch := l.get_first_child()) is not None:
            l.remove(ch)
        self.rule_state = {}
        for r_ in W.rules.rules:
            r = Gtk.Box(spacing=8)
            sw = Gtk.Switch(active=bool(r_.get('enabled')), valign=Gtk.Align.CENTER)
            sw.connect('notify::active', lambda s, _p, r_=r_: self.set_rule(r_, enabled=s.get_active()))
            r.append(sw)
            n = Gtk.Label(label=r_['name'], xalign=0, width_chars=24, ellipsize=Pango.EllipsizeMode.END)
            n.add_css_class('zb-strong')
            r.append(n)
            cond = ' and '.join(f"{dict((m[0], m[1]) for m in METRICS).get(c_['metric'], c_['metric'])} {c_['op']} {c_['value']}"
                                for c_ in r_['when'])
            d = Gtk.Label(label=f"when {cond} for {r_.get('for_s', 0)} s · release {r_.get('release_s', 0)} s",
                          xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
            d.add_css_class('zb-ink2')
            r.append(d)
            st = Gtk.Label(label='off', width_chars=14)
            st.add_css_class('zb-caption')
            r.append(st)
            self.rule_state[r_['id']] = st
            r.append(self._btn('Edit', lambda r_=r_: self.edit_rule(r_)))
            l.append(r)
        self.refresh_rules()

    def refresh_rules(self):
        W = self.win
        for r_ in W.rules.rules:
            lab = self.rule_state.get(r_['id'])
            if lab:
                lab.set_text('off' if not r_.get('enabled') else W.rules.state_text(r_['id']))

    def set_rule(self, r_, **kw):
        r_.update(kw)
        self.win.settings.set('rules', copy.deepcopy(self.win.rules.rules))
        self.refresh_rules()

    def edit_rule(self, r_):
        W = self.win
        new = r_ is None
        r_ = r_ or {'id': new_id(), 'name': 'New rule', 'enabled': True, 'when': [{'metric': 'cpu_temp', 'op': '>=', 'value': 90}],
                    'for_s': 10, 'set': {'zc_mode': 'MAX'}, 'release_s': 60, 'restore': True, 'min_on_s': 30, 'notify': False}
        d = Adw.AlertDialog(heading='New rule' if new else 'Edit rule')
        g = Gtk.Grid(column_spacing=8, row_spacing=6)
        name = Gtk.Entry(text=r_['name'], hexpand=True)
        g.attach(Gtk.Label(label='Name', xalign=0), 0, 0, 1, 1)
        g.attach(name, 1, 0, 3, 1)
        c0 = r_['when'][0]
        md = Gtk.DropDown.new_from_strings([m[1] for m in METRICS])
        mids = [m[0] for m in METRICS]
        if c0['metric'] in mids:
            md.set_selected(mids.index(c0['metric']))
        od = Gtk.DropDown.new_from_strings(OPS)
        od.set_selected(OPS.index(c0['op']) if c0['op'] in OPS else 0)
        val = Gtk.SpinButton.new_with_range(-1000, 10000, 1)
        val.set_value(c0['value'])
        g.attach(Gtk.Label(label='When', xalign=0), 0, 1, 1, 1)
        g.attach(md, 1, 1, 1, 1)
        g.attach(od, 2, 1, 1, 1)
        g.attach(val, 3, 1, 1, 1)
        spins = {}
        for i, (k, lab, hi) in enumerate((('for_s', 'for (s)', 3600), ('release_s', 'Release after (s)', 3600),
                                          ('min_on_s', 'Stay on at least (s)', 3600)), 2):
            sp = Gtk.SpinButton.new_with_range(0, hi, 1)
            sp.set_value(r_.get(k, 0))
            g.attach(Gtk.Label(label=lab, xalign=0), 0, i, 1, 1)
            g.attach(sp, 1, i, 1, 1)
            spins[k] = sp
        names = [s['name'] for s in W.scenes()]
        sd = Gtk.DropDown.new_from_strings(names)
        g.attach(Gtk.Label(label='Then apply scene', xalign=0), 0, 5, 1, 1)
        g.attach(sd, 1, 5, 3, 1)
        cur = next((i for i, s in enumerate(W.scenes()) if s.get('set') == r_.get('set')), 0)
        sd.set_selected(cur)
        rest = Gtk.CheckButton(label='Restore the previous state when it ends', active=r_.get('restore', True))
        g.attach(rest, 1, 6, 3, 1)
        note = Gtk.CheckButton(label='Notify me', active=r_.get('notify', False))
        g.attach(note, 1, 7, 3, 1)
        d.set_extra_child(g)
        d.add_response('cancel', 'Cancel')
        if not new:
            d.add_response('delete', 'Delete')
            d.set_response_appearance('delete', Adw.ResponseAppearance.DESTRUCTIVE)
        d.add_response('save', 'Save')
        d.set_default_response('save')
        d.set_close_response('cancel')

        def resp(_d, r):
            rules = W.rules.rules
            if r == 'delete':
                rules[:] = [x for x in rules if x['id'] != r_['id']]
            elif r == 'save':
                sc = W.scenes()[sd.get_selected()] if W.scenes() else {'set': {}}
                r_.update(name=name.get_text().strip()[:60] or 'Rule',
                          when=[{'metric': mids[md.get_selected()], 'op': OPS[od.get_selected()], 'value': val.get_value()}],
                          set=dict(sc.get('set') or {}), restore=rest.get_active(), notify=note.get_active(),
                          **{k: int(sp.get_value()) for k, sp in spins.items()})
                if new:
                    rules.append(r_)
            else:
                return
            W.settings.set('rules', copy.deepcopy(rules))
            self.fill_rules()
        d.connect('response', resp)
        d.present(W)

    # ---------------- Laptop
    def build_laptop(self, box):
        W = self.win
        cols = Gtk.Box(spacing=8, homogeneous=False)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True)
        cols.append(left)
        cols.append(right)
        box.append(cols)
        c = card('Power limits')
        self.lp_now = Gtk.Label(xalign=0)
        self.lp_now.add_css_class('zb-strong')
        c.append(self.lp_now)
        from zb.ui.window import preset_label
        fl = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4, column_spacing=4, row_spacing=4)
        for name in ('script', '90_75', '80_75', '90_65', '90_55', '90_45', '75_75', '65_65', '55_55', '45_45', '35_35',
                     '90_75_t56', '90_75_t28'):
            b = Gtk.Button(label='Your script' if name == 'script' else preset_label(name))
            b.connect('clicked', lambda _b, n=name: W.set_profile(n, 'button'))
            fl.append(b)
        c.append(fl)
        self.lp_table = Gtk.Grid(column_spacing=24, row_spacing=4)
        for j, h in enumerate(('', 'Requested', 'MMIO', 'MSR')):
            l = Gtk.Label(label=h, xalign=1 if j else 0)
            l.add_css_class('zb-caption')
            self.lp_table.attach(l, j, 0, 1, 1)
        self.lp_cells = {}
        for i, (k, lab) in enumerate((('pl1', 'Sustained'), ('pl2', 'Burst'), ('tau', 'Window')), 1):
            self.lp_table.attach(Gtk.Label(label=lab, xalign=0), 0, i, 1, 1)
            for j in range(1, 4):
                v = Gtk.Label(label='—', xalign=1, width_chars=7)
                v.add_css_class('zb-num')
                self.lp_table.attach(v, j, i, 1, 1)
                self.lp_cells[(k, j)] = v
        c.append(self.lp_table)
        c.append(caption('Custom sustained/burst values: the Custom… button in the side panel. Range 5–75 / 90 W '
                         '(extended range 95 / 115 W in Settings → Advanced).'))
        left.append(c)
        c = card('Throttle point')
        self.lp_tcc = Gtk.Label(xalign=0)
        c.append(self.lp_tcc)
        c.append(self._btn('Back to default', lambda: W.set_tcc('default', 'button')))
        right.append(c)
        c = card('Laptop fans')
        self.pol_lbl = {}
        for f in ('fan1', 'fan2'):
            P = W.policy.p[f]
            on = ' or '.join(f"{c_['metric'].replace('_', ' ')} ≥ {c_['value']}" for c_ in P['on'])
            l = Gtk.Label(xalign=0, wrap=True, label=f"{f.replace('fan', 'Fan ')} policy: full when {on} for {P['on_for_s']} s; "
                                                     f"back to auto after {P['off_for_s']} s below.")
            c.append(l)
            st = Gtk.Label(xalign=0)
            st.add_css_class('zb-caption')
            c.append(st)
            self.pol_lbl[f] = st
        c.append(caption('Only full and auto exist on this laptop. Use Policy on a fan in the side panel to hand it to these rules.'))
        right.append(c)
        c = card('Charge limit')
        sg = Gtk.Box(spacing=0, homogeneous=True)
        sg.add_css_class('zb-seg')
        for v in (60, 80, 100):
            sg.append(self._btn(f'{v} %', lambda v=v: W.ctrl.apply({'charge': v}, source='user')))
        c.append(sg)
        right.append(c)
        c = card('CPU energy preference')
        sg = Gtk.Box(spacing=0, homogeneous=True)
        sg.add_css_class('zb-seg')
        for v, lab in (('performance', 'Performance'), ('balance_performance', 'Balanced perf.'),
                       ('balance_power', 'Balanced'), ('power', 'Power'), ('default', 'Default')):
            sg.append(self._btn(lab, lambda v=v: W.ctrl.apply({'epp': v}, source='user')))
        c.append(sg)
        self.lp_epp = caption('The power-profiles service may change this.')
        c.append(self.lp_epp)
        right.append(c)

    def refresh_laptop(self):
        W = self.win
        P = W.power or {}
        o = P.get('override') or {}
        t = o.get('target') or {}
        z = P.get('zones') or {}
        W_ = W.pw_active.get_text()
        self.lp_now.set_text(W_)
        for k in ('pl1', 'pl2', 'tau'):
            self.lp_cells[(k, 1)].set_text(fmt.num(t.get(k)) if t else '—')
            self.lp_cells[(k, 2)].set_text(fmt.num((z.get('mmio') or {}).get(k)))
            self.lp_cells[(k, 3)].set_text(fmt.num((z.get('msr') or {}).get(k)))
        tc = P.get('tcc') or {}
        if tc.get('available'):
            tj, off = tc.get('tjmax'), tc.get('offset')
            self.lp_tcc.set_text(f"Throttles at {tj - off} °C (TjMax {tj} − offset {off})" if tj and off is not None
                                 else 'Throttle point unknown')
        else:
            self.lp_tcc.set_text("This kernel doesn't offer a throttle point setting.")
        L = W.last or {}
        for f in ('fan1', 'fan2'):
            act = W.policy.active.get(f)
            self.pol_lbl[f].set_text(('Policy active: ' + (W.policy.state.get(f) or 'auto')) if act else 'Policy not in use')
        ep = (P.get('epp') or {}).get('value')
        self.lp_epp.set_text(f'Now: {ep or "unknown"}. The power-profiles service may change this.')

    # ---------------- ZenCool
    def build_zencool(self, box):
        W = self.win
        cols = Gtk.Box(spacing=8)
        left = card('Controller')
        left.set_size_request(440, -1)
        self.zc_state = Gtk.Label(xalign=0, wrap=True)
        self.zc_state.add_css_class('zb-strong')
        left.append(self.zc_state)
        r = Gtk.Box(spacing=6)
        r.append(self._btn('Rescan probes', lambda: W.zencool.cmd_scan()))
        r.append(self._btn('Reconnect', lambda: (W.zencool.close('lost'), W.zencool.connect())))
        left.append(r)
        g = Gtk.Grid(column_spacing=8, row_spacing=6)
        g.attach(Gtk.Label(label='Firmware curve', xalign=0), 0, 0, 1, 1)
        last = W.settings.get('zencool.last') or {}
        cv = last.get('curve') or [45, 60]
        self.fw_a = Gtk.SpinButton.new_with_range(21, 61, 1)
        self.fw_a.set_value(cv[0])
        self.fw_b = Gtk.SpinButton.new_with_range(25, 65, 1)
        self.fw_b.set_value(cv[1])
        g.attach(Gtk.Label(label='start'), 1, 0, 1, 1)
        g.attach(self.fw_a, 2, 0, 1, 1)
        g.attach(Gtk.Label(label='full'), 3, 0, 1, 1)
        g.attach(self.fw_b, 4, 0, 1, 1)
        g.attach(self._btn('Send', lambda: self.send_fw()), 5, 0, 1, 1)
        left.append(g)
        for key, lab in (('zencool.send_watts', 'Send CPU watts to the controller'),
                         ('zencool.heavy_rule', 'Blower at 100 % during heavy work'),
                         ('zencool.keep_when_closed', 'Keep that rule when ZenBench is closed')):
            r = Gtk.Box(spacing=8)
            r.append(Gtk.Label(label=lab, xalign=0, hexpand=True))
            sw = Gtk.Switch(active=bool(W.settings.get(key)), valign=Gtk.Align.CENTER)
            sw.connect('notify::active', lambda s, _p, k=key: W.settings.set(k, s.get_active()))
            r.append(sw)
            left.append(r)
        r = Gtk.Box(spacing=8)
        r.append(Gtk.Label(label='Heavy work from', xalign=0, hexpand=True))
        hw = Gtk.SpinButton.new_with_range(25, 60, 1)
        hw.set_value(W.settings.get('zencool.heavy_w'))
        hw.connect('value-changed', lambda s: W.settings.set('zencool.heavy_w', int(s.get_value())))
        r.append(hw)
        r.append(Gtk.Label(label='W (30 s average)'))
        left.append(r)
        r = Gtk.Box(spacing=8)
        r.append(Gtk.Label(label='On exit', xalign=0, hexpand=True))
        ex = ['auto', 'keep', 'max']
        dd = Gtk.DropDown.new_from_strings(['Back to auto', 'Keep the mode', 'Max'])
        dd.set_selected(ex.index(W.settings.get('zencool.on_exit')) if W.settings.get('zencool.on_exit') in ex else 0)
        dd.connect('notify::selected', lambda d, _p: W.settings.set('zencool.on_exit', ex[d.get_selected()]))
        r.append(dd)
        left.append(r)
        self.zc_replies = Gtk.Label(xalign=0, wrap=True, selectable=True)
        self.zc_replies.add_css_class('zb-mono')
        exp = Gtk.Expander(label='Device replies')
        exp.set_child(self.zc_replies)
        left.append(exp)
        cols.append(left)
        right = card('Software curve')
        right.set_hexpand(True)
        curves = W.settings.get('zencool.sw_curves') or [copy.deepcopy(VRM_DEFAULT)]
        self.curves = curves
        self.ed = CurveEditor(self.curve_edited)
        self.ed.set_curve(curves[0])
        r = Gtk.Box(spacing=6)
        inputs = [('zc_t_max', 'Hottest probe'), ('zc_t0', 'Probe 1'), ('zc_t1', 'Probe 2'), ('cpu_temp', 'CPU temperature'),
                  ('board_temp', 'Board temperature'), ('pkg_w', 'Package power')]
        self.inp_ids = [i[0] for i in inputs]
        self.inp = Gtk.DropDown.new_from_strings([i[1] for i in inputs])
        self.inp.set_selected(self.inp_ids.index(curves[0].get('input', 'zc_t_max')))
        self.inp.connect('notify::selected', lambda d, _p: self.set_input())
        r.append(Gtk.Label(label='Input'))
        r.append(self.inp)
        r.append(Gtk.Box(hexpand=True))
        r.append(self._btn('Use this curve', lambda: W.zc_mode('SW'), primary=True))
        right.append(r)
        right.append(self.ed)
        g = Gtk.Grid(column_spacing=8, row_spacing=6)
        self.cparams = {}
        for i, (k, lab, lo, hi, st) in enumerate((('hyst', 'Hysteresis °C', 0, 20, 0.5), ('smooth_s', 'Smoothing s', 0, 60, 1),
                                                  ('step', 'Step %', 1, 25, 1), ('min_run', 'Minimum running %', 0, 60, 5))):
            sp = Gtk.SpinButton.new_with_range(lo, hi, st)
            sp.set_value(curves[0].get(k, 0))
            sp.connect('value-changed', lambda s, k=k: self.set_param(k, s.get_value()))
            g.attach(Gtk.Label(label=lab, xalign=0), (i % 2) * 2, i // 2, 1, 1)
            g.attach(sp, (i % 2) * 2 + 1, i // 2, 1, 1)
            self.cparams[k] = sp
        right.append(g)
        self.curve_state = Gtk.Label(xalign=0)
        self.curve_state.add_css_class('zb-statechip')
        right.append(self.curve_state)
        right.append(caption('Drag points; double-click adds, right-click removes. Arrows move the selected point (Tab selects). '
                             'Below the minimum running speed a stopped blower is not detected. If the laptop freezes, the '
                             'blower keeps its last speed until a probe reaches 65 °C.'))
        cols.append(right)
        box.append(cols)

    def send_fw(self):
        ok = self.win.zencool.cmd_curve(int(self.fw_a.get_value()), int(self.fw_b.get_value()))
        self.win.toast('Firmware curve sent' if ok else 'Not applied: start 21–61 °C, full at least 4 °C above, up to 65 °C.')

    def curve_edited(self, c):
        self.curves[0] = c
        self.win.settings.set('zencool.sw_curves', copy.deepcopy(self.curves))
        Z = self.win.zencool
        if Z.sw:
            Z.sw_curve = c
            Z.sw.c = c
        self.curve_state.set_text(f"Saved {time.strftime('%H:%M:%S')}" + (' · in use' if Z.sw else ''))

    def set_input(self):
        self.ed.curve['input'] = self.inp_ids[self.inp.get_selected()]
        self.ed.changed()

    def set_param(self, k, v):
        self.ed.curve[k] = int(v) if k != 'hyst' else v
        self.ed.changed()

    def refresh_zencool(self):
        W = self.win
        Z = W.zencool
        con = Z.state in ('connected', 'stale')
        self.zc_state.set_text((f"Connected · {Z.fw} · {Z.path} · {Z.probes} probe(s)" if con else
                                f"ZenCool {Z.state_text()}") + (' · heavy work, 100 %' if W.zc_heavy else ''))
        self.zc_replies.set_text('\n'.join(Z.replies[-10:]) or 'No replies yet.')
        if Z.sw:
            self.ed.now_x = Z.sw_input()
        else:
            self.ed.now_x = Z.sw_input() if Z.sw_curve else None
        self.ed.queue_draw()
