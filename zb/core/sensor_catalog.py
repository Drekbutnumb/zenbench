"""Sensor catalogue (base spec §3.3): one entry per readable value. Each has a plain-language tooltip
(what it is + how to read it) and its source. Dynamic entries (per core / thread / disk / interface) are created
from what the machine actually has. No GTK."""

# (category, default_open, tier)
CATEGORIES = [('Pinned', True, 'fast'), ('Temperatures', True, 'fast'), ('Throttling', True, 'fast'),
              ('Power', False, 'fast'), ('Power limits', False, 'slow'), ('Clocks', False, 'fast'),
              ('CPU usage', False, 'fast'), ('Voltage', False, 'fast'), ('C-states', False, 'fast'),
              ('Fans and cooling', False, 'fast'), ('iGPU', False, 'fast'), ('Memory', False, 'fast'),
              ('Storage', False, 'slow'), ('Battery and charger', False, 'slow'), ('Network', False, 'fast'),
              ('System info', False, 'static'), ('Not available on this laptop', False, 'static')]
GROUP_OF = {'Temperatures': ['temps'], 'Throttling': ['throttle', 'temps'], 'Power': ['power'],
            'Power limits': ['limits'], 'Clocks': ['threads'], 'Voltage': ['threads'], 'C-states': ['cstates'],
            'Storage': ['nvme'], 'iGPU': ['power']}


def S(id, cat, name, tip, unit='', prec=0, src='', warn=None, crit=None, kind='num'):
    return {'id': id, 'cat': cat, 'name': name, 'tip': tip, 'unit': unit, 'prec': prec, 'src': src, 'warn': warn,
            'crit': crit, 'kind': kind}


