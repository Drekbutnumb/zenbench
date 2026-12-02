"""fan verdicts on the plant (Fan 2 full hurts), drift removal, A/B verdicts (no GTK)"""
import os, sys, random, math
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plant import Plant
from zb.core.ai.optimizer import fan_verdicts, abba, SETUPS
F = []
def check(c, m):
    print(('PASS ' if c else 'FAIL ') + m, flush=True)
    c or F.append(m)
def round_(pl, f1, f2, W=86):
    for _ in range(60):
        pl.step(1, W, W + 10, 448, 200, fan1=f1, fan2=f2)
    w0 = pl.work; temps = []
    for _ in range(60):
        s = pl.step(1, W, W + 10, 448, 200, fan1=f1, fan2=f2); temps.append(s['T'])
    return pl.work - w0, sum(temps) / len(temps)
hurts = 0
for seed in range(40):
    pl = Plant(seed=seed, degrade=1.0)
    for _ in range(1500):                     # sessions run fan rounds after the sustain plateau
        pl.step(1, 86, 96, 448, 200)
    rnd = random.Random(seed)
    blocks = []
    for b in range(3):
        order = list(SETUPS); rnd.shuffle(order)
        blk = {}
        for k in order:
            blk[k] = round_(pl, k[0] == 'full', k[1] == 'full')
        blocks.append(blk)
    v = fan_verdicts(blocks)
    hurts += v[('auto', 'full')][0] == 'hurts'
check(hurts >= 36, f'Fan 2 full marked "hurts" within 3 blocks on {hurts}/40 seeds (>= 90 %)')
v = fan_verdicts(blocks)
check(v[('full', 'auto')][0] in ('helps', 'no effect'), f"Fan 1 full: {v[('full', 'auto')]}")
# linear drift removed by blocks
blocks = []
for b in range(4):
    blocks.append({SETUPS[0]: (100 + 5 * b, 80 + b), SETUPS[1]: (100.2 + 5 * b, 80 + b)})
check(fan_verdicts(blocks)[SETUPS[1]][0] in ('no effect', 'not sure'), 'a slow drift does not create a verdict')
check(fan_verdicts([{SETUPS[0]: (100, 80), SETUPS[1]: (101, 79)}])[SETUPS[1]][0] == 'not sure', 'no verdict without enough blocks')
n = math.log(1 + 100 / 14000)
check(abba([14000, 14020], [14600, 14580], n)[0] == 'better', 'A/B better')
check(abba([14000, 14020], [14050, 14010], n)[0] == 'equivalent', 'A/B equivalent')
check(abba([14000, 14020], [13500, 13400], n)[0] == 'worse', 'A/B worse')
print('=== optimizer:', 'all passed' if not F else f'{len(F)} FAILED')
sys.exit(len(F))
