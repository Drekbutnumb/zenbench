"""Live fake sensors under ROOT for the ZenBench tests.

Control files (write them from a test):
  ROOT/sim/ac        1 = charger online, 0 = unplugged
  ROOT/sim/batmode   charge | assist (charger online but battery discharging)
  ROOT/sim/load      0..1 fixed load, or 'wave' (default)
"""
import os, sys, time, math, struct

R = sys.argv[1]
NP, NE = 6, 8                      # i7-12700H: 6 P-cores (12 threads) + 8 E-cores
CPUS = list(range(NP * 2 + NE))


def w(p, v):
    p = R + p
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + '.t', 'w') as f:
        f.write(str(v) + '\n')
    os.replace(p + '.t', p)


def rd(p, d=None):
    try:
        with open(R + p) as f:
            return f.read().strip()
    except OSError:
        return d


def msr_w(cpu, reg, val):
    with open(f'{R}/dev/cpu/{cpu}/msr', 'r+b') as f:
        f.seek(reg * 8)
        f.write(struct.pack('<Q', val))


# ---------------------------------------------------------------- static setup
for c in CPUS:
    w(f'/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq', 1200000)
    w(f'/sys/devices/system/cpu/cpufreq/policy{c}/energy_performance_preference', 'balance_performance')
    w(f'/sys/devices/system/cpu/cpufreq/policy{c}/energy_performance_available_preferences',
      'default performance balance_performance balance_power power')
    w(f'/sys/devices/system/cpu/cpufreq/policy{c}/scaling_governor', 'powersave')
    p = f'{R}/dev/cpu/{c}/msr'
    if not os.path.exists(p) or os.path.getsize(p) < 0x800 * 8:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f:
            f.write(b'\0' * 0x800 * 8)
w('/sys/devices/cpu_core/cpus', f'0-{NP * 2 - 1}')
w('/sys/devices/cpu_atom/cpus', f'{NP * 2}-{len(CPUS) - 1}')
w('/sys/class/power_supply/AC0/type', 'Mains')
w('/sys/class/power_supply/BAT0/type', 'Battery')
if rd('/sys/class/power_supply/BAT0/charge_control_end_threshold') is None:
    w('/sys/class/power_supply/BAT0/charge_control_end_threshold', 100)
for z in ('intel-rapl-mmio:0', 'intel-rapl:0'):
    base = f'/sys/class/powercap/{z}'
    if rd(base + '/constraint_0_power_limit_uw') is None:
        w(base + '/constraint_0_power_limit_uw', 75000000)
        w(base + '/constraint_1_power_limit_uw', 90000000)
        w(base + '/constraint_0_time_window_us', 448000000)
w('/sys/class/powercap/intel-rapl:0/max_energy_range_uj', 262143328850)
w('/sys/class/hwmon/hwmon3/name', 'coretemp')
w('/sys/class/hwmon/hwmon5/name', 'asus')
if rd('/sys/class/hwmon/hwmon5/pwm1_enable') is None:
    w('/sys/class/hwmon/hwmon5/pwm1_enable', 2)
if rd('/sim/ac') is None:
    w('/sim/ac', 1)
if rd('/sim/batmode') is None:
    w('/sim/batmode', 'charge')
if rd('/sim/load') is None:
    w('/sim/load', 'wave')
if rd('/sim/ecram_37') is None:
    w('/sim/ecram_37', '0x8b')                     # fan 2 control byte: 0x8B auto, 0xCB full (bit 0x40)
for c in CPUS:
    msr_w(c, 0xCE, 23 << 8)                         # MSR_PLATFORM_INFO: base ratio 23 = 2300 MHz
    msr_w(c, 0x1A2, 100 << 16)                      # TjMax 100 °C
ctr = {c: [0, 0] for c in CPUS}                     # APERF, MPERF
BASE_HZ = 2300e6
if rd('/sim/kmsg') is None:
    w('/sim/kmsg', '6,100,1000,-;Linux version 7.0.0 (sim)')

# throttle point file (the user's script sets offset 2)
os.makedirs(R + '/sys/bus/pci/devices/0000:00:04.0', exist_ok=True)
w('/sys/bus/pci/devices/0000:00:04.0/tcc_offset_degree_celsius', 2)
# fake power-profile-auto: same zones/values as the user's real script
script = R + '/usr/local/bin/power-profile-auto'
os.makedirs(os.path.dirname(script), exist_ok=True)
with open(script, 'w') as f:
    f.write(f'''#!/bin/bash
R="{R}"
if [ "$(cat $R/sys/class/power_supply/AC0/online)" = 1 ]; then P1=75; P2=90; T=448; M=performance
else P1=15; P2=25; T=56; M=power-saver; fi
for z in intel-rapl-mmio:0 intel-rapl:0; do
  echo $((P2*1000000)) > $R/sys/class/powercap/$z/constraint_1_power_limit_uw
  echo $((P1*1000000)) > $R/sys/class/powercap/$z/constraint_0_power_limit_uw
  echo $((T*1000000))  > $R/sys/class/powercap/$z/constraint_0_time_window_us
done
echo 2 > $R/sys/bus/pci/devices/0000:00:04.0/tcc_offset_degree_celsius
echo "$(date +%T) $M PL1=$P1 PL2=$P2 TAU=$T" >> $R/sim/script-runs.log
echo "power-profile-auto: $M PL1=$P1 PL2=$P2 TAU=$T"
''')
os.chmod(script, 0o755)

