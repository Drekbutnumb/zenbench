"""Sensors page (`sens`), Amendment C §C3.8 / plan Phase 5. Rows are built when a category is first opened; only
open categories (and pinned sensors) are read; labels are set only when their text changed."""
import time
from gi.repository import Gtk, GLib, Pango, Gdk
from zb.ui import tokens as T
from zb.core import sensor_catalog as C

CAT_HUE = {'Temperatures': 'tc', 'Throttling': 'crit', 'Power': 'power', 'Power limits': 'power', 'Clocks': 'clock',
           'CPU usage': 'clock2', 'Voltage': 'volt', 'C-states': 'clock2', 'Fans and cooling': 'fan', 'iGPU': 'clock',
           'Memory': 'mem', 'Storage': 'mem', 'Battery and charger': 'power', 'Network': 'ink2', 'System info': 'ink2'}
COLS = (('', 28), ('Name', 240), ('Value', 84), ('', 150), ('Min', 64), ('Max', 64), ('Avg', 64), ('Unit', 44))


class RangeBar(Gtk.DrawingArea):
    """4 px track in the measurand hue; min/max ticks; warn/crit ticks"""
    def __init__(self, hue):
        super().__init__(content_width=150, content_height=14, valign=Gtk.Align.CENTER)
        self.hue = hue
        self.st = None
        self.set_draw_func(self.draw)

    def set(self, st):
        if st != self.st:
            self.st = st
            self.queue_draw()

    def draw(self, da, cr, W, H):
        if not self.st:
            return
        v, mn, mx, lo, hi, warn, crit, lvl = self.st
        x = lambda q: max(0.0, min(1.0, (q - lo) / (hi - lo))) * (W - 2) + 1 if hi > lo else 1
        y = H / 2
        cr.set_source_rgba(*T.c('line'), 1)
        cr.rectangle(1, y - 2, W - 2, 4)
        cr.fill()
        col = T.c('crit' if lvl == 2 else 'warn' if lvl == 1 else self.hue)
        if mn is not None and mx is not None:
            cr.set_source_rgba(*col, 0.35)
            cr.rectangle(x(mn), y - 2, max(1, x(mx) - x(mn)), 4)
            cr.fill()
        cr.set_source_rgb(*col)
        cr.rectangle(1, y - 2, max(0, x(v) - 1), 4)
        cr.fill()
        for q, ck in ((warn, 'warn'), (crit, 'crit')):
            if q is not None and lo < q < hi:
                cr.set_source_rgb(*T.c(ck))
                cr.rectangle(x(q) - 0.5, y - 5, 1.5, 10)
                cr.fill()
        cr.set_source_rgb(*T.c('ink'))
        cr.rectangle(x(v) - 1, y - 4, 2, 8)
        cr.fill()


class Row:
    def __init__(self, page, grid, r, sid):
        self.page, self.sid = page, sid
        hub = page.hub
        e = hub.entries[sid]
        self.e = e
        pin = Gtk.ToggleButton(icon_name='zb-pin-symbolic', active=sid in page.pinned(), valign=Gtk.Align.CENTER,
                               tooltip_text='Pin to the header')
        pin.add_css_class('flat')
        pin.add_css_class('zb-pinbtn')
        pin.connect('toggled', lambda b: page.set_pin(sid, b.get_active()))
        self.pin = pin
        name = Gtk.Label(label=e['name'], xalign=0, ellipsize=Pango.EllipsizeMode.END, hexpand=True)
        name.set_tooltip_text(f"{e['tip']}\nSource: {e['src']}" if e.get('src') else e['tip'])
        self.val = Gtk.Label(xalign=1)
        self.val.add_css_class('zb-num')
        self.val.add_css_class('zb-strong')
        self.bar = RangeBar(CAT_HUE.get(e['cat'], 'ink2')) if e['kind'] == 'num' else Gtk.Box()
        self.mn, self.mx, self.av = (Gtk.Label(xalign=1, css_classes=['zb-num', 'zb-ink2']) for _ in range(3))
        unit = Gtk.Label(label=e['unit'], xalign=0, css_classes=['zb-caption'])
        self.w = [pin, name, self.val, self.bar, self.mn, self.mx, self.av, unit]
        for c, (wd, (_h, px)) in enumerate(zip(self.w, COLS)):
            wd.set_size_request(px, -1)
            grid.attach(wd, c, r, 1, 1)
        self.name = name
        self.cache = [None] * 4
        self.lvl = 0

    def visible(self, on):
        for wd in self.w:
            wd.set_visible(on)

    def update(self):
        hub, e, k = self.page.hub, self.e, self.sid
        v = hub.values.get(k)
        txt = hub.text(k, with_unit=False)
        mn, mx, av = hub.stat(k)
        f = lambda q: '—' if q is None else f"{q:.{e['prec']}f}"
        new = [txt, f(mn), f(mx), f(av)]
        for i, (lab, t) in enumerate(zip((self.val, self.mn, self.mx, self.av), new)):
            if self.cache[i] != t:
                lab.set_text(t)
                self.cache[i] = t
        lvl = hub.level(k)
        if lvl != self.lvl:
            for c in ('warn', 'crit'):
                self.val.remove_css_class('zb-v-' + c)
            if lvl:
                self.val.add_css_class('zb-v-' + ('crit' if lvl == 2 else 'warn'))
            self.lvl = lvl
        if isinstance(self.bar, RangeBar) and isinstance(v, (int, float)) and not isinstance(v, bool):
            if e['unit'] == '°C':
                lo, hi = 20.0, max(105.0, (e['crit'] or 0) + 8)
            elif e['unit'] == '%':
                lo, hi = 0.0, 100.0
            else:
                lo = 0.0
                hi = max(x for x in ((e['crit'] or 0) * 1.1, (mx or 0) * 1.15, v * 1.15, 1e-9))
            self.bar.set((v, mn, mx, lo, hi, e['warn'], e['crit'], lvl))


