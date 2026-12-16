"""Start GNOME Shell with the extension on, switch it off and on, and report."""
import subprocess
import sys
import time

from gi.repository import Gio, GLib

uuid = sys.argv[1]
STATES = {1: "enabled", 2: "disabled", 3: "error", 4: "out of date", 6: "initialized"}
NAME, PATH = "org.gnome.Shell.Extensions", "/org/gnome/Shell/Extensions"

subprocess.run(["gsettings", "set", "org.gnome.shell", "enabled-extensions", f"['{uuid}']"], check=True)
log = open("/tmp/shell.log", "w")
shell = subprocess.Popen(["gnome-shell", "--headless", "--virtual-monitor", "1280x800"],
                         stdout=log, stderr=subprocess.STDOUT)
bus = Gio.bus_get_sync(Gio.BusType.SESSION)


def call(method, args=None):
    return bus.call_sync(NAME, PATH, NAME, method, args, None, Gio.DBusCallFlags.NONE, 10000, None).unpack()


def state():
    try:
        return int(call("GetExtensionInfo", GLib.Variant("(s)", (uuid,)))[0].get("state", 0))
    except GLib.Error:
        return 0


def wait_for(wanted, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        now = state()
        if now == wanted or (wanted == 1 and now in (3, 4)):
            return now
        time.sleep(0.5)
    return state()


def step(label, wanted):
    got = wait_for(wanted)
    errors = list(call("GetExtensionErrors", GLib.Variant("(s)", (uuid,)))[0]) if got else []
    print(f"{label}: {STATES.get(got, 'not loaded')}")
    for e in errors:
        print(f"  error: {e}")
    return got == wanted and not errors


ok = False
try:
    ok = step("login", 1)
    if ok:
        call("DisableExtension", GLib.Variant("(s)", (uuid,)))
        ok = step("switched off", 2)
        call("EnableExtension", GLib.Variant("(s)", (uuid,)))
        ok = step("switched on again", 1) and ok
        time.sleep(3)
        ok = step("still running", 1) and ok
finally:
    shell.terminate()
    shell.wait(timeout=20)
    lines = open("/tmp/shell.log", errors="replace").read().splitlines()
    bad = [i for i, line in enumerate(lines) if "JS ERROR" in line or uuid in line]
    for i in bad[:5]:
        print("\n".join(lines[i:i + 8]))
    if any("JS ERROR" in lines[i] and uuid in "\n".join(lines[i:i + 8]) for i in bad):
        ok = False
print("PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
