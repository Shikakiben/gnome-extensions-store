#!/bin/sh
# One login: a headless GNOME Shell, then the driver inside the Flatpak.
set -eu
phase=$1
export WAYLAND_DISPLAY=wayland-77
# A desktop login already has a dconf database with things enabled in it.
if [ "$phase" = install ]; then
  dconf write /org/gnome/shell/enabled-extensions "['already-on@extstore.example']"
fi
gnome-shell --headless --virtual-monitor 1280x800 --wayland-display="$WAYLAND_DISPLAY" \
  > "$E2E_DIR/shell-$phase.log" 2>&1 &
shell=$!
trap 'kill $shell 2>/dev/null; wait $shell 2>/dev/null || true' EXIT
for _ in $(seq 60); do
  gdbus call --session --dest org.gnome.Shell.Extensions --object-path /org/gnome/Shell/Extensions \
    --method org.freedesktop.DBus.Peer.Ping >/dev/null 2>&1 && break
  sleep 1
done
sleep 3
timeout 150 flatpak run --filesystem="$E2E_DIR" --env=E2E_DIR="$E2E_DIR" --command=python3 \
  org.tunaos.ExtensionsStore "$E2E_DIR/drive.py" "$phase"
