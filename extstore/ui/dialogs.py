# SPDX-License-Identifier: GPL-3.0-or-later
"""Install-from-link, submission and sources dialogs."""

from __future__ import annotations

import json
import urllib.parse

from gi.repository import Adw, Gio, GLib, Gtk, Pango

from .. import installer, links, net, porting, review, tuna
from ..model import CATEGORIES, shell_matches
from ..sources import gitsource
from .widgets import loading_page

DEFAULT_SUBMIT_REPO = "https://github.com/tuna-os/gnome-extensions-store"


def _findings_group(rep: review.Report, title="Automatic code checks") -> Adw.PreferencesGroup:
    g = Adw.PreferencesGroup(title=title)
    if not rep.findings:
        g.set_description("All automatic checks passed. They catch common problems, but they aren't "
                          "a person reading the code.")
        return g
    g.set_description(f"{len(rep.errors)} problems and {len(rep.warnings)} warnings. These checks follow "
                      "the extensions.gnome.org review guidelines; they aren't a person reading the code.")
    icons = {review.ERROR: "dialog-error-symbolic", review.WARNING: "dialog-warning-symbolic",
             review.INFO: "dialog-information-symbolic"}
    order = {review.ERROR: 0, review.WARNING: 1, review.INFO: 2}
    for f in sorted(rep.findings, key=lambda f: order[f.level])[:40]:
        row = Adw.ActionRow(title=f.message, subtitle=f.where(), title_lines=3)
        img = Gtk.Image(icon_name=icons[f.level])
        img.add_css_class({review.ERROR: "error", review.WARNING: "warning", review.INFO: "dim-label"}[f.level])
        row.add_prefix(img)
        g.add(row)
    g.add_css_class("code-findings")
    return g


