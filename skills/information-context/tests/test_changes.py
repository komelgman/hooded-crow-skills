"""Independent, explicit acknowledgements of actually read sources."""
from paths_fixture import CommandTest, fields, fixture_git, note, snapshot


class ChangesTests(CommandTest):
    def setUp(self):
        super().setUp()
        self.state = self.root / "private"
        self.state.mkdir()

    def changes(self, *args, who="A", **kwargs):
        return self.cli("context_changes", "--root", self.project, "--input", self.project,
                        "--state-dir", self.state, "--task", "download", "--dialog", who, *args, **kwargs)

    def test_partial_ack_stale_read_and_same_id_body_edit(self):
        self.target.write_text("# Other\n\nSecond file\n", encoding="utf-8")
        first = self.changes()["result"]
        self.assertFalse(list(self.state.iterdir()))
        self.assertEqual(len(first["changes"]), 2)
        tokens = [c["token"] for c in first["changes"]]
        self.changes("--ack", tokens[0])
        self.assertEqual(len(self.changes()["result"]["changes"]), 1)
        self.assertEqual(len(self.changes(who="B")["result"]["changes"]), 2)
        self.changes("--ack", tokens[0], who="B", ok=False)
        self.changes("--ack", tokens[1])
        self.assertFalse(self.changes()["result"]["changes"])
        self.guide.write_bytes(self.guide.read_bytes().replace(b"48 hours", b"72 hours PRIVATE-PROBE"))
        shown = self.changes()["result"]["changes"]
        self.assertEqual(len(shown), 1)
        entry = shown[0]
        self.assertIn("q-window", entry["record_ids_in_file"])
        self.assertEqual(entry["sections"][0]["title"], "Download")
        self.guide.write_bytes(self.guide.read_bytes().replace(b"72", b"96"))
        before = snapshot(self.state)
        self.changes("--ack", entry["token"], ok=False)
        self.assertEqual(before, snapshot(self.state))
        now = self.changes()["result"]["changes"][0]
        self.assertNotEqual(now["token"], entry["token"])
        self.changes("--ack", now["token"])
        for blob in snapshot(self.state).values():
            for private in [b"PRIVATE-PROBE", b"q-window", b"guide.md", b"Download"]:
                self.assertNotIn(private, blob)

    def test_scope_revocation_restarts_without_revealing_previous_filenames(self):
        self.target.write_text("# Confidential-Z7\n\nChange", encoding="utf-8")
        first = self.changes()["result"]
        for entry in first["changes"]:
            self.changes("--ack", entry["token"])
        limited = self.changes("--view-root", self.notes)["result"]
        self.assertEqual(limited["baseline"], "new-scope")
        self.assertNotIn("Confidential-Z7", str(limited))
        self.assertNotIn(self.target.name, str(limited))
        self.assertEqual(len(limited["changes"]), 1)
        self.assertEqual(len(self.changes("--access-version", "2")["result"]["changes"]), 2)

    def test_unreadable_is_not_an_acknowledged_deletion(self):
        note(self.target, fields("decision"), "rule")
        for entry in self.changes()["result"]["changes"]:
            self.changes("--ack", entry["token"])
        self.target.write_bytes(b"\xff")
        self.guide.write_bytes(self.guide.read_bytes() + b"\nMore text\n")
        r = self.changes(ok=False)
        self.assertEqual(r["result"]["missing_count"], 0)
        receipt = self.changes("--ack", r["result"]["changes"][0]["token"], ok=False)
        self.assertEqual(receipt["result"]["acknowledged"], 1)
        self.assertEqual(self.changes(ok=False)["result"]["changes"], [])
        self.target.unlink()
        r = self.changes()["result"]
        self.assertEqual(r["missing_count"], 1)
        self.assertNotIn(self.target.name, str(r))
        self.changes("--ack", r["missing_token"])
        self.assertEqual(self.changes()["result"]["missing_count"], 0)

    def test_removed_markdown_scope_and_unsupported_history_do_not_create_git(self):
        token = self.changes()["result"]["changes"][0]["token"]
        self.changes("--ack", token)
        self.guide.unlink()
        self.assertEqual(self.changes()["result"]["missing_count"], 1)
        self.changes("--git", ok=False)
        self.assertFalse((self.project / ".git").exists())

    def test_staged_uncommitted_and_reverted_distinguished_without_touching_index(self):
        def git(*args):
            return fixture_git(self.project, *args)
        git("init", "-q")
        git("add", "guide.md")
        git("commit", "-qm", "Start")
        original = self.guide.read_bytes()
        first = self.changes("--git")["result"]["changes"][0]
        self.changes("--git", "--ack", first["token"])
        self.guide.write_bytes(original + b"Staged\n")
        git("add", "guide.md")
        self.guide.write_bytes(original)
        before = snapshot(self.project)
        changed = self.changes("--git")["result"]["changes"][0]
        self.assertTrue(changed["git"]["index_differs_from_head"])
        self.assertTrue(changed["git"]["worktree_differs_from_index"])
        self.assertEqual(before, snapshot(self.project))
        git("commit", "-qm", "Change")
        git("add", "guide.md")
        git("commit", "-qm", "Restore")
        again = self.changes("--git")["result"]["changes"][0]
        self.assertIn("history", again["signals"])
        self.assertNotIn("content", again["signals"])
        self.changes("--git", "--ack", again["token"])
        self.assertFalse(self.changes("--git")["result"]["changes"])

    def test_corrupted_checkpoint_is_not_replaced(self):
        token = self.changes()["result"]["changes"][0]["token"]
        self.changes("--ack", token)
        target = next(self.state.glob("*.json"))
        target.write_bytes(b"bad")
        self.changes(ok=False)
        self.assertEqual(target.read_bytes(), b"bad")

    def test_separate_context_repo_and_hidden_ref_do_not_modify_the_product_or_claim_visibility(self):
        def git(*args, data=None):
            return fixture_git(self.project, *args, data=data).decode("ascii").strip()
        product = self.root / "product"
        product.mkdir()
        (product / "sample.txt").write_bytes(b"unfinished feature\n")
        fixture_git(product, "init", "-q")
        fixture_git(product, "add", "sample.txt")
        fixture_git(product, "commit", "-qm", "Start")
        (product / "sample.txt").write_bytes(b"work in progress\n")
        fixture_git(product, "add", "sample.txt")
        (product / "sample.txt").write_bytes(b"other work\n")
        untouched = snapshot(product)
        git("init", "-q")
        git("add", "guide.md")
        git("commit", "-qm", "Start")
        view = self.project / "preview.md"
        view.write_bytes(b"Internal preview")
        args = ["--git", "--view-root", view]
        first = self.changes(*args)["result"]["changes"]
        self.assertEqual(len(first), 1)
        self.changes(*args, "--ack", first[0]["token"])
        changed = self.guide.read_bytes() + b"\nAddition-A\nAddition-B\n"
        blob = git("hash-object", "-w", "--stdin", data=changed)
        tree = git("mktree", data=f"100644 blob {blob}\tguide.md\n".encode("ascii"))
        commit = git("commit-tree", tree, "-p", "HEAD", "-m", "Unpublished")
        git("update-ref", "refs/heads/isolated", commit)
        self.assertEqual(self.changes(*args)["result"]["changes"], [])
        self.assertFalse(self.find("--full-text", "Addition-")["result"]["matches"])
        self.guide.write_bytes(changed)
        seen = self.changes(*args)["result"]["changes"]
        self.assertEqual(len(seen), 1)
        self.assertTrue(seen[0]["git"]["worktree_differs_from_index"])
        self.assertEqual(len(self.find("--full-text", "Addition-")["result"]["matches"]), 2)
        git("add", "guide.md")
        git("commit", "-qm", "Adopt both additions")
        self.assertEqual(git("ls-tree", "--name-only", "HEAD"), "guide.md")
        self.assertIn("history", self.changes(*args)["result"]["changes"][0]["signals"])
        self.assertEqual(untouched, snapshot(product))

    def test_three_successive_unread_edits_and_rebased_history(self):
        def git(*args):
            return fixture_git(self.project, *args).decode("ascii").strip()
        git("init", "-q")
        git("add", "guide.md")
        git("commit", "-qm", "Start")
        token = self.changes("--git")["result"]["changes"][0]["token"]
        self.changes("--git", "--ack", token)
        self.guide.write_bytes(self.guide.read_bytes().replace(b"48", b"72"))
        self.target.write_bytes(b"# Evidence\n")
        (self.project / "loose.md").write_bytes(b"# Unlinked\n")
        changed = self.changes("--git")["result"]["changes"]
        self.assertEqual(len(changed), 3)
        self.assertEqual(sum(r["git"]["untracked"] for r in changed), 2)
        self.assertTrue(all(r["git"]["worktree_differs_from_index"] for r in changed))
        other = git("commit-tree", "HEAD^{tree}", "-m", "Different base")
        git("update-ref", "HEAD", other)
        changes = self.changes("--git")["result"]["changes"]
        self.assertIn("history-gap", next(r for r in changes if r["document"] == str(self.guide))["signals"])

    def test_batch_history_respects_separate_acknowledgements_paths_and_reverts(self):
        def git(*args):
            fixture_git(self.project, *args)
        git("init", "-q")
        entries = [self.project / f"Образец {i:02} [v].md" for i in range(35)]
        for path in entries:
            path.write_bytes(b"# Original\n")
        git("add", ".")
        git("commit", "-qm", "Start")
        before = self.changes("--git")["result"]["changes"]
        self.changes("--git", *(v for item in before for v in ("--ack", item["token"])))
        for data in (b"Temporarily changed\n", b"# Original\n"):
            for path in (entries[0], entries[-1]):
                path.write_bytes(data)
            git("add", ".")
            git("commit", "-qm", "Edit")
        check = self.changes("--git")["result"]["changes"]
        self.assertEqual([x["signals"] for x in check], [["history"], ["history"]])
        self.assertEqual([x["document"] for x in check], list(map(str, (entries[0], entries[-1]))))
        self.changes("--git", "--ack", check[0]["token"])
        self.assertEqual([x["token"] for x in self.changes("--git")["result"]["changes"]],
                         [check[1]["token"]])
        (self.project / "unrelated.txt").write_bytes(b"Unrelated\n")
        git("add", ".")
        git("commit", "-qm", "New base unrelated to Markdown")
        remaining = self.changes("--git")["result"]["changes"]
        self.assertEqual([x["document"] for x in remaining], [str(entries[-1])])
