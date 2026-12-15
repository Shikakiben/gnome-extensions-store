# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only client for extensions.gnome.org's public JSON API.

Installing an EGO extension goes through GNOME Shell's own
InstallRemoteExtension, so EGO's review and download path is unchanged.
"""

from __future__ import annotations

import urllib.parse

from .. import net
from ..model import Listing, Release, Screenshot, Trust

BASE = "https://extensions.gnome.org"
DEFAULT_ICON = "/static/images/plugin.png"


def _abs(url: str | None) -> str:
    if not url or url == DEFAULT_ICON:
        return ""
    return urllib.parse.urljoin(BASE, url)


def _releases(version_map: dict) -> list[Release]:
    by_version: dict[str, Release] = {}
    for shell, info in (version_map or {}).items():
        if not isinstance(info, dict):
            continue
        v = str(info.get("version", ""))
        rel = by_version.setdefault(v, Release(version=v, ego_version_pk=info.get("pk")))
        rel.shell_versions.append(str(shell))
    rels = list(by_version.values())
    rels.sort(key=lambda r: int(r.version) if r.version.isdigit() else 0, reverse=True)
    return rels


def listing_from_json(d: dict) -> Listing:
    desc = (d.get("description") or "").strip()
    summary = desc.split("\n", 1)[0][:160]
    shots = [Screenshot(_abs(d["screenshot"]))] if d.get("screenshot") else []
    return Listing(
        uuid=d["uuid"],
        name=d.get("name") or d["uuid"],
        summary=summary,
        description=desc,
        author=d.get("creator", ""),
        homepage=d.get("url") or "",
        icon=_abs(d.get("icon")),
        screenshots=shots,
        releases=_releases(d.get("shell_version_map", {})),
        trust=Trust.EGO,
        source_kind="ego",
        source_name="extensions.gnome.org",
        git_url=d.get("url") or "",
        reviewed_by="extensions.gnome.org",
        popularity=int(d.get("downloads") or 0),
    )


def catalog_entry(d: dict) -> dict:
    """An EGO API record as a catalog entry with "origin": "ego", the shape
    tools/catalog.py mirrors into the published catalog. The app installs
    these through GNOME Shell from extensions.gnome.org, as for any EGO
    listing."""
    desc = (d.get("description") or "").strip()
    rels = _releases(d.get("shell_version_map", {}))
    entry = {
        "uuid": d["uuid"],
        "name": d.get("name") or d["uuid"],
        "summary": desc.split("\n", 1)[0][:160],
        "description": desc,
        "author": d.get("creator", ""),
        "homepage": d.get("url") or "",
        "icon": _abs(d.get("icon")),
        "screenshots": [{"url": _abs(d["screenshot"])}] if d.get("screenshot") else [],
        "origin": "ego",
        "ego": {"pk": d.get("pk"), "link": _abs(d.get("link")), "downloads": int(d.get("downloads") or 0)},
        "releases": [{"version": r.version, "shell_versions": r.shell_versions,
                      "ego_version_pk": r.ego_version_pk} for r in rels],
    }
    return entry


def listing_from_entry(e: dict, source_name: str = "extensions.gnome.org") -> Listing:
    """The reverse of catalog_entry, for entries read back from a catalog."""
    ego_meta = e.get("ego") or {}
    rels = []
    for r in e.get("releases", []):
        if isinstance(r, dict):
            rels.append(Release(version=str(r.get("version", "")),
                                shell_versions=[str(v) for v in r.get("shell_versions", [])],
                                ego_version_pk=r.get("ego_version_pk")))
    return Listing(
        uuid=str(e["uuid"]),
        name=str(e.get("name") or e["uuid"]),
        summary=str(e.get("summary", "")),
        description=str(e.get("description", "")),
        author=str(e.get("author", "")),
        homepage=str(e.get("homepage", "")),
        icon=_abs(e.get("icon", "")),
        screenshots=[Screenshot(_abs(s.get("url")), str(s.get("caption", "")))
                     for s in e.get("screenshots", []) if isinstance(s, dict) and s.get("url")],
        releases=rels,
        categories=[str(c) for c in e.get("categories", [])],
        trust=Trust.EGO,
        source_kind="ego",
        source_name=source_name,
        git_url=str(e.get("homepage", "")),
        reviewed_by="extensions.gnome.org",
        popularity=int(ego_meta.get("downloads") or 0),
    )


def query_raw(search: str = "", *, sort: str = "popularity", page: int = 1,
              shell_version: str | None = None, per_page: int = 24) -> dict:
    params = {"search": search, "sort": sort, "page": page, "n_per_page": per_page}
    if shell_version:
        params["shell_version"] = shell_version.split(".")[0]
    return net.fetch_json(f"{BASE}/extension-query/?{urllib.parse.urlencode(params)}")


def query(search: str = "", *, sort: str = "popularity", page: int = 1,
          shell_version: str | None = None, per_page: int = 24) -> tuple[list[Listing], int]:
    data = query_raw(search, sort=sort, page=page, shell_version=shell_version, per_page=per_page)
    items = [listing_from_json(e) for e in data.get("extensions", []) if e.get("uuid")]
    return items, int(data.get("numpages", 1) or 1)


def info(uuid: str, shell_version: str | None = None) -> Listing | None:
    params = {"uuid": uuid}
    if shell_version:
        params["shell_version"] = shell_version.split(".")[0]
    try:
        data = net.fetch_json(f"{BASE}/extension-info/?{urllib.parse.urlencode(params)}")
    except net.NetError:
        return None
    return listing_from_json(data) if data.get("uuid") else None