class LinkInstallDialog(Adw.Dialog):
    """Paste a GitHub, GitLab, Codeberg, SourceHut, git or zip link, see
    exactly what would be installed and what the checks found, then install."""

    def __init__(self, window, url: str = "", ref: str = "", subdir: str = "", file_path: str = "",
                 sha256: str = ""):
        super().__init__(title="Install from a Link", content_width=560, content_height=640)
        self.win = window
        self.fetched: gitsource.Fetched | None = None
        self.file_path = None
        # A checksum from an install link holds for that link only, not for
        # whatever is typed into the field afterwards.
        self.link_sha256 = (url.strip(), sha256) if sha256 else None
        self.view = Adw.ToolbarView()
        self.view.add_top_bar(Adw.HeaderBar())
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.view.set_content(self.stack)
        self.set_child(self.view)
        self.connect("closed", self._cleanup)

        page = Adw.PreferencesPage()
        intro = Adw.PreferencesGroup(description=(
            "Paste a link to a git repository (GitHub, GitLab, Codeberg, SourceHut or any git server) "
            "or to a .shell-extension.zip file. If the repository has a release with a zip, that's "
            "used; otherwise the newest commit is."))
        page.add(intro)
        g = Adw.PreferencesGroup()
        self.url_row = Adw.EntryRow(title="Repository or zip link", text=url)
        self.url_row.connect("entry-activated", lambda *_: self.lookup())
        g.add(self.url_row)
        adv = Adw.ExpanderRow(title="Branch, tag or folder", subtitle="Optional", expanded=bool(ref or subdir))
        self.ref_row = Adw.EntryRow(title="Branch, tag or commit", text=ref)
        self.sub_row = Adw.EntryRow(title="Folder inside the repository", text=subdir)
        adv.add_row(self.ref_row)
        adv.add_row(self.sub_row)
        g.add(adv)
        page.add(g)
        btns = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER, margin_top=12)
        look = Gtk.Button(label="Look Up")
        look.add_css_class("pill")
        look.add_css_class("suggested-action")
        look.connect("clicked", lambda *_: self.lookup())
        btns.append(look)
        choose = Gtk.Button(label="Choose a Zip File…")
        choose.add_css_class("pill")
        choose.connect("clicked", self._choose_file)
        btns.append(choose)
        bg = Adw.PreferencesGroup()
        bg.add(btns)
        page.add(bg)
        self.stack.add_named(page, "form")
        self.stack.add_named(loading_page("Fetching and checking…"), "loading")
        self.review_holder = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.stack.add_named(self.review_holder, "review")

        if file_path:
            self._use_file(file_path)
        elif url:
            self.lookup()

    def _cleanup(self, *_):
        if self.fetched:
            self.fetched.cleanup()
            self.fetched = None

    def _choose_file(self, *_):
        fd = Gtk.FileDialog(title="Choose an Extension Zip")
        filt = Gtk.FileFilter(name="GNOME Shell extensions")
        filt.add_pattern("*.zip")
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(filt)
        fd.set_filters(store)

        def done(d, res):
            try:
                f = d.open_finish(res)
            except Exception:  # noqa: BLE001 - cancelled
                return
            if f and f.get_path():
                self._use_file(f.get_path())

        fd.open(self.win, None, done)

    def _use_file(self, path):
        self.stack.set_visible_child_name("loading")

        def work():
            tmp = net.copy_local(path, ".zip")
            g = gitsource.GitRef(url=path, forge="zip")
            return gitsource._release_zip(g, "", path.rsplit("/", 1)[-1], tmp.as_uri(), "")

        def done(f, err):
            self._show(f, err, from_file=path)

        net.run_async(work, done)

    def _sha256_for(self, url: str) -> str:
        if self.link_sha256 and self.link_sha256[0] == url.strip():
            return self.link_sha256[1]
        return ""

    def lookup(self):
        url = self.url_row.get_text()
        try:
            g = gitsource.parse(url, self.ref_row.get_text().strip(),
                                self.sub_row.get_text().strip().strip("/"), sha256=self._sha256_for(url))
        except gitsource.SourceError as e:
            self.win.toast(str(e))
            return
        self.stack.set_visible_child_name("loading")
        net.run_async(gitsource.fetch, self._show, g)

    def _show(self, fetched, err, from_file=None):
        self._cleanup()
        if err:
            self.stack.set_visible_child_name("form")
            msg = str(err)
            if isinstance(err, installer.NeedsBuild):
                msg = str(err)
            dlg = Adw.AlertDialog(heading="Couldn't Install From This Link", body=msg)
            dlg.add_response("ok", "OK")
            dlg.present(self)
            return
        self.fetched = fetched
        insp = installer.inspect_zip(fetched.zip_path)
        meta = insp.metadata
        rep = review.check_tree(fetched.source_tree) if fetched.source_tree else review.Report([], meta)
        sv = self.win.store.shell_version

        page = Adw.PreferencesPage()
        head = Adw.PreferencesGroup()
        title = Gtk.Label(label=meta.get("name", insp.uuid), xalign=0, wrap=True)
        title.add_css_class("title-2")
        head.add(title)
        if meta.get("description"):
            d = Gtk.Label(label=str(meta["description"])[:600], xalign=0, wrap=True)
            d.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            d.add_css_class("dim-label")
            head.add(d)
        page.add(head)

        facts = Adw.PreferencesGroup(title="What will be installed")
        facts.add(Adw.ActionRow(title="Extension id", subtitle=insp.uuid, subtitle_selectable=True))
        if from_file:
            facts.add(Adw.ActionRow(title="From file", subtitle=from_file))
        else:
            facts.add(Adw.ActionRow(title="From", subtitle=fetched.ref.display, subtitle_selectable=True))
            if fetched.release_tag:
                facts.add(Adw.ActionRow(title="Release", subtitle=f"{fetched.release_tag} ({fetched.asset_name})"))
            if fetched.commit:
                facts.add(Adw.ActionRow(title="Commit", subtitle=fetched.commit, subtitle_selectable=True))
            if fetched.ref.sha256:
                facts.add(Adw.ActionRow(title="SHA-256, matches the link", subtitle=fetched.ref.sha256,
                                        subtitle_selectable=True))
        facts.add(Adw.ActionRow(title="Works with GNOME", subtitle=", ".join(meta["shell-version"])))
        facts.add(Adw.ActionRow(title="Files", subtitle=f"{len(insp.files)} files, "
                                f"{max(1, insp.unpacked_size // 1024)} KB"))
        if insp.uuid in self.win.installed:
            facts.add(Adw.ActionRow(title="Already installed", subtitle="This will replace the installed copy."))
        page.add(facts)

        warn = Adw.PreferencesGroup()
        w = Gtk.Label(xalign=0, wrap=True, label=(
            "Nobody has reviewed this code. Extensions run inside GNOME Shell with the same access to "
            "your files, accounts and screen as you have. Install it only if you trust where it came from."))
        w.add_css_class("warning-box")
        warn.add(w)
        page.add(warn)
        page.add(_findings_group(rep))

        self.allow_row = None
        if sv and not shell_matches(meta["shell-version"], sv):
            g = Adw.PreferencesGroup()
            self.allow_row = Adw.SwitchRow(title="Install anyway",
                                           subtitle=f"It doesn't list GNOME {sv.split('.')[0]}; it may not start.")
            g.add(self.allow_row)
            page.add(g)

        btns = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER, margin_top=6)
        back = Gtk.Button(label="Back")
        back.add_css_class("pill")
        back.connect("clicked", lambda *_: (self._cleanup(), self.stack.set_visible_child_name("form")))
        btns.append(back)
        inst = Gtk.Button(label="Install")
        inst.add_css_class("pill")
        inst.add_css_class("destructive-action" if rep.errors else "suggested-action")
        inst.connect("clicked", lambda *_: self._install(from_file))
        btns.append(inst)
        bg = Adw.PreferencesGroup()
        bg.add(btns)
        page.add(bg)
        self.review_holder.set_child(page)
        self.stack.set_visible_child_name("review")

    def _install(self, from_file):
        f = self.fetched
        allow = bool(self.allow_row and self.allow_row.get_active())
        loaded = self.win.loaded_uuids()
        self.stack.set_visible_child_name("loading")

        def work():
            if from_file:
                return self.win.store.install_file(f.zip_path, loaded, allow)
            return self.win.store.install_fetched(f, loaded, allow)

        def done(res, err):
            if err:
                self.stack.set_visible_child_name("review")
                dlg = Adw.AlertDialog(heading="Install Failed", body=str(err))
                dlg.add_response("ok", "OK")
                dlg.present(self)
                return
            self.close()
            self.win.after_install(res)

        net.run_async(work, done)


