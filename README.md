# GNOME Extensions Store

An app store for GNOME Shell extensions: browse with screenshots, install, turn
extensions on and off, open their settings, update and remove them. Install
straight from GitHub, GitLab, Codeberg, SourceHut, any git server or a zip, and
submit your own extension to a catalog without an extensions.gnome.org account.

![Explore](docs/screenshots/01-explore.png)

| Details and screenshots | Installed |
| --- | --- |
| ![Details](docs/screenshots/02-details.png) | ![Installed](docs/screenshots/05-installed.png) |
| **Install from a git link** | **Submit an extension** |
| ![Link install](docs/screenshots/08-link-review.png) | ![Submit](docs/screenshots/09-submit.png) |

## How it works

**Sources.** The app reads one or more *catalogs*: static `index.json` files that
anyone can host (see [docs/catalog-format.md](docs/catalog-format.md)). This
repository builds and publishes the default catalog on GitHub Pages. A
distribution can ship its own curated front page in `catalogs.d/`, the way Bazaar
does for Flatpaks. extensions.gnome.org can be browsed too, and can be switched off.

**Trust is always shown.** Every extension carries one of these labels:

| Label | Meaning |
| --- | --- |
| Reviewed on extensions.gnome.org | Installed through GNOME Shell's own installer |
| Reviewed | A catalog reviewer read the code at a pinned commit; the zip's sha256 is checked |
| Not reviewed | From a link, a zip or a pending catalog entry. The app shows the automatic code checks and asks before installing |
| Part of the system | Shipped with the OS; can be turned off but not removed |

**Installing.** extensions.gnome.org installs go through GNOME Shell's D-Bus
installer, so they start at once. Everything else is unpacked into
`~/.local/share/gnome-shell/extensions/<uuid>` after checking the zip (no path
tricks, no symlinks, size limits, valid `metadata.json`, matching GNOME version).
GNOME Shell on Wayland only loads new extension code at login, so the app says
when a log-out is needed, and stages updates to running extensions the same way
GNOME Shell's own updater does.

**Links.** The app handles `gnome-extensions-store:` links and
`*.shell-extension.zip` files, so a README can carry an install button:

```
gnome-extensions-store://install?git=https://github.com/you/ext&ref=v3
gnome-extensions-store://install?zip=https://example.org/ext.shell-extension.zip&sha256=<hex>
gnome-extensions-store://extension/<uuid>
gnome-extensions-store://catalog?url=https://example.org/index.json
```

Nothing is installed from a link without a confirmation in the app first. Pasting a
repository link into the search box works too.

**Submitting.** *Submit an Extension* in the app fetches your code at a tag or
commit, runs the automatic checks, and opens this repository's submission form
already filled in. A workflow fetches the same commit, runs the checks again
(it never runs the extension's code) and opens a pull request adding
`catalog/extensions/<uuid>.json` as pending. A maintainer reads the code, marks it
reviewed and merges; the publish workflow then builds the zip from source and
updates the catalog on GitHub Pages.

**Automatic checks** (`python3 -m extstore.review PATH`) follow the
extensions.gnome.org review guidelines: metadata and uuid format, ES modules on
GNOME 45 and later, no binaries or minified code, no `eval`, no GTK in the shell
process or Shell imports in preferences, deprecated modules, synchronous file or
process calls, privileged commands, network use, and that `disable()` undoes what
`enable()` set up. They catch common problems; they are not a person reading the
code.

## Running from source

Needs Python 3.11+, PyGObject, GTK 4.14+ and libadwaita 1.5+, and git.

```
python3 -m extstore
python3 -m unittest discover -s tests
```

Install with meson (`meson setup build && meson install -C build`) or build the
Flatpak from `build-aux/org.tunaos.ExtensionsStore.json`. The Flatpak talks to
`org.gnome.Shell.Extensions` and has write access only to the two GNOME Shell
extension folders and GNOME Shell's enabled-extensions setting.

## License

GPL-3.0-or-later. Catalog entries keep their own licenses.
