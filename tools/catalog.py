#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Catalog maintenance for GNOME Extensions Store.

    catalog.py check  --repo URL --commit SHA [--subdir DIR] [--markdown]
        Fetch the code at that exact commit, run the automatic checks and
        print the result. Never runs any of the extension's code.

    catalog.py submission --issue-body FILE [--out-dir catalog/extensions]
        Turn a submission issue form into catalog/extensions/<uuid>.json
        (a new entry, or a new release on an existing one), always with
        review status "pending". Prints a JSON summary for the workflow.

    catalog.py build --base-url URL --out DIR [--include-pending]
        Build every reviewed release from source at its pinned commit, pack
        it the way `gnome-extensions pack` does, mirror icons and
        screenshots, and write DIR/index.json with sha256 checksums.

    catalog.py ego-snapshot --out FILE
        Copy every listing on extensions.gnome.org (names, summaries, icons,
        screenshots, supported GNOME versions; no code) into FILE.

    catalog.py build ... --ego-snapshot FILE
        Also publish DIR/ego.json for the web page, and put copies of the
        extensions.gnome.org listings that catalog.json's sections name into
        index.json, so the front page mixes both. Those still install from
        extensions.gnome.org.

Entries live in catalog/extensions/<uuid>.json, sections and the catalog's
name in catalog/catalog.json. See docs/catalog-format.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from extstore import installer, net, review  # noqa: E402
from extstore.model import CATEGORIES, UUID_RE  # noqa: E402
from extstore.sources import ego, gitsource  # noqa: E402

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
IMAGE_MAGIC = {b"\x89PNG\r\n\x1a\n": "png", b"\xff\xd8\xff": "jpg", b"RIFF": "webp"}
MAX_IMAGE = 8 * 1024 * 1024


class CatalogToolError(Exception):
    pass


# --- fetching and checking ---------------------------------------------------

def fetch_at(repo: str, commit: str, subdir: str = ""):
    """Clone the repository at one commit. Returns (Fetched, Report)."""
    if not SHA_RE.match(commit):
        raise CatalogToolError("Use the full 40-character commit id, so the code can't change later.")
    gref = gitsource.parse(repo, commit, subdir.strip("/") or ".")
    if gref.forge == "zip":
        raise CatalogToolError("Submit a git repository, not a zip.")
    if urllib.parse.urlparse(gref.clone_url).scheme not in ("https", "file"):
        raise CatalogToolError("Use an https link to the repository.")
    fetched = gitsource.fetch_clone(gref)
    if fetched.commit != commit:
        fetched.cleanup()
        raise CatalogToolError(f"Fetched {fetched.commit}, not the pinned commit {commit}.")
    rep = review.check_tree(fetched.source_tree) if fetched.source_tree else review.Report([], {})
    return fetched, rep


def cmd_check(a) -> int:
    try:
        fetched, rep = fetch_at(a.repo, a.commit, a.subdir)
    except (CatalogToolError, gitsource.SourceError, installer.InstallError) as e:
        print(f"❌ {e}" if a.markdown else json.dumps({"passed": False, "error": str(e)}))
        return 1
    try:
        print(rep.to_markdown() if a.markdown else rep.to_json())
        return 0 if rep.passed else 1
    finally:
        fetched.cleanup()


# --- submissions ---------------------------------------------------------------

def parse_issue_form(body: str) -> dict:
    """GitHub issue forms render as '### Label\\n\\nvalue' blocks."""
    fields: dict[str, str] = {}
    for block in re.split(r"^### ", body or "", flags=re.M)[1:]:
        label, _, value = block.partition("\n")
        value = value.strip()
        if value == "_No response_":
            value = ""
        fields[label.strip().lower()] = value
    return fields


def _field(f: dict, *names: str) -> str:
    for n in names:
        for k, v in f.items():
            if k.startswith(n):
                return v
    return ""


