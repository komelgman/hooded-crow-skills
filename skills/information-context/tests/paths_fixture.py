"""Synthetic data for standalone CLI and artifact checks."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest

import yaml


PACKAGE = Path(__file__).resolve().parents[1]


def fields(key, kind="decision", title="Download window", target="task:reports"):
    return {"document-role": "context", "context-id": key, "context-type": kind,
            "context-status": "accepted" if kind == "decision" else "open",
            "context-summary": title, "context-applies-to": [target],
            "context-provenance": [{"kind": "dialogue", "ref": "thread://synthetic",
                                    "locator": "Window", "revision": None, "role": "user"}]}


def note(path, meta, body):
    path.write_text("---\n" + yaml.safe_dump(meta, sort_keys=False, allow_unicode=True) +
                    "---\n# " + meta["context-summary"] + "\n\n" + body + "\n", encoding="utf-8")
    return path


def question(body="Consider 48 hours.", target="#download", key="q-window"):
    props = fields(key, "question", "Longer window?", target)
    data = {field: props["context-" + field.replace("_", "-")]
            for field in ("id", "status", "provenance", "applies_to")}
    return ("> [!agent-question]- Longer window?\n> <!-- task-context " +
            json.dumps(data, ensure_ascii=False) + " -->\n> " + body + "\n")


def snapshot(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


class CommandTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.project = self.root / "Настройки 例"
        self.project.mkdir()
        self.guide = self.project / "guide.md"
        self.guide.write_text("# Download\n\n24 hours after completion.\n\n" +
                              question() + "\nDownload again.\n", encoding="utf-8")
        self.notes = self.project / "notes"
        self.notes.mkdir()
        self.target = self.notes / "window.md"

    def cli(self, name, *args, ok=True, env=None):
        proc = subprocess.run([sys.executable, "-B", str(PACKAGE / "scripts" / (name + ".py")),
                               *map(str, args), "--format", "json"], cwd=self.root, timeout=30,
                              capture_output=True, encoding="utf-8",
                              env={**os.environ, "PYTHONUTF8": "0", "PYTHONIOENCODING": "ascii",
                                   **(env or {})})
        self.assertEqual(proc.returncode, 0 if ok else 1, (proc.stdout + proc.stderr)[:2000])
        value = json.loads(proc.stdout)
        self.assertEqual(value["complete"], ok, proc.stdout[:900])
        return value

    def find(self, *args, **kwargs):
        return self.cli("find_context", "--input", self.project, *args, **kwargs)

def fixture_git(folder, *args, data=None):
    """Run Git only in a freshly created synthetic fixture, outside personal configuration."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    return subprocess.check_output(["git", "-c", "user.name=Test", "-c", "user.email=user@example.invalid",
                                    "-c", "core.hooksPath=" + os.devnull, "-c", "core.autocrlf=false", *args],
                                   input=data, cwd=folder, env=env, stderr=subprocess.PIPE, timeout=15)