class Category:
    def __init__(self, page, name, open_):
        self.page, self.name = page, name
        self.open = open_
        self.rows = {}
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        hb = Gtk.Button()
        hb.add_css_class('flat')
        hb.add_css_class('zb-cathdr')
        h = Gtk.Box(spacing=8)
        self.arrow = Gtk.Image.new_from_icon_name('pan-down-symbolic' if open_ else 'pan-end-symbolic')
        h.append(self.arrow)
        self.title = Gtk.Label(label=name, xalign=0)
        self.title.add_css_class('zb-heading')
        h.append(self.title)
        self.count = Gtk.Label(css_classes=['zb-caption'])
        h.append(self.count)
        self.sev = Gtk.Label(css_classes=['zb-catsev'])
        self.sev.set_visible(False)
        h.append(self.sev)
        hb.set_child(h)
        hb.connect('clicked', lambda *_: self.toggle())
        box.append(hb)
        self.grid = Gtk.Grid(column_spacing=8, row_spacing=0, margin_start=8)
        self.grid.add_css_class('zb-sensgrid')
        self.grid.set_visible(open_)
        box.append(self.grid)
        self.widget = box
        self.n = 0

    def toggle(self, on=None):
        self.open = (not self.open) if on is None else on
        self.arrow.set_from_icon_name('pan-down-symbolic' if self.open else 'pan-end-symbolic')
        self.grid.set_visible(self.open)
        if self.name != 'Pinned':
            f = dict(self.page.win.settings.get('sensors.folds') or {})
            f[self.name] = self.open
            self.page.win.settings.set('sensors.folds', f)
        if self.open:
            self.page.win.sens_tick(force=True)

    def ensure(self, ids):
        for sid in ids:
            if sid not in self.rows and sid in self.page.hub.entries:
                self.rows[sid] = Row(self.page, self.grid, self.n, sid)
                self.n += 1

    def set_meta(self, ids, match):
        shown = [i for i in ids if match(i)]
        self.count.set_text(f'({len(shown)})')
        worst = max((self.page.hub.level(i) for i in ids), default=0)
        nbad = sum(1 for i in ids if self.page.hub.level(i))
        self.sev.set_visible(bool(worst) and not self.open)
        if worst:
            self.sev.set_text(f'▲ {nbad}')
            self.sev.remove_css_class('warn')
            self.sev.remove_css_class('crit')
            self.sev.add_css_class('crit' if worst == 2 else 'warn')
        return shown


