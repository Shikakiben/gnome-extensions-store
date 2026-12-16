#!/bin/sh
# Test extension/ in a throwaway GNOME @TARGET@ (needs podman or docker).
set -eu
cd "$(dirname "$0")"
engine=$(command -v podman || command -v docker) || { echo "install podman or docker first" >&2; exit 2; }
image=extension-port-gnome@TARGET@
if ! "$engine" build --build-arg FEDORA=@FEDORA@ -t "$image" kit >build.log 2>&1; then
  tail -20 build.log >&2
  echo "Couldn't build the GNOME @TARGET@ test system (is there a Fedora @FEDORA@ image yet?)." >&2
  exit 2
fi
# No network and no privileges: the extension is someone else's code.
"$engine" run --rm --network=none --security-opt label=disable \
  -v "$PWD/extension:/ext:ro" -v "$PWD/kit:/kit:ro" "$image" sh /kit/run.sh '@UUID@'
mkdir -p dist
(cd extension && python3 -m zipfile -c '../dist/@UUID@.zip' ./*)
echo "Passed. Install dist/@UUID@.zip from the store: Install from a Zip File."