STATIC = [
    S('t.cpu_ec', 'Temperatures', 'CPU (EC sensor)', 'The temperature the embedded controller uses for the fans. Above 90 °C is hot.',
      '°C', 0, 'EC', 90, 97),
    S('t.board', 'Temperatures', 'Board (EC sensor)', 'Motherboard temperature near the CPU. Rises slowly with sustained load.',
      '°C', 0, 'EC', 65, 75),
    S('t.pkg', 'Temperatures', 'CPU package', 'Hottest point of the CPU package as the CPU itself reports it.', '°C', 0, 'MSR 0x1B1', 90, 97),
    S('t.hot', 'Temperatures', 'Hottest core', 'The hottest single core right now.', '°C', 0, 'MSR 0x19C', 90, 97),
    S('t.avg', 'Temperatures', 'Core average', 'Average of all core temperatures.', '°C', 1, 'MSR 0x19C', 85, 95),
    S('t.pmax', 'Temperatures', 'P-cores max', 'Hottest performance core.', '°C', 0, 'MSR 0x19C', 90, 97),
    S('t.emax', 'Temperatures', 'E-cores max', 'Hottest efficiency core.', '°C', 0, 'MSR 0x19C', 90, 97),
    S('t.margin', 'Temperatures', 'Distance to throttle point', 'How many degrees before the CPU starts to slow itself down. '
      'Under 5 °C means throttling is near.', '°C', 0, 'TjMax − offset − hottest', None, None, kind='margin'),
    S('thr.any', 'Throttling', 'Anything limiting the CPU right now', 'Yes when at least one limit reason below is active.',
      '', 0, 'MSR 0x64F', kind='bool'),
    S('thr.seen', 'Throttling', 'Limit reasons seen since boot', 'Every limiter that has acted at least once since the laptop started.',
      '', 0, 'MSR 0x64F log bits', kind='text'),
    S('thr.igpu', 'Throttling', 'iGPU limit reasons', 'What is limiting the integrated graphics right now.', '', 0, 'MSR 0x6B0', kind='text'),
    S('thr.ring', 'Throttling', 'Ring limit reasons', 'What is limiting the ring (cache) clock right now.', '', 0, 'MSR 0x6B1', kind='text'),
    S('thr.pkg_events_s', 'Throttling', 'Kernel package throttle events', 'Thermal throttle events counted by the kernel, per second.',
      '/s', 2, 'thermal_throttle', 0.01, 1),
    S('p.pkg', 'Power', 'CPU package', 'Total CPU power (cores + iGPU + uncore).', 'W', 1, 'RAPL'),
    S('p.core', 'Power', 'Cores (P + E)', 'Power of all CPU cores together.', 'W', 1, 'RAPL core'),
    S('p.gpu', 'Power', 'iGPU', 'Power of the integrated graphics.', 'W', 1, 'RAPL uncore'),
    S('p.psys', 'Power', 'Platform total (PSys)', 'Whole-platform power if the firmware reports it.', 'W', 1, 'RAPL psys'),
    S('p.rest', 'Power', 'Rest of package', 'Package power minus cores and iGPU (ring, memory controller…).', 'W', 1, 'derived'),
    S('p.pl1pct', 'Power', 'Package vs PL1', 'Package power as a share of the sustained limit.', '%', 0, 'derived', 95, 101),
    S('p.pl2pct', 'Power', 'Package vs PL2', 'Package power as a share of the burst limit.', '%', 0, 'derived', 95, 101),
    S('l.eff_pl1', 'Power limits', 'Effective PL1', 'Sustained limit in force (the lower of the two zones).', 'W', 0, 'powercap'),
    S('l.eff_pl2', 'Power limits', 'Effective PL2', 'Burst limit in force (the lower of the two zones).', 'W', 0, 'powercap'),
    S('l.msr_pl1', 'Power limits', 'MSR PL1', 'Sustained limit in the CPU register.', 'W', 0, 'MSR 0x610'),
    S('l.msr_tau', 'Power limits', 'MSR tau', 'How long the CPU may average above PL1.', 's', 0, 'MSR 0x610'),
    S('l.msr_pl2', 'Power limits', 'MSR PL2', 'Burst limit in the CPU register.', 'W', 0, 'MSR 0x610'),
    S('l.lock', 'Power limits', 'Lock bit', 'Yes means the firmware locked the register until reboot.', '', 0, 'MSR 0x610', kind='bool'),
    S('l.pl4', 'Power limits', 'PL4', 'Instantaneous peak limit.', 'W', 0, 'MSR 0x601'),
    S('l.tdp', 'Power limits', 'TDP', 'Intel base power of this CPU.', 'W', 0, 'MSR 0x614'),
    S('l.mmio_pl1', 'Power limits', 'MMIO PL1', 'Sustained limit in the second (MMIO) zone.', 'W', 0, 'intel-rapl-mmio'),
    S('l.mmio_pl2', 'Power limits', 'MMIO PL2', 'Burst limit in the second (MMIO) zone.', 'W', 0, 'intel-rapl-mmio'),
    S('c.ring', 'Clocks', 'Ring / uncore', 'Clock of the shared cache ring.', 'MHz', 0, 'MSR 0x621'),
    S('c.avg_eff', 'Clocks', 'Average effective', 'Average real clock over all threads, idle time included.', 'MHz', 0, 'APERF/MPERF'),
    S('c.max_act', 'Clocks', 'Max active clock', 'Highest clock any thread ran at while busy.', 'MHz', 0, 'APERF/MPERF'),
    S('u.total', 'CPU usage', 'Total', 'Share of all CPU time that was busy.', '%', 0, '/proc/stat', 90, None),
    S('u.user', 'CPU usage', 'User', 'Busy time spent in apps.', '%', 0, '/proc/stat'),
    S('u.system', 'CPU usage', 'System', 'Busy time spent in the kernel.', '%', 0, '/proc/stat'),
    S('u.iowait', 'CPU usage', 'I/O wait', 'Time waiting for the disk. High values mean the disk is the bottleneck.', '%', 0, '/proc/stat', 10, 30),
    S('u.load1', 'CPU usage', 'Load 1 min', 'Average number of tasks wanting the CPU.', '', 2, '/proc/loadavg'),
    S('u.psi_cpu', 'CPU usage', 'CPU pressure', 'Share of time tasks waited for a CPU.', '%', 1, '/proc/pressure/cpu', 20, 50),
    S('u.psi_io', 'CPU usage', 'I/O pressure', 'Share of time tasks waited for I/O.', '%', 1, '/proc/pressure/io', 10, 30),
    S('v.max', 'Voltage', 'Max core VID', 'Highest voltage any core requested.', 'V', 3, 'MSR 0x198', 1.35, 1.45),
    S('v.avg', 'Voltage', 'Average core VID', 'Average requested voltage.', 'V', 3, 'MSR 0x198'),
    S('f.f1', 'Fans and cooling', 'Fan 1', 'CPU fan speed.', 'rpm', 0, 'EC'),
    S('f.f2', 'Fans and cooling', 'Fan 2', 'Second fan speed.', 'rpm', 0, 'EC'),
    S('f.zc_rpm', 'Fans and cooling', 'ZenCool blower', 'External blower speed.', 'rpm', 0, 'ZenCool'),
    S('f.zc_duty', 'Fans and cooling', 'ZenCool duty', 'External blower drive.', '%', 0, 'ZenCool'),
    S('f.policy', 'Fans and cooling', 'ASUS thermal policy', 'Firmware fan policy (0 default, 1 overboost, 2 silent).', '', 0, 'asus-nb-wmi', kind='text'),
    S('f.profile', 'Fans and cooling', 'Platform profile', 'ACPI platform profile.', '', 0, 'acpi', kind='text'),
    S('g.act', 'iGPU', 'Actual clock', 'Integrated graphics clock right now.', 'MHz', 0, 'drm'),
    S('g.rc6', 'iGPU', 'Idle (RC6)', 'Share of time the iGPU was asleep.', '%', 0, 'drm'),
    S('m.used', 'Memory', 'Used', 'RAM in use, page cache excluded.', 'GB', 1, '/proc/meminfo'),
    S('m.avail', 'Memory', 'Available', 'RAM available without swapping. Under 1 GB is critical.', 'GB', 1, '/proc/meminfo', 2, 1),
    S('m.swap', 'Memory', 'Swap used', 'Memory moved to disk.', 'GB', 2, '/proc/meminfo'),
    S('m.psi', 'Memory', 'Pressure (some)', 'Share of time tasks waited for memory.', '%', 1, '/proc/pressure/memory', 10, 40),
    S('b.pct', 'Battery and charger', 'Level', 'Battery charge.', '%', 0, 'power_supply'),
    S('b.w', 'Battery and charger', 'Power', 'Charge or discharge power.', 'W', 1, 'power_supply'),
    S('b.health', 'Battery and charger', 'Health', 'Full capacity compared with new.', '%', 0, 'power_supply', None, None),
    S('b.cycles', 'Battery and charger', 'Cycle count', 'Full charge cycles so far.', '', 0, 'power_supply'),
    S('b.limit', 'Battery and charger', 'Charge limit', 'Charging stops at this level.', '%', 0, 'power_supply'),
    S('b.usbc_w', 'Battery and charger', 'USB-C contract', 'Power the charger negotiated.', 'W', 0, 'power_supply'),
    S('s.kernel', 'System info', 'Kernel', 'Linux kernel version.', '', 0, 'uname', kind='text'),
    S('s.bios', 'System info', 'BIOS version', 'Firmware version. The EC addresses ZenBench uses were verified on 311.', '', 0, 'dmi', kind='text'),
    S('s.cpu', 'System info', 'CPU model', 'Processor model.', '', 0, 'cpuinfo', kind='text'),
    S('s.governor', 'System info', 'Governor', 'cpufreq governor.', '', 0, 'cpufreq', kind='text'),
    S('s.epp', 'System info', 'Energy preference (EPP)', 'What the CPU favours: performance or saving power.', '', 0, 'cpufreq', kind='text'),
    S('s.tjmax', 'System info', 'TjMax', 'Highest temperature the CPU allows.', '°C', 0, 'MSR 0x1A2'),
    S('s.tcc', 'System info', 'Throttle offset', 'Degrees below TjMax where throttling starts.', '°C', 0, 'sysfs tcc_offset'),
]

