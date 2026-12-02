"""User-side (no root) sensor readers for the Sensors page. Each reader is called only while its category is open
(or a sensor in it is pinned). Rates are computed from the previous call. No GTK."""
import os, glob, time

SYS = os.environ.get('ZENBENCH_ROOT', '')


def rd(p):
    try:
        with open(SYS + p) as f:
            return f.read().strip()
    except OSError:
        return None


def rdi(p):
    v = rd(p)
    try:
        return int(v) if v is not None else None
    except ValueError:
        return None


class UserSensors:
    def __init__(self):
        self.prev = {}

    def rate(self, key, value, now):
        p = self.prev.get(key)
        self.prev[key] = (now, value)
        if p is None or value is None or p[1] is None or now <= p[0]:
            return None
        d = value - p[1]
        return d / (now - p[0]) if d >= 0 else None

    # ---- temperatures
    def thermal_zones(self):
        out = {}
        for z in sorted(glob.glob(SYS + '/sys/class/thermal/thermal_zone*')):
            z = z[len(SYS):]
            t, v = rd(z + '/type'), rdi(z + '/temp')
            if t and v is not None and -40000 < v < 150000:
                out[f'{t} ({os.path.basename(z)})'] = v / 1000.0
        return out

    def hwmon_temps(self):
        out = {}
        for h in sorted(glob.glob(SYS + '/sys/class/hwmon/hwmon*')):
            h = h[len(SYS):]
            name = rd(h + '/name') or os.path.basename(h)
            if name in ('coretemp',):
                continue                       # the helper's MSR temps are better
            for f in sorted(glob.glob(SYS + h + '/temp*_input')):
                f = f[len(SYS):]
                v = rdi(f)
                if v is None:
                    continue
                lab = rd(f.replace('_input', '_label')) or os.path.basename(f).replace('_input', '')
                out[f'{name} {lab}'] = v / 1000.0
        return out

    # ---- CPU usage
    def cpu_usage(self, now):
        txt = rd('/proc/stat') or ''
        out = {'threads': {}}
        ctx = intr = None
        for line in txt.splitlines():
            p = line.split()
            if not p:
                continue
            if p[0].startswith('cpu'):
                try:
                    v = [int(x) for x in p[1:9]]
                except ValueError:
                    continue
                tot, idle = sum(v), v[3] + v[4]
                prev = self.prev.get('stat:' + p[0])
                self.prev['stat:' + p[0]] = (tot, v)
                if prev and tot > prev[0]:
                    d = tot - prev[0]
                    dv = [a - b for a, b in zip(v, prev[1])]
                    busy = 100.0 * (d - dv[3] - dv[4]) / d
                    if p[0] == 'cpu':
                        out.update(total=busy, user=100.0 * (dv[0] + dv[1]) / d, system=100.0 * dv[2] / d,
                                   iowait=100.0 * dv[4] / d, irq=100.0 * (dv[5] + dv[6]) / d)
                    else:
                        out['threads'][int(p[0][3:])] = busy
            elif p[0] == 'ctxt':
                ctx = int(p[1])
            elif p[0] == 'intr':
                intr = int(p[1])
        out['ctxt_s'] = self.rate('ctxt', ctx, now)
        out['intr_s'] = self.rate('intr', intr, now)
        la = (rd('/proc/loadavg') or '').split()
        if len(la) >= 4:
            out['load1'], out['load5'] = float(la[0]), float(la[1])
            out['runnable'] = int(la[3].split('/')[0])
        for k in ('cpu', 'io'):
            line = (rd(f'/proc/pressure/{k}') or '').splitlines()
            if line:
                try:
                    out[f'psi_{k}'] = float(line[0].split()[1].split('=')[1])
                except (IndexError, ValueError):
                    pass
        return out

    def throttle_counters(self, now):
        out = {}
        pk = rdi('/sys/devices/system/cpu/cpu0/thermal_throttle/package_throttle_count')
        out['pkg_events'] = pk
        out['pkg_events_s'] = self.rate('pkgthr', pk, now)
        tot = 0
        for f in glob.glob(SYS + '/sys/devices/system/cpu/cpu*/thermal_throttle/core_throttle_count'):
            v = rdi(f[len(SYS):])
            tot += v or 0
        out['core_events'] = tot
        out['core_events_s'] = self.rate('corethr', tot, now)
        return out

    def cooling_devices(self):
        out = {}
        for c in sorted(glob.glob(SYS + '/sys/class/thermal/cooling_device*')):
            c = c[len(SYS):]
            t, cur, mx = rd(c + '/type'), rdi(c + '/cur_state'), rdi(c + '/max_state')
            if t and cur is not None:
                out[f'{t} ({os.path.basename(c)})'] = f'{cur} / {mx}'
        return out

    # ---- iGPU
    def igpu(self):
        out = {}
        for card in sorted(glob.glob(SYS + '/sys/class/drm/card[0-9]')):
            c = card[len(SYS):]
            for k, f in (('act', 'gt_act_freq_mhz'), ('req', 'gt_cur_freq_mhz'), ('min', 'gt_min_freq_mhz'),
                         ('max', 'gt_max_freq_mhz'), ('boost', 'gt_boost_freq_mhz'), ('rp0', 'gt_RP0_freq_mhz'),
                         ('rpn', 'gt_RPn_freq_mhz')):
                v = rdi(f'{c}/{f}')
                if v is not None:
                    out[k] = v
            rc6 = rdi(f'{c}/power/rc6_residency_ms') or rdi(f'{c}/gt/gt0/rc6_residency_ms')
            if rc6 is not None:
                r = self.rate('rc6', rc6, time.monotonic())
                out['rc6_pct'] = min(100.0, r / 10.0) if r is not None else None
            if out:
                break
        return out

    # ---- fans/platform
    def platform(self):
        return {'thermal_policy': rd('/sys/devices/platform/asus-nb-wmi/throttle_thermal_policy'),
                'fan_boost': rd('/sys/devices/platform/asus-nb-wmi/fan_boost_mode'),
                'platform_profile': rd('/sys/firmware/acpi/platform_profile'),
                'governor': rd('/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor'),
                'epp': rd('/sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference'),
                'driver': rd('/sys/devices/system/cpu/cpu0/cpufreq/scaling_driver'),
                'hwp_boost': rd('/sys/devices/system/cpu/intel_pstate/hwp_dynamic_boost'),
                'no_turbo': rd('/sys/devices/system/cpu/intel_pstate/no_turbo'),
                'max_perf_pct': rd('/sys/devices/system/cpu/intel_pstate/max_perf_pct'),
                'min_perf_pct': rd('/sys/devices/system/cpu/intel_pstate/min_perf_pct')}

    # ---- storage
    def block(self, now):
        out = {}
        for d in sorted(glob.glob(SYS + '/sys/block/*')):
            n = os.path.basename(d)
            if n.startswith(('loop', 'ram', 'zram', 'dm-')):
                continue
            st = (rd(f'/sys/block/{n}/stat') or '').split()
            if len(st) < 11:
                continue
            rs, ws, io_ms, rio, wio = int(st[2]), int(st[6]), int(st[9]), int(st[0]), int(st[4])
            r = self.rate(f'{n}:r', rs, now)
            w = self.rate(f'{n}:w', ws, now)
            busy = self.rate(f'{n}:io', io_ms, now)
            iops = self.rate(f'{n}:iops', rio + wio, now)
            out[n] = {'read_mbs': r * 512 / 1e6 if r is not None else None, 'write_mbs': w * 512 / 1e6 if w is not None else None,
                      'iops': iops, 'active_pct': min(100.0, busy / 10.0) if busy is not None else None,
                      'model': (rd(f'/sys/block/{n}/device/model') or '').strip()}
        return out

    # ---- battery
    def battery(self):
        out = {}
        bats = sorted(glob.glob(SYS + '/sys/class/power_supply/BAT*'))
        if bats:
            b = bats[0][len(SYS):]
            g = lambda k: rdi(f'{b}/{k}')
            out = {'status': rd(f'{b}/status'), 'pct': g('capacity'), 'v': (g('voltage_now') or 0) / 1e6 or None,
                   'a': (g('current_now') or 0) / 1e6 or None, 'w': (g('power_now') or 0) / 1e6 or None,
                   'wh_now': (g('energy_now') or 0) / 1e6 or None, 'wh_full': (g('energy_full') or 0) / 1e6 or None,
                   'wh_design': (g('energy_full_design') or 0) / 1e6 or None, 'cycles': g('cycle_count'),
                   'limit': g('charge_control_end_threshold'), 'model': rd(f'{b}/model_name')}
            if out['w'] is None and out['v'] and out['a']:
                out['w'] = out['v'] * out['a']
            if out['wh_full'] and out['wh_design']:
                out['health_pct'] = 100.0 * out['wh_full'] / out['wh_design']
            if out['w'] and out['wh_now'] and out['status'] == 'Discharging':
                out['time_to_empty_h'] = out['wh_now'] / out['w']
        for p in sorted(glob.glob(SYS + '/sys/class/power_supply/*')):
            p = p[len(SYS):]
            t = rd(p + '/type')
            if t == 'Mains':
                out['ac_online'] = rd(p + '/online') == '1'
            elif t and t.startswith('USB'):
                v, a = rdi(p + '/voltage_max'), rdi(p + '/current_max')
                out['usbc'] = {'v': v / 1e6 if v else None, 'a': a / 1e6 if a else None,
                               'w': v * a / 1e12 if v and a else None, 'type': rd(p + '/usb_type')}
        return out

    # ---- network
    def network(self, now):
        out = {}
        for line in (rd('/proc/net/dev') or '').splitlines()[2:]:
            name, _, rest = line.partition(':')
            name = name.strip()
            if not name or name == 'lo' or name.startswith(('docker', 'veth', 'br-', 'virbr')):
                continue
            p = rest.split()
            if len(p) < 9:
                continue
            rx, tx = int(p[0]), int(p[8])
            r, t = self.rate(f'net:{name}:rx', rx, now), self.rate(f'net:{name}:tx', tx, now)
            out[name] = {'down_mbs': r / 1e6 if r is not None else None, 'up_mbs': t / 1e6 if t is not None else None}
        return out

    # ---- system
    def system(self):
        up = (rd('/proc/uptime') or '0').split()
        return {'kernel': os.uname().release, 'uptime_h': float(up[0]) / 3600 if up else None,
                'bios': rd('/sys/class/dmi/id/bios_version'), 'product': rd('/sys/class/dmi/id/product_name'),
                'cpu_model': next((l.split(':', 1)[1].strip() for l in (rd('/proc/cpuinfo') or '').splitlines()
                                   if l.startswith('model name')), None),
                'microcode': next((l.split(':', 1)[1].strip() for l in (rd('/proc/cpuinfo') or '').splitlines()
                                   if l.startswith('microcode')), None)}
