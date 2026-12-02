"""Small widget helpers."""
from zb.ui import HAVE_CAIRO  # noqa: F401  (pins GI versions)
from gi.repository import Gtk, Pango


def group(title):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
    box.add_css_class('group')
    t = Gtk.Label(label=title, xalign=0)
    t.add_css_class('gtitle')
    box.append(t)
    return box


def kv_grid(box, keys):
    g = Gtk.Grid(column_spacing=12, row_spacing=2)
    vals = {}
    for i, (k, label) in enumerate(keys):
        a = Gtk.Label(label=label, xalign=0, hexpand=True)
        a.add_css_class('k')
        b = Gtk.Label(label='n/a', xalign=1, ellipsize=Pango.EllipsizeMode.END)
        b.add_css_class('v')
        g.attach(a, 0, i, 1, 1)
        g.attach(b, 1, i, 1, 1)
        vals[k] = b
    box.append(g)
    return vals

