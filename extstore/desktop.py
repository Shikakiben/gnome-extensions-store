# SPDX-License-Identifier: GPL-3.0-or-later
"""Which desktop the store is managing extensions for.

GNOME Shell runs JavaScript extensions from extensions.gnome.org and git.
Tuna Desktop replaces GNOME Shell and runs its own kind: a manifest and a
separate program (docs/extensions.md in tuna-os/tuna-desktop). The two don't
mix, so the app shows and installs only the running desktop's kind.
"""

from __future__ import annotations

import os
import platform

GNOME = "gnome"
TUNA = "tuna"
NAMES = {GNOME: "GNOME Shell", TUNA: "Tuna Desktop"}


def detect() -> str:
    """EXTSTORE_DESKTOP overrides (tests, screenshots, a second session).
    Tuna's session sets XDG_CURRENT_DESKTOP=Tuna:GNOME, so Tuna is checked
    before GNOME."""
    forced = os.environ.get("EXTSTORE_DESKTOP", "").strip().lower()
    if forced in NAMES:
        return forced
    tokens = [t.strip().lower() for var in ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP")
              for t in os.environ.get(var, "").replace(";", ":").split(":")]
    return TUNA if "tuna" in tokens else GNOME


def machine() -> str:
    """This machine's architecture as Flatpak and GitHub name it."""
    m = platform.machine().lower()
    return {"amd64": "x86_64", "arm64": "aarch64"}.get(m, m)
