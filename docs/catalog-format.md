# Catalog format

A catalog is one static `index.json` file plus the zips, icons and screenshots it
points to. Anyone can host one on any static web host. The project's own catalog is
built by `tools/catalog.py build` in this repository and served from GitHub Pages.

```json
{
  "format": 1,
  "name": "GNOME Extensions Store catalog",
  "submit_url": "https://github.com/tuna-os/gnome-extensions-store/issues/new?template=submit-extension.yml",
  "sections": [
    {"id": "featured", "title": "Featured", "style": "banner", "uuids": ["clock@example.org"]},
    {"id": "picks", "title": "Picked by Reviewers", "style": "grid", "subtitle": "…", "uuids": []}
  ],
  "extensions": [{
    "uuid": "clock@example.org",
    "name": "Clock",
    "summary": "One line shown on tiles",
    "description": "Longer text for the details page",
    "author": "Ada",
    "license": "GPL-2.0-or-later",
    "homepage": "https://codeberg.org/ada/clock",
    "icon": "shots/clock@example.org/icon-1a2b3c.png",
    "categories": ["Panel"],
    "screenshots": [{"url": "shots/clock@example.org/0-4d5e6f.png", "caption": "In the top bar"}],
    "source": {"git": "https://codeberg.org/ada/clock", "subdir": ""},
    "review": {"status": "reviewed", "by": "reviewer-name", "date": "2026-12-14"},
    "releases": [{
      "version": "3",
      "commit": "<40-character commit id>",
      "shell_versions": ["48", "49"],
      "download": "dl/clock@example.org/<commit>.shell-extension.zip",
      "sha256": "<hex>"
    }]
  }]
}
```

Rules the app applies:

- Relative URLs are resolved against the `index.json` URL.
- A release without `sha256` is never offered, and a download whose checksum
  doesn't match is refused.
- Only `review.status: "reviewed"` shows as reviewed. Anything else is shown as
  not reviewed, with a warning before install.
- Sections may list ids that aren't in the catalog; they're skipped.

## Source entries in this repository

Each extension is one file, `catalog/extensions/<uuid>.json`, with the same fields
as above except that releases carry only `version`, `commit` and optionally
`shell_versions`. The build fetches the code at each commit, runs the automatic
checks, packs it the way `gnome-extensions pack` does (with fixed timestamps, so the
same commit always gives the same zip and checksum), copies the screenshots and
fills in `download` and `sha256`.

Section order and titles live in `catalog/catalog.json`.

## Distributor catalogs

A distribution can ship its own front page, the way Bazaar reads curated lists from
the image. Drop a file in `/usr/share/gnome-extensions-store/catalogs.d/` or
`/etc/gnome-extensions-store/catalogs.d/`:

```json
{"name": "TunaOS picks", "url": "https://example.org/tunaos/index.json", "curated": true}
```

When any distributor catalog is present it replaces the default catalog. People can
still add or remove catalogs in the app, and turn extensions.gnome.org on or off.
