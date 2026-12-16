#!/bin/sh
# Test extension/ in a throwaway GNOME @TARGET@ (needs podman or docker).
set -eu
cd "$(dirname "$0")"
engine=$(command -v podman || command -v docker) || { echo "install podman or docker first" >&2; exit 2; }
image=extension-port-gnome@TARGET@
"$engine" build -q --build-arg FEDORA=@FEDORA@ -t "$image" kit >/dev/null 2>&1
# No network and no privileges: the extension is someone else's code.
"$engine" run --rm --network=none --security-opt label=disable \
  -v "$PWD/extension:/ext:ro" -v "$PWD/kit:/kit:ro" "$image" sh /kit/run.sh '@UUID@'
mkdir -p dist
(cd extension && python3 -m zipfile -c '../dist/@UUID@.zip' ./*)
echo "Passed. Install dist/@UUID@.zip from the store: Install from a Zip File."
