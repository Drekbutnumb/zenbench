"""Extended power range: off -> 75/90 caps; on -> 95/115; PL2 85 applies."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
from gi.repository import Gtk
open(os.environ['ZENBENCH_ROOT'] + '/sim/ac', 'w').write('1')


def pop(w):
    w.cust['pl1'][0].get_ancestor(Gtk.Popover).emit('show')


def caps(w):
    return tuple(w.cust[k][1].get_adjustment().get_upper() for k in ('pl1', 'pl2'))


steps = [(1, lambda w: w.settings.set('power.extended_range', False)), (0.3, pop),
         (0.3, lambda w: check(caps(w) == (75, 90), f'off: caps {caps(w)}')),
         (0.1, lambda w: w.settings.set('power.extended_range', True)), (0.3, pop),
         (0.3, lambda w: check(caps(w) == (95, 115), f'on: caps {caps(w)}')),
         (0.1, lambda w: w.settings.set('power.extended_range', False)),
         (0.1, lambda w: w.set_power_custom(75, 85, 448, 'test')),
         (2, lambda w: check('75 / 85 W' in w.pw_active.get_text(), 'PL2 85 applied: ' + w.pw_active.get_text())),
         (0.1, lambda w: w.set_profile('script', 'button'))]
sys.exit(run(steps))