NOT_AVAILABLE = [('Per-core power', 'the CPU only reports power for all cores together'),
                 ('P-core / E-core power split', 'no separate RAPL domains on this CPU'),
                 ('Measured Vcore', 'no voltage sensor is exposed; VID is the requested voltage'),
                 ('VR current', 'the voltage regulator does not report current'),
                 ('DRAM temperature', 'LPDDR5 on this board has no readable sensor'),
                 ('Laptop fan duty', 'the EC only offers full / auto on the verified registers'),
                 ('iGPU voltage', 'not exposed by the driver'),
                 ('Motherboard / VRM temperatures', 'only the ZenCool probes measure the VRM area')]


def dynamic(cores=(), threads=(), disks=(), nets=(), zones=(), hwmon=()):
    out = []
    for key in cores:
        out.append(S(f't.core.{key}', 'Temperatures', f'Core {key}', f'Temperature of core {key}.', '°C', 0, 'MSR 0x19C', 90, 97))
        out.append(S(f'v.core.{key}', 'Voltage', f'Core {key} VID', f'Voltage requested by core {key}.', 'V', 3, 'MSR 0x198'))
    for t in threads:
        out.append(S(f'c.thr.{t}', 'Clocks', f'Thread {t} effective', 'Real clock of this thread, idle time included.', 'MHz', 0, 'APERF/MPERF'))
        out.append(S(f'u.thr.{t}', 'CPU usage', f'Thread {t}', 'Busy share of this thread.', '%', 0, '/proc/stat'))
    for d in disks:
        out += [S(f'd.{d}.r', 'Storage', f'{d} read', 'Read throughput.', 'MB/s', 1, '/sys/block'),
                S(f'd.{d}.w', 'Storage', f'{d} write', 'Write throughput.', 'MB/s', 1, '/sys/block'),
                S(f'd.{d}.busy', 'Storage', f'{d} active', 'Share of time the disk was busy.', '%', 0, '/sys/block', 80, 98)]
    for n in nets:
        out += [S(f'n.{n}.down', 'Network', f'{n} download', 'Received.', 'MB/s', 2, '/proc/net/dev'),
                S(f'n.{n}.up', 'Network', f'{n} upload', 'Sent.', 'MB/s', 2, '/proc/net/dev')]
    for z in zones:
        out.append(S(f'tz.{z}', 'Temperatures', z, 'ACPI thermal zone.', '°C', 0, '/sys/class/thermal', 85, 95))
    for h in hwmon:
        out.append(S(f'hw.{h}', 'Temperatures', h, 'hwmon temperature sensor.', '°C', 0, 'hwmon', 85, 95))
    return out


def level(entry, v):
    """0 ok, 1 warn, 2 crit"""
    if v is None or entry['kind'] != 'num':
        return 0
    w, c = entry['warn'], entry['crit']
    if entry['id'] == 'm.avail':
        return 2 if c is not None and v < c else 1 if w is not None and v < w else 0
    if c is not None and v >= c:
        return 2
    if w is not None and v >= w:
        return 1
    return 0
