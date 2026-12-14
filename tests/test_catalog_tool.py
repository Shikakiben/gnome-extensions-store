"""The catalog maintainer tool: submission issue -> entry -> published index."""
import importlib.util
import io
import json
import os
import subprocess
import sys
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from test_core import FIXTURE, Env  # noqa: E402

spec = importlib.util.spec_from_file_location("catalog_tool", HERE.parent / "tools" / "catalog.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64


class TestCatalogTool(Env):
    def run_tool(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = tool.main(list(args))
        return code, buf.getvalue()

    def test_submission_then_build(self):
        os.environ["EXTSTORE_ALLOW_FILE_GIT"] = "1"
        repo = self.tmp / "upstream"
        subprocess.run(["cp", "-r", str(FIXTURE), str(repo)], check=True)
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e")
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
        subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-qm", "v1"], check=True, env=env)
        commit = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True,
                                capture_output=True, text=True).stdout.strip()
        shot = self.tmp / "shot.png"
        shot.write_bytes(PNG)
        body = self.tmp / "body.md"
        body.write_text(
            f"### Repository\n\nfile://{repo}\n\n### Commit\n\n{commit}\n\n"
            "### Folder inside the repository\n\n_No response_\n\n### One-line summary\n\nWaves.\n\n"
            "### License\n\nGPL-2.0-or-later\n\n### Category\n\nPanel\n\n"
            f"### Screenshots\n\nfile://{shot}\nnot a link\n")
        cat = self.tmp / "cat"
        (cat / "extensions").mkdir(parents=True)
        (cat / "catalog.json").write_text(json.dumps({"name": "Test", "sections": [
            {"id": "f", "title": "Featured", "uuids": ["hello@extstore.example", "gone@x"]}]}))

        code, out = self.run_tool("submission", "--issue-body", str(body), "--out-dir", str(cat / "extensions"))
        res = json.loads(out)
        self.assertTrue(res["ok"], res)
        entry = json.loads((cat / "extensions" / "hello@extstore.example.json").read_text())
        self.assertEqual(entry["review"]["status"], "pending")
        self.assertEqual(entry["releases"][0]["commit"], commit)
        self.assertEqual(len(entry["screenshots"]), 1)

        # Pending entries are left out of the published index.
        self.run_tool("build", "--out", str(self.tmp / "site"), "--catalog-dir", str(cat), "--strict")
        idx = json.loads((self.tmp / "site" / "index.json").read_text())
        self.assertEqual(idx["extensions"], [])

        entry["review"] = {"status": "reviewed", "by": "someone", "date": "2026-12-14"}
        (cat / "extensions" / "hello@extstore.example.json").write_text(json.dumps(entry))
        code, out = self.run_tool("build", "--out", str(self.tmp / "site"), "--catalog-dir", str(cat), "--strict")
        self.assertEqual(code, 0, out)
        idx = json.loads((self.tmp / "site" / "index.json").read_text())
        rel = idx["extensions"][0]["releases"][0]
        self.assertTrue((self.tmp / "site" / rel["download"]).exists())
        self.assertEqual(idx["sections"][0]["uuids"], ["hello@extstore.example"])

        # The app reads it and installs the pinned zip after checking its sha256.
        from extstore.sources import catalog
        c = catalog.parse(idx, (self.tmp / "site" / "index.json").as_uri())
        self.assertEqual(c.listings[0].releases[0].sha256, rel["sha256"])

    def test_rejects_short_commit(self):
        with self.assertRaises(tool.CatalogToolError):
            tool.fetch_at("https://example.org/x.git", "abc123")
