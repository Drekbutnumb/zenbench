"""Every page fits 1440 x 868 (logical, 2x OLED minus the GNOME bar) with the dock open: min width/height of each page."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
from gi.repository import Gtk

PAGE_W = 1440 - 56 - 328 - 4          # rail + dock
PAGE_H = 868 - 46 - 134 - 4           # header + gauge rail block


def go(w):
    for n in ('log', 'sens', 'mem', 'sess', 'bench', 'cmp', 'lab', 'ctl', 'ai'):
        w.stack.set_visible_child_name(n)
    w.stack.set_visible_child_name('log')


def measure(w):
    for n, (wd, *_r) in w.pages.items():
        mw = wd.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
        mh = wd.measure(Gtk.Orientation.VERTICAL, -1)[0]
        check(mw <= PAGE_W and mh <= PAGE_H, f'{n}: min {mw} x {mh} (budget {PAGE_W} x {PAGE_H})')
    for nm, wd in (('nav', w.nav.box), ('vitals', w.vitals.box)):
        mh = wd.measure(Gtk.Orientation.VERTICAL, -1)[0]
        check(mh <= 868 - 46 - 134 if nm == 'nav' else True, f'{nm}: min height {mh}')
    for nm in ('ctl',):
        pass


sys.exit(run([(2, go), (2, measure)]))
