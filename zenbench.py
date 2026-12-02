#!/usr/bin/python3
"""ZenBench - benchmark + monitor for the ASUS Zenbook 14X (UX5401ZA). GTK4 / libadwaita.

Runs as the normal user. Root-only reads, the fan switch, the session power-limit presets and the
charge limit go through the whitelisted root helper (pkexec, started once per session); the GUI only
ever sends a profile NAME or a whitelisted value. Benchmarks run as the normal user.

Saved files: ~/zenbench-results.txt, ~/.config/zenbench/{config.json,results.jsonl},
~/vrlog-*.csv (logger), ~/zenbench-graph-*.png (graph export).
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from zb.ui import HAVE_CAIRO  # noqa: E402,F401
from zb.core.common import *  # noqa: E402,F401,F403
from zb.core.config import *  # noqa: E402,F401,F403
from zb.core.benchdefs import *  # noqa: E402,F401,F403
from zb.core.parsers import *  # noqa: E402,F401,F403
from zb.core.helper_client import HelperClient  # noqa: E402,F401
from zb.ui.graph import Graph, MemGraph  # noqa: E402,F401
from zb.ui.window import Win  # noqa: E402,F401
from zb.ui.app import App  # noqa: E402


if __name__ == '__main__':
    sys.exit(App().run(sys.argv[:1]))