class TunaPackageDialog(Adw.Dialog):
    """Install a Tuna Desktop extension from a .tuna-extension.zip link or file:
    shows what's in it, what enabling it grants and that nobody reviewed it."""

    def __init__(self, window, url: str = "", file_path: str = "", sha256: str = ""):
        super().__init__(title="Install a Tuna Extension", content_width=560, content_height=640)
        self.win = window
        self.zip_path = None
        self.sha = ""
        self.link_sha256 = (url.strip(), sha256) if sha256 else None  # holds for that link only
        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        view.set_content(self.stack)
        self.set_child(view)
        self.connect("closed", self._cleanup)

        page = Adw.PreferencesPage()
        page.add(Adw.PreferencesGroup(description=(
            "Paste a link to a .tuna-extension.zip package, or choose one from your computer. A package "
            "holds the extension's manifest and its program. Nothing is installed until you confirm.")))
        g = Adw.PreferencesGroup()
        self.url_row = Adw.EntryRow(title="Package link (https://…)", text=url)
        self.url_row.connect("entry-activated", lambda *_: self.lookup())
        g.add(self.url_row)
        page.add(g)
        btns = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER, margin_top=12)
        look = Gtk.Button(label="Look Up")
        look.add_css_class("pill")
        look.add_css_class("suggested-action")
        look.connect("clicked", lambda *_: self.lookup())
        btns.append(look)
        choose = Gtk.Button(label="Choose a File…")
        choose.add_css_class("pill")
        choose.connect("clicked", self._choose_file)
        btns.append(choose)
        bg = Adw.PreferencesGroup()
        bg.add(btns)
        page.add(bg)
        self.stack.add_named(page, "form")
        self.stack.add_named(loading_page("Fetching and checking…"), "loading")
        self.review_holder = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.stack.add_named(self.review_holder, "review")
        if file_path:
            self._use_file(file_path)
        elif url:
            self.lookup()

    def _cleanup(self, *_):
        if self.zip_path:
            self.zip_path.unlink(missing_ok=True)
            self.zip_path = None

    def _choose_file(self, *_):
        fd = Gtk.FileDialog(title="Choose a Tuna Extension Package")
        filt = Gtk.FileFilter(name="Tuna extension packages")
        filt.add_pattern("*.zip")
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(filt)
        fd.set_filters(store)

        def done(d, res):
            try:
                f = d.open_finish(res)
            except Exception:  # noqa: BLE001 - cancelled
                return
            if f and f.get_path():
                self._use_file(f.get_path())

        fd.open(self.win, None, done)

    def _use_file(self, path):
        self.stack.set_visible_child_name("loading")
        net.run_async(lambda: net.copy_local(path, ".zip"), lambda p, err: self._show(p, err, path))

    def lookup(self):
        url = self.url_row.get_text().strip()
        if urllib.parse.urlparse(url).scheme != "https":
            self.win.toast("Package links must start with https://")
            return
        expect = self.link_sha256[1] if self.link_sha256 and self.link_sha256[0] == url else None
        self.stack.set_visible_child_name("loading")
        net.run_async(net.download_to_file, lambda p, err: self._show(p, err, url), url,
                      sha256=expect, suffix=".zip")

    def _show(self, path, err, source):
        self._cleanup()
        insp = None
        if not err:
            self.zip_path = path
            try:
                insp = tuna.inspect_package(path)
                self.sha = net.sha256_file(path)
            except installer.InstallError as e:
                err = e
        if err:
            self.stack.set_visible_child_name("form")
            dlg = Adw.AlertDialog(heading="Couldn't Use This Package", body=str(err))
            dlg.add_response("ok", "OK")
            dlg.present(self)
            return
        m = insp.manifest
        page = Adw.PreferencesPage()
        head = Adw.PreferencesGroup()
        title = Gtk.Label(label=m.name, xalign=0, wrap=True)
        title.add_css_class("title-2")
        head.add(title)
        if m.description:
            d = Gtk.Label(label=m.description[:600], xalign=0, wrap=True)
            d.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            d.add_css_class("dim-label")
            head.add(d)
        page.add(head)
        facts = Adw.PreferencesGroup(title="What will be installed")
        facts.add(Adw.ActionRow(title="Extension id", subtitle=m.id, subtitle_selectable=True))
        facts.add(Adw.ActionRow(title="From", subtitle=source, subtitle_selectable=True))
        if m.license:
            facts.add(Adw.ActionRow(title="License", subtitle=m.license))
        facts.add(Adw.ActionRow(title="SHA-256", subtitle=self.sha, subtitle_selectable=True))
        facts.add(Adw.ActionRow(title="Files", subtitle=f"{len(insp.files)} files, "
                                f"{max(1, insp.unpacked_size // 1024)} KB"))
        if m.id in self.win.installed:
            facts.add(Adw.ActionRow(title="Already installed", subtitle="This will replace the installed copy."))
        page.add(facts)
        caps = Adw.PreferencesGroup(title="What it can do", description=(
            "Turning it on grants exactly these." if m.capabilities else "It asks for no capabilities."))
        for c in m.capabilities:
            caps.add(Adw.ActionRow(title=tuna.CAPABILITIES[c], subtitle=c))
        page.add(caps)
        warn = Adw.PreferencesGroup()
        w = Gtk.Label(xalign=0, wrap=True, label=(
            "Nobody has reviewed this package, and the app can't read what its program does. It runs with "
            "the same access to your files and accounts as you have; capabilities only limit what it can do "
            "to the Tuna shell. Install it only if you trust where it came from."))
        w.add_css_class("warning-box")
        warn.add(w)
        page.add(warn)
        row = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER, margin_top=6)
        back = Gtk.Button(label="Back")
        back.add_css_class("pill")
        back.connect("clicked", lambda *_: (self._cleanup(), self.stack.set_visible_child_name("form")))
        row.append(back)
        go = Gtk.Button(label="Install")
        go.add_css_class("pill")
        go.add_css_class("suggested-action")
        go.connect("clicked", lambda *_: self._install(source))
        row.append(go)
        bg = Adw.PreferencesGroup()
        bg.add(row)
        page.add(bg)
        self.review_holder.set_child(page)
        self.stack.set_visible_child_name("review")

    def _install(self, source):
        path, loaded = self.zip_path, self.win.loaded_uuids()
        self.stack.set_visible_child_name("loading")

        def work():
            res = self.win.store.install_file(path, loaded)
            installer.save_origin(res.uuid, {"source": "zip" if source.startswith("https:") else "file",
                                             "git": source if source.startswith("https:") else "",
                                             "sha256": self.sha, "trust": "unreviewed", "version": ""})
            return res

        def done(res, err):
            if err:
                self.stack.set_visible_child_name("review")
                dlg = Adw.AlertDialog(heading="Install Failed", body=str(err))
                dlg.add_response("ok", "OK")
                dlg.present(self)
                return
            self.close()
            self.win.after_install(res)

        net.run_async(work, done)


