"""Ctrl+K palette: filters, runs a command (page switch), closes."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
from zb.ui import palette


def go(w):
    w.stack.set_visible_child_name('log')
    palette.open_palette(w)


def typ(w):
    d, e, lb, run = w.palette
    e.set_text('go to sensors')


def sel(w):
    d, e, lb, run = w.palette
    vis = []
    i = 0
    while (r := lb.get_row_at_index(i)) is not None:
        if r.get_mapped():
            vis.append(i)
        i += 1
    check(len(vis) == 1, f'filter leaves one row ({len(vis)})')
    shot('palette')
    e.emit('activate')


steps = [(2, go), (0.5, typ), (0.8, sel),
         (0.8, lambda w: check(w.stack.get_visible_child_name() == 'sens', 'Enter runs the command')),
         (0.1, lambda w: check(len(palette.commands(w)) > 30, f'{len(palette.commands(w))} commands'))]
sys.exit(run(steps))
