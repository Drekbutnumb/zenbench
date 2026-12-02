"""First run: shows only when forced with a test root; 4 steps; skip; never again after."""
import os, sys
os.environ['ZENBENCH_FORCE_ONBOARDING'] = '1'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *


def reset(w):
    w.settings.set('ui.onboarded', False)
    w.settings.set('ui.onboarding_step', 0)
    from zb.ui import onboarding
    w.onboarding = onboarding.maybe_show(w)


steps = [(1, reset), (0.5, lambda w: check(w.onboarding is not None and w.onboarding.step == 0, 'welcome step shown')),
         (0.1, lambda w: w.onboarding.on_primary()),
         (0.5, lambda w: check(w.onboarding.step == 2, f'helper already running: step 2 skipped ({w.onboarding.step})')),
         (0.3, lambda w: shot('onb-where')),
         (0.1, lambda w: w.onboarding.on_primary()),
         (0.3, lambda w: w.onboarding.on_primary()),
         (0.3, lambda w: check('Nothing found' in w.onboarding.zc.get_text() or 'Found' in w.onboarding.zc.get_text(),
                               'ZenCool lookup reports: ' + w.onboarding.zc.get_text()[:40])),
         (0.1, lambda w: w.onboarding.on_primary()),
         (0.5, lambda w: check(w.settings.get('ui.onboarded') is True, 'finished and remembered')),
         ]
sys.exit(run(steps))
