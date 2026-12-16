#!/bin/sh
# Inside the container, as root: run.sh <bundle.flatpak> <out-dir>
# Source files are expected in /src.
set -eu
bundle=$1 out=$2
mkdir -p /run/dbus && dbus-daemon --system --fork
# A container has no logind; GNOME Shell won't start without one.
python3 -m dbusmock --system --template logind >/tmp/logind.log 2>&1 &
sleep 2
flatpak install --system -y --noninteractive "$bundle"
work=/home/tester/e2e
rt=/run/user/$(id -u tester)  # where the sandbox expects the runtime folder
mkdir -p "$work" "$rt"
cp -r /src/tests/e2e/drive.py /src/tests/e2e/session.sh /src/tests/fixtures/hello-extension "$work/"
chown -R tester "$work" "$rt" && chmod 700 "$rt"
status=0
for phase in install verify; do
  echo "== session: $phase"
  runuser -u tester -- env HOME=/home/tester XDG_RUNTIME_DIR="$rt" E2E_DIR="$work" \
    dbus-run-session -- sh "$work/session.sh" "$phase" || { status=1; break; }
done
cp "$work"/*.png "$work"/*.log "$out/" 2>/dev/null || true
[ $status = 0 ] || tail -40 "$out"/shell-*.log
exit $status