def cmd_submission(a) -> int:
    body = Path(a.issue_body).read_text(encoding="utf-8")
    f = parse_issue_form(body)
    repo = _field(f, "repository").strip()
    commit = _field(f, "commit").strip().lower()
    subdir = _field(f, "folder").strip().strip("/")
    summary = " ".join(_field(f, "one-line summary", "summary").split())[:140]
    license_ = _field(f, "license").strip()[:64]
    category = _field(f, "category").strip()
    ok_prefix = ("https://", "file://") if os.environ.get("EXTSTORE_ALLOW_FILE_GIT") == "1" else ("https://",)
    shots = [ln.strip() for ln in _field(f, "screenshots").splitlines() if ln.strip().startswith(ok_prefix)][:6]
    out = {"ok": False, "uuid": "", "report": ""}
    try:
        if category not in CATEGORIES:
            category = "Other"
        if not shots:
            raise CatalogToolError("Add at least one https link to a screenshot.")
        if not re.match(r"^[A-Za-z0-9.+-]+( (OR|AND|WITH) [A-Za-z0-9.+-]+)*$", license_ or "x y"):
            raise CatalogToolError("Give the license as an SPDX id, for example GPL-2.0-or-later.")
        fetched, rep = fetch_at(repo, commit, subdir)
        try:
            insp = installer.inspect_zip(fetched.zip_path)
        finally:
            fetched.cleanup()
        meta = insp.metadata
        uuid = insp.uuid
        if not UUID_RE.match(uuid):
            raise CatalogToolError(f"{uuid!r} isn't a valid extension id.")
        out["uuid"] = uuid
        out["report"] = rep.to_markdown()
        version = str(meta.get("version-name") or meta.get("version") or commit[:7])

        path = Path(a.out_dir) / f"{uuid}.json"
        entry = json.loads(path.read_text()) if path.exists() else {}
        if entry and entry.get("source", {}).get("git") != repo:
            raise CatalogToolError("This extension id is already listed from another repository. "
                                   "Open an issue to move it.")
        entry.update({
            "uuid": uuid,
            "name": str(meta.get("name", uuid))[:80],
            "summary": summary or str(meta.get("description", "")).split("\n")[0][:140],
            "description": str(meta.get("description", ""))[:4000],
            "author": a.author or entry.get("author", ""),
            "license": license_,
            "homepage": str(meta.get("url", "")) or repo,
            "categories": [category],
            "screenshots": [{"url": u, "caption": ""} for u in shots],
            "source": {"git": repo, "subdir": subdir},
            "review": {"status": "pending", "by": "", "date": ""},
        })
        rels = [r for r in entry.get("releases", []) if r.get("commit") != commit]
        rels.append({"version": version, "commit": commit,
                     "shell_versions": [str(v) for v in meta.get("shell-version", [])]})
        entry["releases"] = rels[-5:]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(entry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        out["ok"] = rep.passed
        out["path"] = str(path)
        out["name"] = entry["name"]
        out["version"] = version
    except (CatalogToolError, gitsource.SourceError, installer.InstallError) as e:
        out["error"] = str(e)
    print(json.dumps(out))
    return 0


# --- mirroring extensions.gnome.org ------------------------------------------------

def cmd_ego_snapshot(a) -> int:
    entries: dict[str, dict] = {}
    page, pages = 1, 1
    while page <= pages:
        for attempt in range(4):
            try:
                data = ego.query_raw(sort="downloads", page=page, per_page=a.per_page)
                break
            except net.NetError as e:
                if attempt == 3:
                    print(f"::error::extensions.gnome.org page {page}: {e}")
                    return 1
                time.sleep(5 * (attempt + 1))
        pages = int(data.get("numpages") or 1)
        if a.max_pages:
            pages = min(pages, a.max_pages)
        for d in data.get("extensions", []):
            if isinstance(d, dict) and d.get("uuid") and UUID_RE.match(str(d["uuid"])):
                entries.setdefault(d["uuid"], ego.catalog_entry(d))
        print(f"page {page}/{pages}: {len(entries)} extensions so far")
        page += 1
        time.sleep(a.delay)
    if not entries:
        print("::error::extensions.gnome.org returned no extensions")
        return 1
    snap = {"source": ego.BASE, "fetched": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "extensions": list(entries.values())}
    Path(a.out).write_text(json.dumps(snap, ensure_ascii=False) + "\n")
    print(f"wrote {a.out} with {len(entries)} extensions")
    return 0


def _site_entry(e: dict) -> dict:
    """The few fields the web page needs for its extensions.gnome.org list."""
    shells = sorted({v for r in e.get("releases", []) for v in r.get("shell_versions", [])},
                    key=lambda v: [int(x) if x.isdigit() else 0 for x in v.split(".")])
    shot = (e.get("screenshots") or [{}])[0].get("url", "")
    return {"uuid": e["uuid"], "name": e["name"], "summary": e.get("summary", ""),
            "author": e.get("author", ""), "icon": e.get("icon", ""), "screenshot": shot,
            "link": (e.get("ego") or {}).get("link", ""),
            "downloads": (e.get("ego") or {}).get("downloads", 0), "shell": shells[-3:]}


# --- building the published index ---------------------------------------------

def _mirror_image(url: str, dest_dir: Path, stem: str) -> str:
    """Download an image once, check it really is one, return its file name."""
    data = net.fetch_bytes(url)
    if len(data) > MAX_IMAGE:
        raise CatalogToolError(f"{url} is larger than 8 MB.")
    ext = next((e for m, e in IMAGE_MAGIC.items() if data.startswith(m)), None)
    if ext is None or (ext == "webp" and data[8:12] != b"WEBP"):
        raise CatalogToolError(f"{url} isn't a PNG, JPEG or WebP image.")
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = f"{stem}-{hashlib.sha256(data).hexdigest()[:12]}.{ext}"
    (dest_dir / name).write_bytes(data)
    return name


def cmd_build(a) -> int:
    base = a.base_url.rstrip("/") + "/"
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cdir = Path(a.catalog_dir)
    meta = json.loads((cdir / "catalog.json").read_text())
    index = {"format": 1, "name": meta.get("name", "GNOME Extensions Store catalog"),
             "submit_url": meta.get("submit_url", ""), "sections": meta.get("sections", []),
             "extensions": []}
    problems: list[str] = []
    for path in sorted((cdir / "extensions").glob("*.json")):
        e = json.loads(path.read_text())
        uuid = e.get("uuid", "")
        status = (e.get("review") or {}).get("status")
        if path.stem != uuid or not UUID_RE.match(uuid):
            problems.append(f"{path.name}: file name must be the extension id")
            continue
        if status != "reviewed" and not a.include_pending:
            continue
        src = e.get("source") or {}
        listing = {k: e[k] for k in ("uuid", "name", "summary", "description", "author", "license",
                                     "homepage", "categories", "source", "review") if k in e}
        try:
            shots_dir = out / "shots" / uuid
            listing["screenshots"] = [
                {"url": f"shots/{uuid}/{_mirror_image(s['url'], shots_dir, str(i))}",
                 "caption": s.get("caption", "")}
                for i, s in enumerate(e.get("screenshots", [])) if s.get("url")]
            if e.get("icon"):
                listing["icon"] = f"shots/{uuid}/{_mirror_image(e['icon'], shots_dir, 'icon')}"
            releases = []
            for r in e.get("releases", []):
                fetched, rep = fetch_at(src.get("git", ""), r.get("commit", ""), src.get("subdir", ""))
                try:
                    if not rep.passed:
                        raise CatalogToolError(f"{uuid} {r.get('version')}: checks failed\n{rep.to_markdown()}")
                    insp = installer.inspect_zip(fetched.zip_path)
                    if insp.uuid != uuid:
                        raise CatalogToolError(f"{uuid}: the code at {r['commit']} is {insp.uuid}")
                    rel_path = Path("dl") / uuid / f"{r['commit'][:12]}.shell-extension.zip"
                    (out / rel_path).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(fetched.zip_path, out / rel_path)
                    digest = hashlib.sha256((out / rel_path).read_bytes()).hexdigest()
                    if r.get("sha256") and r["sha256"] != digest:
                        raise CatalogToolError(f"{uuid} {r['commit']}: rebuilt zip doesn't match the recorded checksum")
                    releases.append({
                        "version": str(r.get("version", "")),
                        "commit": r["commit"],
                        "shell_versions": [str(v) for v in insp.metadata.get("shell-version", [])],
                        "download": str(rel_path),
                        "sha256": digest,
                    })
                finally:
                    fetched.cleanup()
            listing["releases"] = releases
            index["extensions"].append(listing)
            print(f"built {uuid}: {len(releases)} release(s)")
        except (CatalogToolError, gitsource.SourceError, installer.InstallError, net.NetError) as err:
            problems.append(f"{uuid}: {err}")
    known = {x["uuid"] for x in index["extensions"]}
    ego_by_uuid: dict[str, dict] = {}
    if a.ego_snapshot:
        snap = json.loads(Path(a.ego_snapshot).read_text())
        ego_by_uuid = {e["uuid"]: e for e in snap.get("extensions", []) if e.get("uuid")}
        for x in index["extensions"]:
            if x["uuid"] in ego_by_uuid:
                print(f"note: {x['uuid']} is also on extensions.gnome.org; the catalog's own build is used")
        (out / "ego.json").write_text(json.dumps(
            {"source": snap.get("source", ego.BASE), "fetched": snap.get("fetched", ""),
             "extensions": [_site_entry(e) for e in ego_by_uuid.values()]},
            ensure_ascii=False, separators=(",", ":")) + "\n")
        print(f"wrote {out / 'ego.json'} with {len(ego_by_uuid)} extensions.gnome.org listings")
    for s in index["sections"]:
        uuids = []
        for u in s.get("uuids", []):
            if u in known:
                uuids.append(u)
            elif u in ego_by_uuid:
                index["extensions"].append(ego_by_uuid[u])
                known.add(u)
                uuids.append(u)
            elif ego_by_uuid:
                print(f"::warning::section {s.get('id')}: {u} is in neither the catalog nor extensions.gnome.org")
        s["uuids"] = uuids
    (out / "index.json").write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n")
    tmpl = cdir / "site"
    if tmpl.is_dir():
        shutil.copytree(tmpl, out, dirs_exist_ok=True)
    print(f"wrote {out / 'index.json'} with {len(index['extensions'])} extension(s) for {base}")
    for p in problems:
        print(f"::error::{p}")
    return 1 if problems and a.strict else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--repo", required=True)
    c.add_argument("--commit", required=True)
    c.add_argument("--subdir", default="")
    c.add_argument("--markdown", action="store_true")
    s = sub.add_parser("submission")
    s.add_argument("--issue-body", required=True)
    s.add_argument("--author", default="")
    s.add_argument("--out-dir", default=str(ROOT / "catalog" / "extensions"))
    b = sub.add_parser("build")
    b.add_argument("--base-url", default="", help="only used in log output")
    b.add_argument("--out", required=True)
    b.add_argument("--include-pending", action="store_true")
    b.add_argument("--catalog-dir", default=str(ROOT / "catalog"))
    b.add_argument("--strict", action="store_true", help="fail if any entry can't be built")
    b.add_argument("--ego-snapshot", default="", help="output of ego-snapshot")
    e = sub.add_parser("ego-snapshot")
    e.add_argument("--out", required=True)
    e.add_argument("--per-page", type=int, default=100)
    e.add_argument("--max-pages", type=int, default=0, help="stop early (testing)")
    e.add_argument("--delay", type=float, default=0.5, help="seconds between requests")
    a = ap.parse_args(argv)
    return {"check": cmd_check, "submission": cmd_submission, "build": cmd_build,
            "ego-snapshot": cmd_ego_snapshot}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