class SubmitDialog(Adw.Dialog):
    """Publish an extension to an Extensions Store catalog without going
    through extensions.gnome.org. The app checks the code locally, then
    opens a prefilled submission on the catalog's GitHub repository, where
    CI repeats the checks, builds a pinned zip and a maintainer reviews it."""

    def __init__(self, window):
        super().__init__(title="Submit an Extension", content_width=600, content_height=720)
        self.win = window
        self.fetched = None
        self.report = None
        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        view.set_content(self.stack)
        self.set_child(view)
        self.connect("closed", lambda *_: self.fetched and self.fetched.cleanup())

        page = Adw.PreferencesPage()
        g = Adw.PreferencesGroup(title="Your extension", description=(
            "Submissions go to the GNOME Extensions Store catalog, not extensions.gnome.org. The catalog "
            "pins the exact commit you submit, builds the zip itself and publishes it with a checksum "
            "once a maintainer has read the code."))
        self.url = Adw.EntryRow(title="Public git repository")
        self.ref = Adw.EntryRow(title="Tag or commit to publish")
        self.sub = Adw.EntryRow(title="Folder inside the repository (optional)")
        for r in (self.url, self.ref, self.sub):
            g.add(r)
        page.add(g)
        b = Gtk.Button(label="Check My Extension", halign=Gtk.Align.CENTER, margin_top=12)
        b.add_css_class("pill")
        b.add_css_class("suggested-action")
        b.connect("clicked", self._check)
        bg = Adw.PreferencesGroup()
        bg.add(b)
        page.add(bg)
        self.stack.add_named(page, "repo")
        self.stack.add_named(loading_page("Fetching and checking your code…"), "loading")
        self.result_holder = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.stack.add_named(self.result_holder, "result")

    def _check(self, *_):
        if not self.ref.get_text().strip():
            self.win.toast("Enter the tag or commit to publish, so reviewers see exactly that code.")
            return
        try:
            g = gitsource.parse(self.url.get_text(), self.ref.get_text().strip(),
                                self.sub.get_text().strip().strip("/"))
        except gitsource.SourceError as e:
            self.win.toast(str(e))
            return
        if g.forge == "zip":
            self.win.toast("Submit a git repository, not a zip, so the catalog can build from source.")
            return
        g.subdir = g.subdir or ""
        self.stack.set_visible_child_name("loading")

        # Always check the source at the pinned commit, never a release zip.
        net.run_async(_fetch_source, self._checked, g)

    def _checked(self, fetched, err):
        if err:
            self.stack.set_visible_child_name("repo")
            dlg = Adw.AlertDialog(heading="Couldn't Check This Repository", body=str(err))
            dlg.add_response("ok", "OK")
            dlg.present(self)
            return
        self.fetched = fetched
        self.report = review.check_tree(fetched.source_tree)
        meta = self.report.metadata
        page = Adw.PreferencesPage()
        head = Adw.PreferencesGroup(title=meta.get("name", "Your extension"),
                                    description=f"{meta.get('uuid', '')} at {fetched.commit[:12]}")
        page.add(head)
        page.add(_findings_group(self.report, "Checks"))

        if not self.report.passed:
            g = Adw.PreferencesGroup()
            lab = Gtk.Label(wrap=True, xalign=0, label=(
                "Fix the problems marked with a red icon, push a new tag, then check again. Warnings "
                "won't block a submission, but reviewers will ask about them."))
            lab.add_css_class("warning-box")
            g.add(lab)
            page.add(g)
            back = Gtk.Button(label="Check Again", halign=Gtk.Align.CENTER)
            back.add_css_class("pill")
            back.connect("clicked", lambda *_: self.stack.set_visible_child_name("repo"))
            bg = Adw.PreferencesGroup()
            bg.add(back)
            page.add(bg)
            self.result_holder.set_child(page)
            self.stack.set_visible_child_name("result")
            return

        info = Adw.PreferencesGroup(title="Store listing")
        self.summary = Adw.EntryRow(title="One-line summary")
        self.summary.set_text(str(meta.get("description", "")).split("\n")[0][:120])
        info.add(self.summary)
        self.license = Adw.EntryRow(title="License (SPDX id, for example GPL-2.0-or-later)")
        info.add(self.license)
        cats = Gtk.StringList.new(CATEGORIES)
        self.category = Adw.ComboRow(title="Category", model=cats)
        info.add(self.category)
        page.add(info)
        shots = Adw.PreferencesGroup(title="Screenshots", description=(
            "Links to PNG or JPEG images in your repository or release. The catalog copies them, so they "
            "keep working. The first one is the banner image."))
        self.shot_rows = []
        for i in range(4):
            r = Adw.EntryRow(title=f"Screenshot {i + 1} link" + (" (required)" if i == 0 else ""))
            self.shot_rows.append(r)
            shots.add(r)
        page.add(shots)

        btns = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER, margin_top=6)
        copy = Gtk.Button(label="Copy as JSON")
        copy.add_css_class("pill")
        copy.connect("clicked", lambda *_: (self.get_clipboard().set(json.dumps(self._entry(), indent=2)),
                                            self.win.toast("Copied the catalog entry")))
        btns.append(copy)
        go = Gtk.Button(label="Open Submission on GitHub")
        go.add_css_class("pill")
        go.add_css_class("suggested-action")
        go.connect("clicked", self._open)
        btns.append(go)
        bg = Adw.PreferencesGroup(description=(
            "This opens a prefilled form in your browser. Nothing is sent until you press Create there. "
            "You'll need a GitHub account; if you don't use GitHub, copy the JSON and send it to the "
            "catalog maintainers another way."))
        bg.add(btns)
        page.add(bg)
        self.result_holder.set_child(page)
        self.stack.set_visible_child_name("result")

    def _entry(self) -> dict:
        meta = self.report.metadata
        g = self.fetched.ref
        return {
            "uuid": meta.get("uuid"),
            "name": meta.get("name"),
            "summary": self.summary.get_text().strip(),
            "license": self.license.get_text().strip(),
            "categories": [CATEGORIES[self.category.get_selected()]],
            "source": {"git": g.web_url if g.forge != "git" else g.url, "commit": self.fetched.commit,
                       "ref": g.ref, "subdir": g.subdir},
            "screenshots": [{"url": r.get_text().strip()} for r in self.shot_rows if r.get_text().strip()],
        }

    def _open(self, *_):
        e = self._entry()
        if not e["screenshots"]:
            self.win.toast("Add at least one screenshot link.")
            return
        if not e["summary"]:
            self.win.toast("Add a one-line summary.")
            return
        base = self.win.submit_repo() or DEFAULT_SUBMIT_REPO
        q = {
            "template": "submit-extension.yml",
            "title": f"Submit: {e['name']} ({e['uuid']})",
            "repository": e["source"]["git"],
            "commit": e["source"]["commit"],
            "folder": e["source"]["subdir"],
            "summary": e["summary"],
            "license": e["license"],
            "category": e["categories"][0],
            "screenshots": "\n".join(s["url"] for s in e["screenshots"]),
        }
        url = f"{base.rstrip('/')}/issues/new?{urllib.parse.urlencode(q)}"
        Gtk.UriLauncher(uri=url).launch(self.win, None, None, None)
        self.win.toast("Opened the submission form in your browser")


