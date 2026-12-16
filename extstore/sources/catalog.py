# SPDX-License-Identifier: GPL-3.0-or-later
"""GNOME Extensions Store catalogs: a static index.json anyone can host (the project's
own is built by CI in this repository and served from GitHub Pages).

Format (version 1), see docs/catalog-format.md:
{
  "format": 1,
  "name": "GNOME Extensions Store catalog",
  "sections": [{"id": "featured", "title": "...", "style": "banner", "uuids": [...]}],
  "extensions": [{
     "uuid": "...", "name": "...", "summary": "...", "description": "...",
     "author": "...", "license": "...", "homepage": "...", "icon": "...",
     "categories": ["..."], "screenshots": [{"url": "...", "caption": "..."}],
     "source": {"git": "https://...", "subdir": ""},
     "review": {"status": "reviewed", "by": "...", "date": "..."},
     "releases": [{"version": "3", "commit": "<sha>", "shell_versions": ["48", "49"],
                   "download": "https://.../uuid-v3.shell-extension.zip", "sha256": "..."}]
  }]
}
Downloads are refused unless their sha256 matches. Entries with
"origin": "ego" are copies of extensions.gnome.org listings; they carry no
downloads and install from extensions.gnome.org.
"""

from __future__ import annotations

import json
import urllib.parse
from dataclasses import dataclass, field

from .. import net
from ..model import Listing, Release, Screenshot, Trust
from . import ego as ego_mod


@dataclass
class Section:
    id: str
    title: str
    uuids: list[str]
    style: str = "grid"  # "banner" or "grid"
    subtitle: str = ""


@dataclass
class Catalog:
    name: str
    url: str
    listings: list[Listing] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)
    submit_url: str = ""  # where authors send new extensions


class CatalogError(Exception):
    pass


def _abs(base: str, u: str) -> str:
    return urllib.parse.urljoin(base, u) if u else ""


def parse(data: dict, url: str, name: str = "") -> Catalog:
    if not isinstance(data, dict) or data.get("format") != 1:
        raise CatalogError(f"{url} isn't a GNOME Extensions Store catalog (format 1).")
    cat = Catalog(name=str(data.get("name") or name or url), url=url,
                  submit_url=str(data.get("submit_url", "")))
    for e in data.get("extensions", []):
        if not isinstance(e, dict) or not e.get("uuid") or not e.get("name"):
            continue
        if e.get("origin") == "ego":
            # A copy of an extensions.gnome.org listing, so curated sections
            # can mix EGO extensions with the catalog's own. Installed from
            # EGO through GNOME Shell, never from this catalog.
            cat.listings.append(ego_mod.listing_from_entry(e))
            continue
        review = e.get("review") or {}
        bundled = e.get("platform") == "tuna" and bool(e.get("bundled"))
        reviewed = review.get("status") == "reviewed"
        rels = []
        for r in e.get("releases", []):
            if not isinstance(r, dict) or not r.get("download") or not r.get("sha256"):
                continue  # a release without a checksum is never offered
            rels.append(Release(
                version=str(r.get("version", "")),
                shell_versions=[str(v) for v in r.get("shell_versions", [])],
                download=_abs(url, r["download"]),
                sha256=str(r["sha256"]),
                commit=str(r.get("commit", "")),
                arch=str(r.get("arch", "")),
            ))
        src = e.get("source") or {}
        cat.listings.append(Listing(
            uuid=str(e["uuid"]),
            name=str(e["name"]),
            summary=str(e.get("summary", "")),
            description=str(e.get("description", "")),
            author=str(e.get("author", "")),
            homepage=str(e.get("homepage", "") or src.get("git", "")),
            license=str(e.get("license", "")),
            icon=_abs(url, e.get("icon", "")),
            screenshots=[Screenshot(_abs(url, s.get("url", "")), str(s.get("caption", "")))
                         for s in e.get("screenshots", []) if isinstance(s, dict) and s.get("url")],
            releases=rels,
            categories=[str(c) for c in e.get("categories", [])],
            trust=Trust.SYSTEM if bundled else Trust.CATALOG if reviewed else Trust.UNREVIEWED,
            bundled=bundled,
            platform="tuna" if e.get("platform") == "tuna" else "gnome",
            capabilities=[str(c) for c in e.get("capabilities", [])] if e.get("platform") == "tuna" else [],
            source_kind="catalog",
            source_name=cat.name,
            git_url=str(src.get("git", "")),
            git_subdir=str(src.get("subdir", "")),
            reviewed_by=str(review.get("by", "")) if reviewed else "",
        ))
    for s in data.get("sections", []):
        if isinstance(s, dict) and s.get("title"):
            cat.sections.append(Section(
                id=str(s.get("id", s["title"])), title=str(s["title"]),
                uuids=[str(u) for u in s.get("uuids", [])],
                style=str(s.get("style", "grid")), subtitle=str(s.get("subtitle", "")),
            ))
    return cat


def load(url: str, name: str = "", *, max_age: int = 3600) -> Catalog:
    try:
        raw = net.fetch_cached(url, max_age=max_age)
        data = json.loads(raw)
    except ValueError as e:
        raise CatalogError(f"{url} isn't valid JSON.") from e
    return parse(data, url, name)
