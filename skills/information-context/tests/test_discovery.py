"""Behavior checks for structured and lexical discovery, coverage and exact locators."""
from paths_fixture import CommandTest, fields, note, snapshot


class DiscoveryTests(CommandTest):
    def test_reverse_links_keep_raw_results_and_expose_partial_exceptions(self):
        note(self.notes / "first.md", fields("first"), "24 hours.")
        more = fields("second", title="Extended accounts")
        more["context-supersedes"] = "first"
        note(self.target, more, "48 hours since v3.")
        hit = self.find("--text", "Download window", "--related")["result"]
        self.assertEqual([r["id"] for r in hit["records"]], ["first"])
        self.assertEqual([r["id"] for r in hit["related_records"]], ["second"])
        self.assertEqual(hit["superseded_by"]["first"], ["second"])
        self.assertEqual(self.find("--text", "second", "--related")["result"]["related_records"][0]["id"],
                         "first")

    def test_cycle_and_missing_are_not_silently_resolved(self):
        for key, link in [("a", "b"), ("b", "a"), ("c", "missing")]:
            meta = fields(key)
            meta["context-supersedes"] = link
            note(self.notes / (key + ".md"), meta, key)
        result = self.find("--related", ok=False)
        self.assertEqual(len(result["result"]["records"]), 4)
        self.assertIn("cycle", str(result["errors"]).lower())
        self.assertIn("missing", str(result["errors"]))

    def test_grouped_number_search_includes_prose_without_guessing_status(self):
        self.target.write_text("# Pending\n\n## Review\n\n№117 is open.\n№17 remains.\n№17 opened.\n",
                               encoding="utf-8")
        hit = self.find("--full-text", "17", "--whole", "--group")["result"]
        self.assertEqual([r["line"] for r in hit["matches"]], [6, 7])
        self.assertEqual(hit["groups"][0]["section"], "Review")
        self.assertEqual(hit["groups"][0]["lines"], [6, 7])
        self.assertNotIn("status", hit["groups"][0])

    def test_anchors_and_unselected_targets_are_distinct_from_file_filter(self):
        meta = fields("d", target="../guide.md#wrong")
        note(self.target, meta, "Rule.")
        self.assertTrue(self.find("--document", self.guide)["complete"])
        bad = self.find("--audit", ok=False)
        self.assertIn("anchor", str(bad["errors"]).lower())
        meta["context-applies-to"] = ["../guide.md#download"]
        note(self.target, meta, "Rule.")
        self.assertTrue(self.find("--audit")["complete"])
        with self.guide.open("a", encoding="utf-8") as file:
            file.write("\n# Download\n")
        self.assertIn("ambiguous", str(self.find("--audit", ok=False)["errors"]).lower())

    def test_links_to_a_view_in_text_notice_metadata_and_sources(self):
        view = self.project / "generated"
        view.mkdir()
        (view / "secret.md").write_text("PRIVATE-PROBE", encoding="utf-8")
        actual = self.project / "approved.html"
        actual.write_text("Approved", encoding="utf-8")
        src = fields("d")
        src["context-provenance"][0].update(kind="document", ref="../generated/index.html")
        note(self.target, src, "![x](../generated/image.svg)")
        with self.guide.open("a", encoding="utf-8") as file:
            file.write("\n> [!agent-note] See [it](generated/index.html)\n")
        before = snapshot(self.project)
        raw = self.find("--view-root", view, "--full-text", "PRIVATE-PROBE")
        self.assertEqual(raw["result"]["matches"], [])
        r = self.find("--audit", "--view-root", view, ok=False)
        self.assertGreaterEqual(sum("view" in item.lower() for item in r["errors"]), 3)
        self.assertNotIn("PRIVATE-PROBE", str(r))
        self.assertEqual(before, snapshot(self.project))
        self.guide.write_text("# Download\n", encoding="utf-8")
        src["context-provenance"][0]["ref"] = "../approved.html"
        note(self.target, src, "[approved](../approved.html)")
        self.assertTrue(self.find("--audit", "--view-root", view)["complete"])

    def test_root_boundary_applies_before_reading_other_sources(self):
        other = self.root / "another"
        other.mkdir()
        (other / "outside.md").write_text("PRIVATE-PROBE", encoding="utf-8")
        result = self.find("--input", other, "--root", self.project, ok=False)
        self.assertNotIn("PRIVATE-PROBE", str(result))
        self.assertNotIn("outside.md", str(result))

    def test_parent_with_linked_directory_has_incomplete_coverage(self):
        directory = self.root / "external"
        directory.mkdir()
        (directory / "secret.md").write_text("PRIVATE-PROBE", encoding="utf-8")
        (self.project / "alias").symlink_to(directory, target_is_directory=True)
        for args in [[], ["--full-text", "Download"]]:
            r = self.find(*args, ok=False)
            self.assertEqual(r["result"]["skipped_links"], 1)
            self.assertNotIn("PRIVATE-PROBE", str(r))
            self.assertNotIn(str(directory), str(r))

    def test_explicit_physical_scope_is_not_replaced_by_a_retargeted_alias(self):
        knowledge = self.root / "shared"
        knowledge.mkdir()
        note(knowledge / "base.md", fields("first"), "The agreed rule.")
        note(knowledge / "extra.md", fields("second"), "Another rule.")
        private = self.root / "closed"
        private.mkdir()
        (private / "other.md").write_bytes(b"PRIVATE-PROBE")
        alias = self.project / "memory"
        alias.symlink_to(knowledge, target_is_directory=True)
        allowed = self.find("--input", knowledge)["result"]
        self.assertEqual({r["id"] for r in allowed["records"]}, {"first", "second", "q-window"})
        self.assertEqual(allowed["skipped_links"], 0)
        alias.unlink()
        alias.symlink_to(private, target_is_directory=True)
        unapproved = self.find("--input", knowledge, "--full-text", "other", ok=False)
        self.assertEqual(unapproved["result"]["skipped_links"], 1)
        self.assertNotIn(str(private), str(unapproved))
        self.assertNotIn("PRIVATE-PROBE", str(unapproved))

    def test_derived_and_unclassified_html_must_be_distinguished_from_declared_evidence(self):
        product, view, undecided = [self.project / name for name in ("app.html", "view.html", "other.html")]
        for item in (product, view, undecided):
            item.write_bytes(b"PRIVATE-PROBE")
        meta = fields("d")
        meta["context-provenance"][0].update(kind="document", ref="../app.html")
        note(self.target, meta, "[application](../app.html) ![other](../other.html)")
        opts = ["--view-root", view, "--evidence", product, "--audit"]
        result = self.find(*opts)
        self.assertEqual(result["result"]["audit"]["unknown_local_roles"], 1)
        self.assertNotIn("PRIVATE-PROBE", str(result))
        self.find(*opts, "--evidence", view, ok=False)
        for ref in [view.as_uri(), "../%76iew.html", "../view.html#use"]:
            meta["context-provenance"][0]["ref"] = ref
            note(self.target, meta, "Rule.")
            bad = self.find(*opts, ok=False)
            self.assertIn("derived view", str(bad["errors"]))
        note(self.target, fields("d"), "See ../view.html for the instructions.")
        self.find(*opts, ok=False)

    def test_independent_protocols_do_not_merge_on_relative_filename(self):
        for folder in (self.notes, self.project):
            meta = fields("first" if folder == self.notes else "second")
            meta["context-provenance"] = [{"kind": "document", "ref": "log.md",
                                            "revision": "r1", "locator": "reading"}]
            note(folder / "report.md", meta, "Other body")
        for key in ["copy-a", "copy-b"]:
            meta["context-id"] = key
            meta["context-provenance"][0]["ref"] = "../log.md"
            note(self.notes / (key + ".md"), meta, "Refers to the first reading")
        groups = self.find("--audit")["result"]["audit"]["same_source_candidates"]
        self.assertIn(["copy-a", "copy-b", "second"], groups)
        self.assertFalse(any("first" in group for group in groups))

    def test_navigation_cannot_reintroduce_a_view_through_user_supplied_summary(self):
        view = self.project / "view.html"
        view.write_bytes(b"PRIVATE-PROBE")
        self.target.write_bytes(b"# Original\n")
        before = snapshot(self.project)
        args = ["--input", self.guide, "--context", self.target, "--view-root", view]
        self.cli("prepare_document", *args, "--summary", "See [show](view.html)", "--in-place", ok=False)
        self.assertEqual(before, snapshot(self.project))
        self.cli("prepare_document", *args, "--summary", "See evidence", "--check")

    def test_versions_and_code_examples_are_not_material_roles(self):
        self.target.write_text("Tested on Python 3.14.4 with `scripts/inspect.py` and `old/view.html`.\n",
                               encoding="utf-8")
        view = self.notes / "old"
        result = self.find("--view-root", view, "--audit")
        self.assertEqual(result["result"]["audit"]["unknown_local_roles"], 0)
