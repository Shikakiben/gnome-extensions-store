# SPDX-License-Identifier: GPL-3.0-or-later
"""Set up a folder where a coding agent can port an extension to a newer GNOME.

The app never runs the agent itself: from the Flatpak that would take a full
sandbox escape. It writes the sources, the task and a test, and gives the user
the command to run.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from pathlib import Path

KIT = Path(__file__).parent / "porting_kit"
PROMPT = "Read TASK.md and do what it says."

# (name, command and flags before the prompt); None for desktop apps, where
# the user opens the folder and pastes the prompt.
AGENTS = [("Claude Code", ["claude"]), ("Codex", ["codex"]), ("Copilot CLI", ["copilot", "-i"]),
          ("Antigravity CLI (agy)", ["agy", "-i"]), ("OMP", ["omp"]), ("Pi", ["pi"]),
          ("Claude Desktop", None), ("Antigravity", None)]


def ports_dir() -> Path:
    return Path(os.environ.get("EXTSTORE_PORTS_DIR") or Path.home() / "ExtensionPorts")


def command(agent: list[str] | None, folder: Path) -> str:
    """What the user copies: a shell command, or just the prompt."""
    if agent is None:
        return PROMPT
    return f"cd {shlex.quote(str(folder))} && {shlex.join([*agent, PROMPT])}"


def prepare(uuid: str, name: str, source: str | Path, target: int) -> Path:
    """Create the porting folder, or return it untouched if it already exists
    so an agent's work is never overwritten."""
    if not uuid or "/" in uuid or uuid.startswith("."):
        raise ValueError(f"Not an extension id: {uuid!r}")
    folder = ports_dir() / f"{uuid}-gnome{target}"
    if (folder / "TASK.md").exists():
        return folder
    values = {"@UUID@": uuid, "@NAME@": " ".join(name.split()), "@TARGET@": str(target),
              "@FEDORA@": str(target - 6)}  # Fedora 44 ships GNOME 50

    def fill(src: Path, dest: Path):
        text = src.read_text()
        for key, value in values.items():
            text = text.replace(key, value)
        dest.write_text(text)

    (folder / "kit").mkdir(parents=True, exist_ok=True)
    # Symlinks are copied as links, so nothing outside the extension is pulled in.
    shutil.copytree(source, folder / "extension", symlinks=True, dirs_exist_ok=True)
    for f in ("Containerfile", "run.sh", "in_shell.py"):
        shutil.copyfile(KIT / f, folder / "kit" / f)
    fill(KIT / "test.sh", folder / "test.sh")
    (folder / "test.sh").chmod(0o755)
    for doc in ("AGENTS.md", "CLAUDE.md"):
        (folder / doc).write_text("Your task is in TASK.md.\n")
    (folder / ".gitignore").write_text("dist/\nbuild.log\nTASK.md\n")
    git = ["git", "-C", str(folder), "-c", "user.name=Extensions Store", "-c", "user.email=store@localhost"]
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "As installed"]):
        subprocess.run(git + args, check=False, capture_output=True)
    fill(KIT / "TASK.md", folder / "TASK.md")  # last: marks the folder complete
    return folder
