import unittest
from types import SimpleNamespace
from unittest import mock

from extstore.sources import ego
from extstore.store import Store


class Comments(unittest.TestCase):
    def test_markup_becomes_plain_text(self):
        got = ego.parse_comments([{"comment": "<p>Hi<br>there &amp; <a href='x'>you</a></p>", "rating": 9,
                                   "author": {"username": "a"}, "date": {"standard": "today"},
                                   "is_extension_creator": True}, {"comment": "<p> </p>"}])
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].text, "Hi\nthere & you")
        self.assertEqual((got[0].stars, got[0].by_creator), (5, True))


class Upgrade(unittest.TestCase):
    def test_yes_no_unknown(self):
        def inst(uuid, shells):
            return SimpleNamespace(uuid=uuid, name=uuid, shell_versions=shells)

        listed = mock.Mock(releases=[1], supported_shells=lambda: ["50", "51"])
        old = mock.Mock(releases=[1], supported_shells=lambda: ["49"])
        store = mock.Mock(ego_enabled=True, catalog_listings=lambda: [])
        with mock.patch.object(ego, "info", side_effect=lambda u: {"new": listed, "old": old}.get(u)):
            got = Store.upgrade_support(store, [inst("new", ["50"]), inst("old", ["49"]),
                                                inst("local", ["50"]), inst("mine", ["51.0"])], 51)
        self.assertEqual([s for _, s in got], ["yes", "no", "unknown", "yes"])


class Porting(unittest.TestCase):
    def test_folder_is_set_up_once_and_never_overwritten(self):
        import os, tempfile
        from pathlib import Path
        from extstore import porting

        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"EXTSTORE_PORTS_DIR": tmp}):
            f = porting.prepare("hello@extstore.example", "Hello\nPanel", "tests/fixtures/hello-extension", 51)
            self.assertIn("Hello Panel to GNOME 51", (f / "TASK.md").read_text())
            self.assertIn("FEDORA=45", (f / "test.sh").read_text())
            self.assertTrue(os.access(f / "test.sh", os.X_OK))
            (f / "extension" / "extension.js").write_text("agent's work")
            porting.prepare("hello@extstore.example", "Hello", "tests/fixtures/hello-extension", 51)
            self.assertEqual((f / "extension" / "extension.js").read_text(), "agent's work")
            self.assertIn("claude 'Read TASK.md", porting.command(["claude"], Path("/a b")))
            with self.assertRaises(ValueError):
                porting.prepare("../x", "x", tmp, 51)


class TunaSettingsRules(unittest.TestCase):
    def test_widgets_follow_type_and_range(self):
        try:
            from extstore import tuna_settings as ts
        except ImportError:
            self.skipTest("needs PyGObject")

        def c(vtype, kind="type", allowed=None, **kw):
            got = ts.control_for(vtype, kind, allowed, ts.Row("s", "k", "t", **kw))
            return got and got.kind

        self.assertEqual(c("b"), "switch")
        self.assertEqual(c("s"), "entry")
        self.assertEqual(c("s", "enum", ["a", "b"]), "combo")
        self.assertEqual(c("i", "range", (0, 5)), "spin")
        self.assertEqual(c("i", choices=[("0", "Zero")]), "combo")
        self.assertEqual(c("as"), "string-list")
        self.assertIsNone(c("a{ss}"))
||||||| 554576a


class RecentlyUpdated(unittest.TestCase):
    """extensions.gnome.org's own "updated" field stopped changing in 2023,
    so the order comes from each match's newest version instead."""

    @staticmethod
    def record(uuid, pk):
        return {"uuid": uuid, "name": uuid, "shell_version_map": {"50": {"pk": pk - 5, "version": 1},
                                                                  "51": {"pk": pk, "version": 2}}}

    def test_orders_matches_by_newest_upload(self):
        pages = {1: [self.record("old@x", 100), self.record("new@x", 900)],
                 2: [self.record("mid@x", 500), self.record("new@x", 900)]}
        urls = []

        def fetch(url):
            urls.append(url)
            page = int(url.split("page=")[1].split("&")[0])
            return {"extensions": pages[page], "numpages": 2}

        with mock.patch.object(ego.net, "fetch_json", side_effect=fetch):
            got = ego.query_updated("clip", shell_version="51.1")
        self.assertEqual([l.uuid for l in got], ["new@x", "mid@x", "old@x"])
        self.assertEqual(len(urls), 2, "stops at the last page")
        self.assertTrue(all("/extension-query/" in u and "shell_version=51" in u for u in urls))
        # The records carry versions, so the result tiles aren't all "incompatible".
        self.assertIsNotNone(got[0].release_for("51.1"))

    def test_store_passes_the_running_shell(self):
        store = mock.Mock(ego_enabled=True, shell_version="51.1")
        with mock.patch.object(ego, "query_updated", return_value=[]) as q:
            self.assertEqual(Store.search_ego(store, "clip", sort="updated"), ([], 1))
        q.assert_called_once_with("clip", shell_version="51.1")
