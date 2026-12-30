"""Optional, local Git evidence. It never publishes or rewrites files or references."""
from __future__ import annotations

from collections import defaultdict
import hashlib
import os
from pathlib import Path
import re
import subprocess


class GitHistory:
    def __init__(self, base: Path):
        self.base = base
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0",
                        GIT_NO_REPLACE_OBJECTS="1")
        root = self.git("rev-parse", "--show-toplevel")
        if Path(os.fsdecode(root.rstrip(b"\n"))).resolve() != base:
            raise ValueError("--git requires the authorized Git worktree root as --root")
        self.head = self.git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
        self.heads, self.index, self.events = {}, {}, {}

    def git(self, *args, optional=False):
        try:
            proc = subprocess.run(["git", "--no-optional-locks", "--literal-pathspecs", "-c",
                                   "core.fsmonitor=false", "-c", "protocol.allow=never", *args],
                                  cwd=self.base, env=self.env, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, timeout=20)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Git history query timed out") from exc
        if proc.returncode:
            if optional:
                return None
            raise ValueError("Local Git history unavailable. Check the root and HEAD or omit --git.")
        return proc.stdout

    def load(self, paths):
        # Keep each native command well below platform command-line limits.
        names = [p.relative_to(self.base).as_posix() for p in paths]
        for offset in range(0, len(names), 32):
            group = names[offset:offset + 32]
            for raw in self.git("ls-tree", "-z", self.head, "--", *group).split(b"\0"):
                if not raw:
                    continue
                props, path = raw.split(b"\t", 1)
                self.heads[os.fsdecode(path)] = props.split()[2].decode("ascii")
            for raw in self.git("ls-files", "-s", "-z", "--", *group).split(b"\0"):
                if not raw:
                    continue
                props, path = raw.split(b"\t", 1)
                mode, oid, stage = props.split()
                if mode not in (b"100644", b"100755"):
                    raise ValueError("Expected a regular file in the index")
                if stage != b"0":
                    raise ValueError("Unmerged index entries. Resolve or inspect files without --git.")
                self.index[os.fsdecode(path)] = oid.decode("ascii")

    def snapshot(self, path, data):
        name = path.relative_to(self.base).as_posix()
        # Raw blob identity, deliberately without invoking user-defined Git filters.
        algo = "sha1" if len(self.head) == 40 else "sha256"
        actual = hashlib.new(algo, b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()
        staged, recorded = self.index.get(name), self.heads.get(name)
        return ({"head": self.head, "index": staged, "committed": recorded},
                {"head": self.head, "index_differs_from_head": staged != recorded,
                 "worktree_differs_from_index": actual != staged, "untracked": staged is None and recorded is None})

    def compare_history(self, versions):
        """Group reviewed paths by base. Report even a change reverted before this check."""
        groups = defaultdict(list)
        for path, previous in versions:
            if previous != self.head:
                groups[previous].append(path)
        for previous, paths in groups.items():
            if (not isinstance(previous, str) or not re.fullmatch(r"[a-f0-9]{%d}" % len(self.head), previous)
                    or self.git("merge-base", "--is-ancestor", previous, self.head, optional=True) is None):
                self.events.update(dict.fromkeys(paths, "history-gap"))
                continue
            for pos in range(0, len(paths), 32):
                batch = {path.relative_to(self.base).as_posix(): path for path in paths[pos:pos + 32]}
                output = self.git("log", "--format=", "--no-notes", "--no-show-signature", "-z", "-m",
                                  "--name-only", "--no-renames", "--no-ext-diff", "--no-textconv",
                                  "--full-history", previous + ".." + self.head, "--", *batch)
                for raw in output.split(b"\0"):
                    if raw:
                        name = os.fsdecode(raw)
                        if name not in batch:
                            raise ValueError("Unexpected path in local history")
                        self.events[batch[name]] = "history"

    def release_versions(self, path, *, staged, since):
        """Read only the named path as staged, or at commits in the allowed range."""
        name = path.relative_to(self.base).as_posix()
        if staged:
            self.load([path])
            if name not in self.index:
                raise ValueError("Selected path is absent from the Git index")
            yield "index", self.git("cat-file", "blob", self.index[name])
            return
        if not since or not re.fullmatch(r"[a-f0-9]{%d}" % len(self.head), since):
            raise ValueError("Specify a full local commit ID as --since")
        if (self.git("merge-base", "--is-ancestor", since, self.head, optional=True) is None
                or self.git("rev-parse", "--is-shallow-repository").strip() != b"false"):
            raise ValueError("Check ancestry in a complete local history")
        touched = self.git("rev-list", "--full-history", since + ".." + self.head,
                           "--", name).decode("ascii").splitlines()
        # Always inspect the released tip, even if identical to the base.
        for commit in dict.fromkeys([self.head, *touched]):
            raw = self.git("ls-tree", "-z", commit, "--", name)
            if not raw:
                if commit == self.head:
                    raise ValueError("Selected path is absent from the released tip")
                continue
            props, found = raw.rstrip(b"\0").split(b"\t", 1)
            mode, kind, oid = props.split()
            if os.fsdecode(found) != name or kind != b"blob" or mode not in (b"100644", b"100755"):
                raise ValueError("Unexpected Git tree entry in the selected range")
            yield commit, self.git("cat-file", "blob", oid.decode("ascii"))