class SensorsPage:
    def __init__(self, win):
        self.win = win
        self.hub = win.sensors
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=10, margin_bottom=10, margin_start=12,
                       margin_end=12)
        bar = Gtk.Box(spacing=8)
        self.search = Gtk.SearchEntry(placeholder_text='Search sensors (Ctrl+F)', width_chars=24)
        self.search.connect('search-changed', lambda *_: self.refilter())
        bar.append(self.search)
        self.fold_btn = Gtk.Button(label='Expand all')
        self.fold_btn.connect('clicked', lambda *_: self.fold_all(self.fold_btn.get_label() == 'Expand all'))
        bar.append(self.fold_btn)
        self.pinned_only = Gtk.CheckButton(label='Pinned only')
        self.pinned_only.connect('toggled', lambda *_: self.refilter())
        bar.append(self.pinned_only)
        bar.append(Gtk.Box(hexpand=True))
        self.since = Gtk.Label(css_classes=['zb-caption'])
        bar.append(self.since)
        rb = Gtk.Button(icon_name='zb-reset-symbolic')
        rb.set_tooltip_text('Reset min / max / avg')
        rb.connect('clicked', lambda *_: (self.hub.reset_stats(), self.update_since(), self.refresh()))
        bar.append(rb)
        cb = Gtk.Button(icon_name='zb-copy-symbolic', tooltip_text='Copy all sensors as text')
        cb.connect('clicked', lambda *_: self.copy())
        bar.append(cb)
        root.append(bar)
        hdr = Gtk.Grid(column_spacing=8, margin_start=8)
        hdr.add_css_class('zb-senshdr')
        for c, (h, px) in enumerate(COLS):
            l = Gtk.Label(label=h, xalign=1 if c in (2, 4, 5, 6) else 0, hexpand=c == 1)
            l.set_size_request(px, -1)
            l.add_css_class('zb-th')
            hdr.attach(l, c, 0, 1, 1)
        root.append(hdr)
        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        sw = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sw.set_child(self.list)
        root.append(sw)
        self.empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                             vexpand=True)
        self.empty.add_css_class('zb-empty')
        self.empty_lbl = Gtk.Label()
        self.empty.append(self.empty_lbl)
        clr = Gtk.Button(label='Clear search', halign=Gtk.Align.CENTER)
        clr.connect('clicked', lambda *_: self.search.set_text(''))
        self.empty.append(clr)
        self.empty.set_visible(False)
        root.append(self.empty)
        self.wait = Gtk.Label(label='Reading sensors…', css_classes=['zb-caption'])
        root.append(self.wait)
        self.widget = root
        folds = win.settings.get('sensors.folds') or {}
        self.cats = {}
        for name, open_, _tier in C.CATEGORIES:
            cat = Category(self, name, folds.get(name, open_))
            self.cats[name] = cat
            self.list.append(cat.widget)
        na = self.cats['Not available on this laptop']
        for i, (n, why) in enumerate(self.hub.unavailable):
            na.grid.attach(Gtk.Label(label=n, xalign=0, margin_start=40), 0, i, 2, 1)
            na.grid.attach(Gtk.Label(label=why, xalign=0, css_classes=['zb-caption'], wrap=True), 2, i, 6, 1)
        na.count.set_text(f'({len(self.hub.unavailable)})')
        key = Gtk.ShortcutController()
        key.add_shortcut(Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string('<Control>f'),
                                          Gtk.CallbackAction.new(lambda *_: (self.search.grab_focus(), True)[1])))
        root.add_controller(key)
        self.update_since()
        self.got = False

    # ------------- state
    def pinned(self):
        return list(self.win.settings.get('sensors.pinned') or [])

    def set_pin(self, sid, on):
        p = self.pinned()
        if on and sid not in p:
            p.append(sid)
        elif not on and sid in p:
            p.remove(sid)
        self.win.settings.set('sensors.pinned', p)
        self.win.settings.set('ui.strip_pins', p[:4])
        if on and len(p) > 4:
            self.win.toast('The header shows the first 4 pinned sensors.')
        for cat in self.cats.values():
            r = cat.rows.get(sid)
            if r and r.pin.get_active() != on:
                r.pin.set_active(on)
        self.refresh()
        self.win.strip.update_pins(self.win.last or {})

    def fold_all(self, on):
        for n, c in self.cats.items():
            if n not in ('Pinned',):
                c.toggle(on)
        self.fold_btn.set_label('Collapse all' if on else 'Expand all')

    def open_cats(self):
        q = self.search.get_text().strip()
        if q:
            return [n for n in self.cats if n not in ('Pinned', 'Not available on this laptop')]
        return [n for n, c in self.cats.items() if c.open and n not in ('Pinned', 'Not available on this laptop')]

    def update_since(self):
        self.since.set_text('Min/max since ' + time.strftime('%H:%M', time.localtime(self.hub.reset_t)))

    def copy(self):
        Gdk.Display.get_default().get_clipboard().set(self.hub.as_text())
        self.win.toast('Sensors copied')

    def refilter(self):
        self.refresh()
        if self.search.get_text().strip():
            self.win.sens_tick(force=True)

    # ------------- per tick
    def refresh(self):
        hub = self.hub
        if hub.values and not self.got:
            self.got = True
            self.wait.set_visible(False)
        q = self.search.get_text().strip().lower()
        po = self.pinned_only.get_active()
        pins = self.pinned()
        match = lambda i: (not q or q in hub.entries[i]['name'].lower() or q in hub.entries[i]['cat'].lower()) and \
            (not po or i in pins)
        by = hub.by_cat()
        by['Pinned'] = [i for i in pins if i in hub.entries]
        any_shown = False
        for name, cat in self.cats.items():
            if name == 'Not available on this laptop':
                cat.widget.set_visible(not q and not po)
                continue
            ids = by.get(name, [])
            shown = cat.set_meta(ids, match)
            vis = bool(shown) or (not q and not po and name != 'Pinned' and bool(ids))
            if name == 'Pinned':
                vis = bool(shown)
            if not ids and name not in ('Pinned',) and not q:
                vis = bool(C.GROUP_OF.get(name) or name in ('Memory', 'CPU usage'))   # placeholder until first read
            cat.widget.set_visible(vis)
            any_shown = any_shown or bool(shown)
            effective_open = cat.open or bool(q)
            if q and not cat.open:
                cat.grid.set_visible(True)
            elif not q:
                cat.grid.set_visible(cat.open)
            if not effective_open or not vis:
                continue
            cat.ensure(ids)
            sh = set(shown)
            for sid, row in cat.rows.items():
                on = sid in sh
                row.visible(on)
                if on:
                    row.update()
        q_raw = self.search.get_text().strip()
        self.empty.set_visible(bool(q_raw) and not any_shown and bool(hub.values))
        self.empty_lbl.set_text(f'No sensor matches “{q_raw}”')
