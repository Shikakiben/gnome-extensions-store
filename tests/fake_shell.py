# SPDX-License-Identifier: GPL-3.0-or-later
"""A stand-in for GNOME Shell's org.gnome.Shell.Extensions service, for
tests and screenshots on machines without a running GNOME Shell.

It reads extensions from $EXTSTORE_SHELL_DATA_HOME/gnome-shell/extensions
at startup (like the real shell, it doesn't notice ones added later).
Run:  dbus-run-session -- python3 tests/fake_shell.py &
"""

import json
import os
import sys
from pathlib import Path

from gi.repository import Gio, GLib

XML = """
<node>
 <interface name="org.gnome.Shell.Extensions">
  <property name="ShellVersion" type="s" access="read"/>
  <property name="UserExtensionsEnabled" type="b" access="readwrite"/>
  <method name="ListExtensions"><arg type="a{sa{sv}}" direction="out"/></method>
  <method name="GetExtensionInfo"><arg type="s" direction="in"/><arg type="a{sv}" direction="out"/></method>
  <method name="GetExtensionErrors"><arg type="s" direction="in"/><arg type="as" direction="out"/></method>
  <method name="InstallRemoteExtension"><arg type="s" direction="in"/><arg type="s" direction="out"/></method>
  <method name="UninstallExtension"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
  <method name="EnableExtension"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
  <method name="DisableExtension"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
  <method name="OpenExtensionPrefs"><arg type="s" direction="in"/><arg type="s" direction="in"/>
    <arg type="a{sv}" direction="in"/></method>
  <method name="CheckForUpdates"/>
  <signal name="ExtensionStateChanged"><arg type="s"/><arg type="a{sv}"/></signal>
 </interface>
</node>
"""


class FakeShell:
    def __init__(self):
        base = Path(os.environ.get("EXTSTORE_SHELL_DATA_HOME", Path.home() / ".local/share"))
        self.user_dir = base / "gnome-shell" / "extensions"
        self.sys_dir = Path(os.environ.get("FAKE_SHELL_SYSTEM_DIR", "/nonexistent"))
        self.version = os.environ.get("FAKE_SHELL_VERSION", "48.2")
        self.enabled = set(json.loads(os.environ.get("FAKE_SHELL_ENABLED", "[]")))
        self.user_on = True
        self.ext = {}
        for d, typ in ((self.sys_dir, 1), (self.user_dir, 2)):
            if d.is_dir():
                for e in sorted(d.iterdir()):
                    if (e / "metadata.json").exists():
                        self.ext[e.name] = (json.loads((e / "metadata.json").read_text()), typ, str(e))
        self.conn = None

    def info(self, uuid):
        meta, typ, path = self.ext[uuid]
        on = uuid in self.enabled and (self.user_on or typ == 1)
        v = lambda t, x: GLib.Variant(t, x)  # noqa: E731
        return {
            "uuid": v("s", uuid), "name": v("s", meta.get("name", uuid)),
            "description": v("s", meta.get("description", "")), "type": v("d", float(typ)),
            "state": v("d", 1.0 if on else 2.0), "enabled": v("b", uuid in self.enabled),
            "path": v("s", path), "error": v("s", ""), "hasPrefs": v("b", (Path(path) / "prefs.js").exists()),
            "hasUpdate": v("b", False), "canChange": v("b", True),
            "version-name": v("s", str(meta.get("version-name", meta.get("version", "")))),
            "url": v("s", meta.get("url", "")),
            "shell-version": v("as", [str(x) for x in meta.get("shell-version", [])]),
        }

    def changed(self, uuid):
        if self.conn and uuid in self.ext:
            self.conn.emit_signal(None, "/org/gnome/Shell/Extensions", "org.gnome.Shell.Extensions",
                                  "ExtensionStateChanged", GLib.Variant("(sa{sv})", (uuid, self.info(uuid))))

    def call(self, conn, sender, path, iface, method, params, inv):
        a = params.unpack()
        if method == "ListExtensions":
            inv.return_value(GLib.Variant("(a{sa{sv}})", ({u: self.info(u) for u in self.ext},)))
        elif method == "GetExtensionInfo":
            inv.return_value(GLib.Variant("(a{sv})", (self.info(a[0]) if a[0] in self.ext else {},)))
        elif method == "GetExtensionErrors":
            inv.return_value(GLib.Variant("(as)", ([],)))
        elif method in ("EnableExtension", "DisableExtension"):
            ok = a[0] in self.ext
            if ok:
                (self.enabled.add if method == "EnableExtension" else self.enabled.discard)(a[0])
                self.changed(a[0])
            inv.return_value(GLib.Variant("(b)", (ok,)))
        elif method == "UninstallExtension":
            ok = a[0] in self.ext and self.ext[a[0]][1] == 2
            if ok:
                import shutil
                shutil.rmtree(self.ext[a[0]][2], ignore_errors=True)
                self.enabled.discard(a[0])
                del self.ext[a[0]]
            inv.return_value(GLib.Variant("(b)", (ok,)))
        elif method == "InstallRemoteExtension":
            inv.return_value(GLib.Variant("(s)", ("cancelled",)))
        else:
            inv.return_value(None)

    def get_prop(self, conn, sender, path, iface, name):
        if name == "ShellVersion":
            return GLib.Variant("s", self.version)
        if name == "UserExtensionsEnabled":
            return GLib.Variant("b", self.user_on)

    def set_prop(self, conn, sender, path, iface, name, value):
        if name == "UserExtensionsEnabled":
            self.user_on = value.unpack()
            return True
        return False


def main():
    shell = FakeShell()
    node = Gio.DBusNodeInfo.new_for_xml(XML)

    def on_bus(conn, name):
        shell.conn = conn
        conn.register_object("/org/gnome/Shell/Extensions", node.interfaces[0], shell.call, shell.get_prop,
                             shell.set_prop)

    Gio.bus_own_name(Gio.BusType.SESSION, "org.gnome.Shell.Extensions", Gio.BusNameOwnerFlags.NONE,
                     on_bus, lambda *a: print("fake shell ready", flush=True), lambda *a: sys.exit(1))
    GLib.MainLoop().run()


if __name__ == "__main__":
    main()