# fake processes for per-app memory (PSS) + one iGPU (DRM) client
PROCS = [(2101, 'chrome', '/opt/google/chrome/chrome', 900_000), (2102, 'chrome', '/opt/google/chrome/chrome', 650_000),
         (2103, 'chrome', '/opt/google/chrome/chrome', 450_000), (3001, 'qemu-system-x86', '/opt/android/emulator/qemu/linux-x86_64/qemu-system-x86_64', 2_300_000),
         (4001, 'node', '/usr/bin/node', 520_000), (4002, 'node', '/usr/bin/node', 310_000),
         (5001, 'postgres', '/usr/lib/postgresql/16/bin/postgres', 180_000), (6001, 'gnome-shell', '/usr/bin/gnome-shell', 420_000)]
for pid, comm, exe, pss in PROCS:
    w(f'/proc/{pid}/comm', comm)
    lp = f'{R}/proc/{pid}/exe'
    if not os.path.lexists(lp):
        os.symlink(exe, lp)
    w(f'/proc/{pid}/smaps_rollup', f'00400000-7fff [rollup]\nRss: {pss + 50000} kB\nPss: {pss} kB\nSwapPss: {pss // 50} kB\n')
os.makedirs(f'{R}/proc/2103/fd', exist_ok=True)
if not os.path.lexists(f'{R}/proc/2103/fd/31'):
    os.symlink('/dev/dri/renderD128', f'{R}/proc/2103/fd/31')
w('/proc/2103/fdinfo/31', 'pos: 0\ndrm-driver: i915\ndrm-client-id: 77\ndrm-total-system0: 389120 KiB\ndrm-resident-system0: 262144 KiB\n')
if rd('/sim/memused') is None:
    w('/sim/memused', 9.5)
if rd('/sim/swapping') is None:
    w('/sim/swapping', 0)
vm = {'pswpin': 1000, 'pswpout': 2000, 'pgmajfault': 5000, 'oom_kill': 0}