def _fetch_source(g: gitsource.GitRef) -> gitsource.Fetched:
    """Like gitsource.fetch, but skips release zips so the checks read the
    real source at the pinned commit."""
    g2 = gitsource.GitRef(**{**g.__dict__})
    # A non-empty subdir makes the forge fetchers skip releases.
    g2.subdir = g.subdir or "."
    f = gitsource.fetch(g2)
    f.ref = g
    return f


class SourcesDialog(Adw.PreferencesDialog):
    def __init__(self, window):
        super().__init__(title="Sources")
        self.win = window
        page = Adw.PreferencesPage()
        g = Adw.PreferencesGroup(title="extensions.gnome.org", description=(
            "Browse and install from GNOME's own extension site. Installs go through GNOME Shell, "
            "which asks you to confirm."))
        self.ego = Adw.SwitchRow(title="Show extensions.gnome.org", active=window.store.cfg.use_ego)
        self.ego.connect("notify::active", self._toggle_ego)
        g.add(self.ego)
        g.set_visible(window.store.platform == "gnome")  # nothing there for Tuna Desktop
        page.add(g)
        self.cats = Adw.PreferencesGroup(title="Catalogs", description=(
            "Catalogs list extensions reviewed by their maintainers, with pinned downloads and checksums."))
        page.add(self.cats)
        add = Adw.PreferencesGroup(title="Add a catalog")
        self.add_row = Adw.EntryRow(title="Catalog link (https://…/index.json)", show_apply_button=True)
        self.add_row.connect("apply", self._add)
        add.add(self.add_row)
        page.add(add)
        self.add(page)
        self._fill()

    def _fill(self):
        if hasattr(self, "_rows"):
            for r in self._rows:
                self.cats.remove(r)
        self._rows = []
        for c in self.win.store.cfg.catalogs:
            r = Adw.ActionRow(title=c.name, subtitle=c.url, subtitle_selectable=True)
            if c.origin == "distributor":
                r.add_suffix(Gtk.Label(label="From your system", css_classes=["dim-label"]))
            elif c.origin == "user":
                b = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Remove")
                b.add_css_class("flat")
                b.connect("clicked", lambda *_, u=c.url: (self.win.store.cfg.remove_catalog(u), self._fill(),
                                                          self.win.reload()))
                r.add_suffix(b)
            self.cats.add(r)
            self._rows.append(r)

    def _toggle_ego(self, row, _p):
        self.win.store.cfg.use_ego = row.get_active()
        self.win.store.cfg.save()
        self.win.reload()

    def _add(self, row):
        url = row.get_text().strip()
        if urllib.parse.urlparse(url).scheme != "https":
            self.win.toast("Catalog links must start with https://")
            return
        self.win.store.cfg.add_catalog(urllib.parse.urlparse(url).hostname or url, url)
        row.set_text("")
        self._fill()
        self.win.reload()


