# SPDX-License-Identifier: GPL-3.0-or-later
"""Where things live on disk.

Inside Flatpak, XDG_DATA_HOME points into ~/.var/app, so the host's
GNOME Shell directories are reached through HOST_XDG_DATA_HOME (set by
Flatpak) or ~/.local/share, which the manifest grants access to.
"""

from __future__ import annotations

import os
from pathlib import Path

APP_ID = "org.tunaos.ExtensionsStore"


def in_flatpak() -> bool:
    return os.path.exists("/.flatpak-info")


def host_data_home() -> Path:
    override = os.environ.get("EXTSTORE_SHELL_DATA_HOME")
    if override:
        return Path(override)
    if in_flatpak():
        host = os.environ.get("HOST_XDG_DATA_HOME")
        if host:
            return Path(host)
        return Path.home() / ".local" / "share"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))


def user_extensions_dir() -> Path:
    return host_data_home() / "gnome-shell" / "extensions"


def user_updates_dir() -> Path:
    """Where GNOME Shell's own updater stages updates. The shell moves them
    into place at login only when the Extensions app or Extension Manager is
    installed, so the store doesn't stage here; it only clears this folder."""
    return host_data_home() / "gnome-shell" / "extension-updates"


def system_extension_dirs() -> list[Path]:
    dirs = []
    prefixes = ["/run/host/usr/share", "/run/host/usr/local/share"] if in_flatpak() else []
    xdg = os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share")
    if not in_flatpak():
        prefixes += xdg.split(":")
    for p in prefixes:
        d = Path(p) / "gnome-shell" / "extensions"
        if d not in dirs:
            dirs.append(d)
    return dirs


def app_data_dir() -> Path:
    d = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "gnome-extensions-store"
    d.mkdir(parents=True, exist_ok=True)
    return d


def app_cache_dir() -> Path:
    d = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "gnome-extensions-store"
    d.mkdir(parents=True, exist_ok=True)
    return d


def app_config_dir() -> Path:
    d = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "gnome-extensions-store"
    d.mkdir(parents=True, exist_ok=True)
    return d


def distributor_config_dirs() -> list[Path]:
    """Distributions can drop catalog and curated-page files here, the way
    Bazaar lets a distro ship its own curated front page."""
    out = []
    for base in ("/run/host/etc", "/run/host/usr/share", "/etc", "/usr/share"):
        out.append(Path(base) / "gnome-extensions-store")
    extra = os.environ.get("EXTSTORE_CONFIG_DIRS")
    if extra:
        out = [Path(p) for p in extra.split(":")] + out
    return out


def link_host_dconf() -> None:
    """Let GSettings in the Flatpak read the host's settings.

    dconf reads <config>/dconf/user, and the sandbox's config folder is private,
    so without this every key reads as unset while writes still reach the host.
    Editing a list such as enabled-extensions would then replace it.
    """
    if not in_flatpak():
        return
    host = Path.home() / ".config" / "dconf"
    mine = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "dconf"
    if mine == host or (mine.is_symlink() and Path(os.readlink(mine)) == host):
        return
    mine.parent.mkdir(parents=True, exist_ok=True)
    if mine.is_symlink():
        mine.unlink()
    elif mine.exists():
        mine.rename(mine.with_name(f"dconf.old-{os.getpid()}"))
    mine.symlink_to(host)
