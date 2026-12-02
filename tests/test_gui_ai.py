"""AI page: off state, advise mode via helper, page renders live data, back to manual."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *


def sz(w):
    w.set_default_size(1440, 900)


def go_ai(w):
    w.stack.set_visible_child_name('ai')


steps = [(0.1, sz), (1, lambda w: w.ai_page._send_mode('manual')),          # earlier tests may leave the helper in AI mode
         ('until', (lambda w: w.ai_mode == 'manual', 10, 'start in manual')), (2, go_ai), (1, lambda w: shot('ai-off')),
         (0.1, lambda w: check(w.ai_page.stack.get_visible_child_name() == 'off', f'manual shows AI-off empty state ({w.ai_mode}, {w.ai_page.stack.get_visible_child_name()})')),
         (0.1, lambda w: w.ai_page.set_mode('advise')),
         ('until', (lambda w: w.ai_mode == 'advise', 10, 'helper accepted advise mode')),
         ('until', (lambda w: (w.ai_status or {}).get('state') is not None, 15, 'ai status arrives in samples')),
         (6, lambda w: shot('ai-on')),
         (0.1, lambda w: check(w.ai_page.stack.get_visible_child_name() == 'on', 'advise shows the live page')),
         (0.1, lambda w: check(bool(w.ai_page.now['job'].get_text()), 'job readout filled')),
         (0.1, lambda w: check(w.ai_chip_text().startswith('AI'), f'chip text: {w.ai_chip_text()}')),
         (0.1, lambda w: w.ai_page.set_mode('manual')),
         ('until', (lambda w: w.ai_mode == 'manual', 10, 'back to manual')),
         ]
sys.exit(run(steps))