def confirm_add_catalog(window, url: str):
    dlg = Adw.AlertDialog(heading="Add This Catalog?", body=(
        f"{url}\n\nIts maintainers decide which extensions it lists and review their code. Add it only "
        "if you trust them."))
    dlg.add_response("cancel", "Cancel")
    dlg.add_response("add", "Add Catalog")
    dlg.set_response_appearance("add", Adw.ResponseAppearance.SUGGESTED)

    def resp(_d, r):
        if r == "add":
            window.store.cfg.add_catalog(urllib.parse.urlparse(url).hostname or url, url)
            window.reload()

    dlg.connect("response", resp)
    dlg.present(window)


__all__ = ["LinkInstallDialog", "SubmitDialog", "SourcesDialog", "confirm_add_catalog", "links"]


class UpgradeDialog(Adw.PreferencesDialog):
    """Which installed extensions have a release for a newer GNOME."""

    def __init__(self, window):
        super().__init__(title="Check GNOME Upgrade", content_width=560, content_height=620)
        self.win = window
        self.run_id = 0
        current = (window.store.shell_version or "0").split(".")[0]
        self.current = int(current) if current.isdigit() else 0
        page = Adw.PreferencesPage()
        self.add(page)
        top = Adw.PreferencesGroup(description="See which of your extensions are ready before you upgrade.")
        newest = self.current or 50
        self.target = Adw.SpinRow.new_with_range(newest, newest + 5, 1)
        self.target.set_title("GNOME version")
        self.target.set_value(newest + 1)
        self.target.connect("notify::value", lambda *_: self.check())
        top.add(self.target)
        self.summary = Adw.ActionRow(title="Checking…")
        top.add(self.summary)
        page.add(top)
        self.page = page
        self.results = None
        self.check()

    def check(self):
        self.run_id += 1
        run, target = self.run_id, int(self.target.get_value())
        mine = [i for i in self.win.installed.values() if not i.is_system]
        self.summary.set_title("Checking…")
        self.summary.set_subtitle("")

        def done(res, err):
            if run == self.run_id:
                self._show(target, res, err)

        net.run_async(self.win.store.upgrade_support, done, mine, target)

    def _show(self, target, results, err):
        if self.results is not None:
            self.page.remove(self.results)
            self.results = None
        if err:
            self.summary.set_title("Couldn't check")
            self.summary.set_subtitle(GLib.markup_escape_text(str(err)))
            return
        if not results:
            self.summary.set_title("You haven't installed any extensions")
            return
        ready = sum(1 for _, s in results if s == "yes")
        self.summary.set_title(f"{ready} of {len(results)} ready for GNOME {target}")
        g = Adw.PreferencesGroup(title="Your Extensions")
        words = {"yes": ("Ready", "success"), "no": ("Not yet", "warning"), "unknown": ("Unknown", "dim-label")}
        for inst, state in sorted(results, key=lambda r: (r[1] == "yes", r[0].name.lower())):
            row = Adw.ActionRow(title=GLib.markup_escape_text(inst.name))
            label, css = words[state]
            tag = Gtk.Label(label=label)
            tag.add_css_class(css)
            row.add_suffix(tag)
            if state != "yes" and inst.path:
                b = Gtk.Button(label="Port…", valign=Gtk.Align.CENTER,
                               tooltip_text=f"Have a coding agent make it work on GNOME {target}")
                b.connect("clicked", lambda _b, i=inst: PortDialog(self.win, i, target).present(self))
                row.add_suffix(b)
            g.add(row)
        self.results = g
        self.page.add(g)