# ---------------------------------------------------------------- live loop
e = 0
t0 = time.time()
tl = time.monotonic()
stat = {}
PLANT = None
while True:
    t = time.time() - t0
    now = time.monotonic()
    dtick, tl = now - tl, now
    lm = rd('/sim/load', 'wave')
    try:
        load = 0.5 + 0.5 * math.sin(t / 5) if lm == 'wave' else float(lm)
    except ValueError:                      # file caught mid-write
        load = 0.5
    watts = 6 + 48 * load
    plant_on = rd('/sim/plant', '0') == '1'
    if plant_on:                               # plant mode: watts/temps/limits from the thermal plant (tests/plant.py)
        if PLANT is None:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            from plant import Plant
            PLANT = Plant(seed=3, **({'ec_rule': 'sustain', 'batt_model': True, 'knee_w': 96, 'knee_slope': 0.004}
                                     if rd('/sim/plant_d', '0') == '1' else {}))
        def zr(f):
            try:
                return int(rd('/sys/class/powercap/intel-rapl-mmio:0/' + f)) / 1e6
            except (TypeError, ValueError):
                return None
        ts = float(rd('/sim/timescale', '1') or 1)
        ps = PLANT.step(max(0.05, dtick) * ts, zr('constraint_0_power_limit_uw') or 75, zr('constraint_1_power_limit_uw') or 90,
                        zr('constraint_0_time_window_us') or 448, load * 110, threads=20,
                        fan1=rd('/sys/class/hwmon/hwmon5/pwm1_enable') == '0')
        watts = ps['P']
        w('/sim/plant_T', round(ps['T_exact'], 2))
    e = (e + int(watts * dtick * 1e6)) % 262143328851 if plant_on else (e + int(watts * 0.25e6)) % 262143328851
    w('/sys/class/powercap/intel-rapl:0/energy_uj', e)
    w('/sim/ec_cpu_temp', hex(int(ps['T'])) if plant_on else hex(int(45 + 52 * load)))
    w('/sim/ec_board_temp', hex(int(38 + 15 * load)))
    for c in CPUS:
        pcore = c < NP * 2
        mhz = (1200 + (3500 if pcore else 2300) * load) + (c % 3) * 25
        w(f'/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq', int(mhz * 1000))
        vid = 0.70 + 0.55 * load if pcore else 0.68 + 0.40 * load
        ratio = int(mhz / 100)
        msr_w(c, 0x198, (int(vid * 8192) << 32) | (ratio << 8))
        busy = min(1.0, 0.05 + load * (1.0 if pcore else 0.7))
        ctr[c][0] += int(dtick * busy * mhz * 1e6)   # APERF counts at the real clock while busy
        ctr[c][1] += int(dtick * busy * BASE_HZ)      # MPERF counts at base clock while busy
        msr_w(c, 0xE8, ctr[c][0])
        msr_w(c, 0xE7, ctr[c][1])
        st = stat.setdefault(c, [0, 0])
        st[0] += int(dtick * 100 * busy)        # user jiffies
        st[1] += int(dtick * 100 * (1 - busy))  # idle jiffies
    bits = (1 << 10 if load > 0.75 else 0) | (1 << 1 if load > 0.93 else 0) | \
           (1 << 11 if 0.6 < load < 0.75 else 0) | (1 << 12 if 0.3 < load < 0.6 else 0)
    if plant_on:
        bits = sum(1 << b for b, n in ((0, 'EC-PROCHOT'), (1, 'THERMAL'), (6, 'VR-HOT'), (10, 'PL1'), (11, 'PL2'))
                   if ps['lim'].get(n))
    msr_w(0, 0x64F, bits)
    ac = rd('/sim/ac', '1') == '1'
    mode = rd('/sim/batmode', 'charge')
    w('/sys/class/power_supply/AC0/online', int(ac))
    if ac and mode == 'charge':
        w('/sys/class/power_supply/BAT0/status', 'Charging')
        w('/sys/class/power_supply/BAT0/power_now', int((12 + 6 * load) * 1e6))
    else:
        w('/sys/class/power_supply/BAT0/status', 'Discharging')
        w('/sys/class/power_supply/BAT0/power_now', int((8 + 14 * load) * 1e6))
    w('/sys/class/power_supply/BAT0/capacity', 77)
    if plant_on and PLANT.p.get('batt_model') and ac:          # Amendment D: the battery helps the charger
        w('/sys/class/power_supply/BAT0/capacity', int(PLANT.batt))
        if ps.get('bat_w', 0) > 1:
            w('/sys/class/power_supply/BAT0/status', 'Discharging')
            w('/sys/class/power_supply/BAT0/power_now', int(ps['bat_w'] * 1e6))
    full = rd('/sys/class/hwmon/hwmon5/pwm1_enable') == '0'
    w('/sys/class/hwmon/hwmon5/fan1_input', 6200 if full else int(2000 + 3000 * load))
    w('/sim/ec_rtah0', 7600 if full else int(2000 + 3000 * load))
    try:
        f2full = int(rd('/sim/ecram_37', '0x8b'), 16) & 0x40
    except ValueError:
        f2full = 0
    w('/sim/ec_rtah1', 7400 if f2full else (0 if load < 0.3 else int(1800 + 2500 * load)))
    if plant_on:                               # the plant's own fan speeds (they drive its cooling)
        w('/sys/class/hwmon/hwmon5/fan1_input', int(ps.get('fan1_rpm') or 0))
        w('/sim/ec_rtah0', int(ps.get('fan1_rpm') or 0))
        w('/sim/ec_rtah1', int(ps.get('fan2_rpm') or 0))
    # memory
    tot = 15.4
    used = float(rd('/sim/memused', '9.5')) + 0.2 * math.sin(t / 3)
    swp = rd('/sim/swapping', '0') == '1'
    if swp:
        vm['pswpin'] += 600; vm['pswpout'] += 900; vm['pgmajfault'] += 120
    else:
        vm['pgmajfault'] += 2
    if os.path.exists(R + '/sim/oom'):
        vm['oom_kill'] += 1; os.unlink(R + '/sim/oom')
    kb = lambda gb: int(gb * 1048576)
    w('/proc/meminfo', f'MemTotal: {kb(tot)} kB\nMemFree: {kb(max(0.2, tot - used - 3))} kB\nMemAvailable: {kb(tot - used)} kB\n'
      f'Buffers: {kb(0.2)} kB\nCached: {kb(min(3.5, max(0.3, tot - used - 0.5)))} kB\nSwapTotal: {kb(4)} kB\n'
      f'SwapFree: {kb(4 - (2.1 if swp else 0.3))} kB\nDirty: 2048 kB\nShmem: {kb(0.6)} kB\nCommitted_AS: {kb(used * 1.6)} kB\n')
    w('/proc/vmstat', '\n'.join(f'{k} {v}' for k, v in vm.items()))
    ps = 28.0 if swp else 0.0
    w('/proc/pressure/memory', f'some avg10={ps:.2f} avg60=1.00 avg300=0.50 total=1\nfull avg10={ps / 3:.2f} avg60=0.00 avg300=0.00 total=1')
    lines = ['cpu  0 0 0 0 0 0 0 0 0 0'] + [f'cpu{c} {v[0]} 0 0 {v[1]} 0 0 0 0 0 0' for c, v in sorted(stat.items())]
    w('/proc/stat', '\n'.join(lines) + '\nintr 0\n')
    time.sleep(0.25)
