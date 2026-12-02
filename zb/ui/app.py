"""Application."""
import signal
from zb.ui import HAVE_CAIRO  # noqa: F401
from gi.repository import Adw, GLib
from zb.core.common import APP_ID
from zb.ui.window import Win


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.win = None

    def do_activate(self):
        if not self.win:
            Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
            self.win = Win(self)
            for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
                GLib.unix_signal_add(GLib.PRIORITY_HIGH, sig, self.on_signal)
        self.win.present()

    def on_signal(self, *_):
        if self.win:
            self.win.cleanup()
        GLib.timeout_add(300, lambda: (self.quit(), False)[1])
        return False
