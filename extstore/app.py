# SPDX-License-Identifier: GPL-3.0-or-later
"""Application entry point. Command-line arguments and opened URIs/files
(gnome-extensions-store:// links, *.shell-extension.zip, git URLs) are
routed to the running window."""

from __future__ import annotations

import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")

from gi.repository import Adw, Gdk, Gio, Gtk  # noqa: E402

from . import __version__, paths  # noqa: E402
from .ui.widgets import CSS  # noqa: E402


class StoreApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=paths.APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.set_option_context_parameter_string("[LINK, FILE or EXTENSION-ID…]")
        a = Gio.SimpleAction.new("about", None)
        a.connect("activate", self._about)
        self.add_action(a)
        q = Gio.SimpleAction.new("quit", None)
        q.connect("activate", lambda *_: self.quit())
        self.add_action(q)
        self.set_accels_for_action("app.quit", ["<Control>q"])
        self.set_accels_for_action("window.close", ["<Control>w"])

    def do_startup(self):
        Adw.Application.do_startup(self)
        provider = Gtk.CssProvider()
        provider.load_from_string(CSS) if hasattr(provider, "load_from_string") else provider.load_from_data(CSS, -1)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def window(self):
        from .ui.window import MainWindow

        win = self.get_active_window()
        if win is None:
            win = MainWindow(self)
        return win

    def do_activate(self):
        self.window().present()

    def do_command_line(self, cmdline):
        args = cmdline.get_arguments()[1:]
        win = self.window()
        win.present()
        for arg in args:
            if arg.startswith("-"):
                continue
            if "@" in arg and "/" not in arg and ":" not in arg:
                win.show_uuid(arg)  # a bare extension id
            else:
                if not arg.startswith(("/", "~")) and "://" not in arg and not arg.startswith(("git@", "gnome")):
                    f = cmdline.create_file_for_arg(arg)
                    if f.get_path():
                        arg = f.get_path()
                win.open_link(arg)
        return 0

    def _about(self, *_):
        about = Adw.AboutDialog(
            application_name="GNOME Extensions Store",
            application_icon=paths.APP_ID,
            developer_name="TunaOS contributors",
            version=__version__,
            website="https://github.com/tuna-os/gnome-extensions-store",
            issue_url="https://github.com/tuna-os/gnome-extensions-store/issues",
            license_type=Gtk.License.GPL_3_0,
            comments="Find, install and manage GNOME Shell extensions from extensions.gnome.org, "
                     "reviewed catalogs, and any git repository.",
        )
        about.present(self.get_active_window())


def main(argv=None) -> int:
    paths.link_host_dconf()  # before anything reads GSettings
    return StoreApp().run(sys.argv if argv is None else argv)


if __name__ == "__main__":
    sys.exit(main())
