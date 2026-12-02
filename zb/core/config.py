"""config.json (unchanged format)."""
import os, json
from zb.core.common import HOME, CFG_DIR, CFG_FILE

DEFAULT_CFG = {
    'cinebench_dir': f'{HOME}/Downloads/cinebench-r23',
    'cinebench_exe': 'Cinebench.exe',
    'wine': 'wine',
    'phoronix_dir': f'{HOME}/Downloads/phoronix-test-suite',
    'geekbench_dir': f'{HOME}/Downloads/Geekbench-7.1.0-Linux',
    'blender_dir': f'{HOME}/Downloads/blender-benchmark',
    'interval': 'auto',          # sampling interval in seconds: 1, 2 or 5
    'tab': 'bench',           # last open tab
}
CFG_LABELS = [('cinebench_dir', 'Cinebench R23 folder'), ('cinebench_exe', 'Cinebench .exe name'),
              ('wine', 'wine command'), ('phoronix_dir', 'Phoronix Test Suite folder'),
              ('geekbench_dir', 'Geekbench folder'), ('blender_dir', 'Blender benchmark folder')]


def load_cfg():
    cfg = dict(DEFAULT_CFG)
    try:
        with open(CFG_FILE) as f:
            cfg.update({k: v for k, v in json.load(f).items() if k in DEFAULT_CFG and isinstance(v, str) and v})
    except (OSError, ValueError, AttributeError):
        pass
    return cfg


def save_cfg(cfg):
    os.makedirs(CFG_DIR, exist_ok=True)
    with open(CFG_FILE + '.tmp', 'w') as f:
        json.dump(cfg, f, indent=1)
    os.replace(CFG_FILE + '.tmp', CFG_FILE)



# ---------------- settings.json (all ZenBench 2 options; typed defaults, atomic, debounced)
SETTINGS_FILE = os.path.join(CFG_DIR, 'settings.json')

DEFAULT_SETTINGS = {
    'version': 1,
    'ui.theme': 'dark', 'ui.folds': {}, 'ui.sidebar_visible': True, 'ui.graph_window_min': 5,
    'ui.graph_series': ['w', 'tc', 'tb', 'vcore', 'p_mhz'], 'ui.graph_panes': ['temp', 'power', 'clocks', 'volt'], 'ui.onboarded': False, 'power.extended_range': False, 'ui.onboarding_step': 0, 'ui.strip_pins': [], 'ui.renderer': 'default',
    'paths.results_txt': '~/zenbench-results.txt', 'paths.csv_dir': '~', 'paths.png_dir': '~',
    'paths.reports_dir': '~/zenbench-reports',
    'recording.commit_s': 30, 'recording.csv_flush_s': 5, 'recording.app_cpu': True, 'recording.pinned_sensors': False,
    'data.full_res_days': 30, 'data.event_days': 30,
    'bench.default_scene': None, 'bench.restore_scene': True, 'bench.cooldown_enabled': False, 'bench.cooldown_c': 50,
    'bench.cooldown_timeout_s': 600, 'bench.repeat': 1, 'bench.custom': [],
    'validity.start_temp_c': 55, 'validity.pre_load_pct': 10,
    'sessions.default_scene': None, 'sessions.restore_scene': True, 'sessions.last_setup': None,
    'automation.startup': None, 'automation.ac_plug': None, 'automation.ac_unplug': None,
    'alerts.notify_hidden': True,
    'zencool.enabled': True, 'zencool.port': 'auto', 'zencool.send_watts': True, 'zencool.apply_on_connect': True,
    'zencool.on_exit': 'auto', 'zencool.probe_names': ['VRM plate', 'Probe 2', 'Probe 3', 'Probe 4'],
    'zencool.last': {'mode': 'AUTO', 'fix': 50, 'curve': [45, 60]},
    'zencool.heavy_rule': True, 'zencool.heavy_w': 40, 'zencool.watts_filter_s': 8, 'zencool.keep_when_closed': True,
    'sensors.folds': {}, 'sensors.pinned': [],
    'lab.cool_c': 50, 'lab.idle_s': 60, 'lab.load_min': 10, 'lab.recovery_s': 180, 'lab.cinebench': False,
    'sweep.presets': ['90_45', '90_55', '90_65', '90_75'], 'sweep.step_min': 3,
    'ai.resume_on_start': True, 'ai.notify_recommend': False, 'ai.session_minutes': 30, 'ai.session_load': 'builtin',
    'ai.base_w': 10, 'ai.ti_weights': {'ht': 0.3, 'e': 0.7}, 'ai.graph': 'cpu', 'ai.reset_marks': {},
}


class Settings:
    """flat dotted keys; unknown keys kept; wrong types fall back to the default"""
    def __init__(self, path=None, schedule=None):
        self.path = path or SETTINGS_FILE
        self.schedule = schedule           # callable(ms, fn) -> handle; None = write immediately
        self.d = {}
        self.pending = None
        self.writes = 0
        try:
            with open(self.path) as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                self.d = raw
        except (OSError, ValueError):
            pass

    def get(self, k, default=None):
        dv = DEFAULT_SETTINGS.get(k, default)
        v = self.d.get(k, dv)
        if dv is not None and v is not None and not isinstance(v, type(dv)) and not (
                isinstance(dv, (int, float)) and isinstance(v, (int, float)) and not isinstance(v, bool)):
            return dv
        return v

    def set(self, k, v):
        if self.d.get(k) == v and k in self.d:
            return
        self.d[k] = v
        if self.schedule:
            if self.pending is None:
                self.pending = self.schedule(2000, self._flush)
        else:
            self.save()

    def _flush(self):
        self.pending = None
        self.save()
        return False

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path + '.tmp', 'w') as f:
                json.dump(self.d, f, indent=1)
            os.replace(self.path + '.tmp', self.path)
            self.writes += 1
        except OSError:
            pass

    def path_of(self, k):
        return os.path.expanduser(self.get(k))
