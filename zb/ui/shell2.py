"""Amendment C shell: navigation rail, dock (fixed control column), header chips, theme/CSS, breakpoint.

Builds around the widgets the window already owns (compatibility contract): the old fold bodies are re-parented
into the new dock groups or the Details stack."""
import os
from zb.ui import HAVE_CAIRO  # noqa: F401
from gi.repository import Gtk, Adw, Gio, GLib, Gdk, Pango
from zb.ui import tokens
from zb.ui.style import css

NAV = [('log', 'Live', 'zb-live-symbolic'), ('sens', 'Sensors', 'zb-sensors-symbolic'), ('mem', 'Memory', 'zb-memory-symbolic'),
       None,
       ('sess', 'Sessions', 'zb-record-symbolic'), ('bench', 'Benchmarks', 'zb-run-symbolic'), ('cmp', 'History', 'zb-history-symbolic'),
       ('lab', 'Mod Lab', 'zb-lab-symbolic'),
       None,
       ('ctl', 'Control', 'zb-control-symbolic'), ('ai', 'AI', 'zb-ai-symbolic')]
PAGE_ORDER = [n[0] for n in NAV if n]
_HERE = os.path.dirname(os.path.abspath(__file__))
_fonts_done = []


def load_assets():
    """fonts + icon search path, once"""
    if _fonts_done:
        return
    _fonts_done.append(1)
    try:
        import gi
        gi.require_version('PangoCairo', '1.0')
        from gi.repository import PangoCairo
        fm = PangoCairo.FontMap.get_default()
        if hasattr(fm, 'add_font_file'):
            for f in sorted(os.listdir(os.path.join(_HERE, 'fonts'))):
                if f.endswith('.otf'):
                    try:
                        fm.add_font_file(os.path.join(_HERE, 'fonts', f))
                    except Exception:
                        pass
    except Exception:
        pass
    disp = Gdk.Display.get_default()
    if disp:
        Gtk.IconTheme.get_for_display(disp).add_search_path(os.path.join(_HERE, 'icons'))


class Theme:
    """one CSS provider, reloaded when the light/dark state changes"""
    def __init__(self, win):
        self.win = win
        self.prov = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), self.prov,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        sm = Adw.StyleManager.get_default()
        sm.connect('notify::dark', lambda *_: self.reload())
        sm.connect('notify::high-contrast', lambda *_: self.reload())
        self.reload()

    def reload(self):
        sm = Adw.StyleManager.get_default()
        dark = sm.get_dark()
        tokens.set_dark(dark)
        txt = css('dark' if dark else 'light')
        if hasattr(self.prov, 'load_from_string'):
            self.prov.load_from_string(txt)
        else:
            self.prov.load_from_data(txt.encode())
        w = self.win
        (w.add_css_class if sm.get_high_contrast() else w.remove_css_class)('hc')
        st = Gtk.Settings.get_default()
        anim = st.get_property('gtk-enable-animations') if st else True
        (w.remove_css_class if anim else w.add_css_class)('no-motion')
        for cb in getattr(w, 'theme_listeners', []):
            cb()


class NavRail:
    def __init__(self, win):
        self.win = win
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.add_css_class('zb-nav')
        self.box = box
        self.btns, self.dots = {}, {}
        group = None
        for item in NAV:
            if item is None:
                sep = Gtk.Box()
                sep.add_css_class('zb-navsep')
                box.append(sep)
                continue
            name, label, icon = item
            b = Gtk.ToggleButton()
            b.add_css_class('zb-navitem')
            if group:
                b.set_group(group)
            else:
                group = b
            ov = Gtk.Overlay()
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, halign=Gtk.Align.CENTER)
            im = Gtk.Image.new_from_icon_name(icon)
            im.set_pixel_size(20)
            v.append(im)
            lab = Gtk.Label(label=label)
            lab.add_css_class('zb-navlabel')
            v.append(lab)
            ov.set_child(v)
            dot = Gtk.Box(halign=Gtk.Align.END, valign=Gtk.Align.START, margin_end=10, visible=False)
            dot.add_css_class('zb-navdot')
            ov.add_overlay(dot)
            b.set_child(ov)
            b.set_tooltip_text(f'{label} (Alt+{dict(log="L", sens="N", mem="M", sess="S", bench="B", cmp="H", lab="A", ctl="C", ai="I")[name]})')
            b.connect('toggled', lambda bb, n=name: bb.get_active() and self.go(n))
            box.append(b)
            self.btns[name] = b
            self.dots[name] = dot
        box.append(Gtk.Box(vexpand=True))
        for name, icon, tip, fn in (('health', 'zb-ok-symbolic', 'Health check', 'win.health'),
                                    ('settings', 'zb-settings-symbolic', 'Settings (Ctrl+,)', 'win.settings')):
            b = Gtk.Button(icon_name=icon, tooltip_text=tip, action_name=fn)
            b.add_css_class('zb-navitem')
            b.add_css_class('zb-navutil')
            box.append(b)
            self.btns['_' + name] = b
        self._sync = False

    def go(self, name):
        if self._sync:
            return
        if name in self.win.pages:
            self.win.stack.set_visible_child_name(name)

    def sync(self, name):
        b = self.btns.get(name)
        if b and not b.get_active():
            self._sync = True
            b.set_active(True)
            self._sync = False

    def dot(self, name, kind):
        d = self.dots.get(name)
        if not d:
            return
        for c in ('dot-rec', 'dot-crit', 'dot-warn', 'dot-info', 'dot-accent'):
            d.remove_css_class(c)
        if kind:
            d.add_css_class(f'dot-{kind}')
        d.set_visible(bool(kind))


def group_box(title, extra=None):
    """dock group: title row (title, severity dot, summary / extra widget) + body"""
    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    outer.add_css_class('zb-group')
    tr = Gtk.Box(spacing=6)
    t = Gtk.Label(label=title, xalign=0)
    t.add_css_class('zb-group-title')
    tr.append(t)
    dot = Gtk.Box(valign=Gtk.Align.CENTER, visible=False)
    dot.add_css_class('zb-sevdot')
    tr.append(dot)
    summ = Gtk.Label(xalign=1, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
    summ.add_css_class('zb-group-summary')
    tr.append(summ)
    if extra is not None:
        tr.append(extra)
    outer.append(tr)
    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    outer.append(body)
    outer.title_row, outer.body, outer.dot, outer.summary = tr, body, dot, summ
    return outer


def seg(labels, cb=None, toggle=False):
    box = Gtk.Box(spacing=0, homogeneous=True)
    box.add_css_class('zb-seg')
    btns = []
    first = None
    for lab in labels:
        b = Gtk.ToggleButton(label=lab) if toggle else Gtk.Button(label=lab)
        if toggle:
            if first:
                b.set_group(first)
            else:
                first = b
        if cb:
            b.connect('toggled' if toggle else 'clicked', lambda bb, l=lab: (not toggle or bb.get_active()) and cb(l))
        box.append(b)
        btns.append(b)
    box.btns = btns
    return box


def unparent(w):
    p = w.get_parent()
    if p is not None:
        if isinstance(p, Gtk.Box):
            p.remove(w)
        else:
            w.unparent()
    return w