class PortDialog(Adw.PreferencesDialog):
    """Hand an extension to the user's coding agent to port and test."""

    def __init__(self, window, inst, target: int):
        super().__init__(title=f"Port to GNOME {target}", content_width=560, content_height=560)
        self.win = window
        self.folder = None
        page = Adw.PreferencesPage()
        self.add(page)
        g = Adw.PreferencesGroup(
            title=GLib.markup_escape_text(inst.name),
            description="This copies the extension into a folder with instructions and a test that runs it "
                        f"in GNOME {target} inside a container (needs Podman or Docker). Your agent runs on "
                        "your computer with your permissions, and reads code somebody else wrote: check what "
                        "it does.")
        page.add(g)
        self.agent = Adw.ComboRow(title="Agent")
        self.agent.set_model(Gtk.StringList.new([name for name, _ in porting.AGENTS]))
        self.agent.connect("notify::selected", lambda *_: self._update())
        g.add(self.agent)
        self.command = Adw.ActionRow(title="", subtitle_selectable=True)
        self.command.add_css_class("property")
        copy = Gtk.Button(icon_name="edit-copy-symbolic", tooltip_text="Copy", valign=Gtk.Align.CENTER)
        copy.add_css_class("flat")
        copy.connect("clicked", lambda *_: (self.get_clipboard().set(self._text()), self.win.toast("Copied")))
        self.command.add_suffix(copy)
        g.add(self.command)
        folder = Adw.ActionRow(title="Porting folder", activatable=True)
        folder.add_suffix(Gtk.Image(icon_name="folder-open-symbolic"))
        folder.connect("activated", lambda *_: self._open())
        g.add(folder)
        try:
            self.folder = porting.prepare(inst.uuid, inst.name, inst.path, target)
            folder.set_subtitle(GLib.markup_escape_text(str(self.folder)))
            self._update()
        except (OSError, ValueError) as e:
            self.command.set_title("Couldn't set up the folder")
            self.command.set_subtitle(GLib.markup_escape_text(str(e)))

    def _text(self) -> str:
        return porting.command(porting.AGENTS[self.agent.get_selected()][1], self.folder)

    def _update(self):
        if self.folder is None:
            return
        desktop_app = porting.AGENTS[self.agent.get_selected()][1] is None
        self.command.set_title("Open the folder there, then paste" if desktop_app else "Run in a terminal")
        self.command.set_subtitle(GLib.markup_escape_text(self._text()))

    def _open(self):
        if self.folder is not None:
            Gtk.FileLauncher(file=Gio.File.new_for_path(str(self.folder))).launch(self.win, None, None)
