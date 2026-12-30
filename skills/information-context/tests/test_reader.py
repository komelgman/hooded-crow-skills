"""Verify the assembled copy, including the difference between export and release."""
from paths_fixture import CommandTest, fields, note, snapshot


class ReaderTests(CommandTest):
    def setUp(self):
        super().setUp()
        self.out = self.root / "Reading"
        self.header = "---\ndocument-role: result\n---\n"
        self.guide.write_bytes(self.header.encode() + self.guide.read_text(encoding="utf-8").encode())

    def export(self, *args, **kwargs):
        return self.cli("export_clean", "--input", self.project, "--reader", *args, **kwargs)

    def test_exact_clean_copy_after_moving_and_author_metadata(self):
        self.target.write_bytes(b"---\r\ntitle: Manual\r\ndocument-role: result\r\nlang: en\r\n---\r\n# Title\r\n")
        original = snapshot(self.project)
        self.export("--check", "--require", "24 hours")
        self.assertFalse(self.out.exists())
        r = self.export("--output-root", self.out, "--require", "24 hours")["result"]
        self.assertEqual(r["delivery"]["state"], "verified-files")
        self.assertEqual(r["delivery"]["content_review"], "required")
        moved = self.root / "Relocated"
        self.out.rename(moved)
        self.assertEqual((moved / "guide.md").read_bytes(),
                         b"# Download\n\n24 hours after completion.\n\nDownload again.\n")
        self.assertEqual((moved / "notes/window.md").read_bytes(),
                         b"---\r\ntitle: Manual\r\nlang: en\r\n---\r\n# Title\r\n")
        self.assertEqual(original, snapshot(self.project))

    def test_proof_excluded_and_missing_assets_are_both_flagged(self):
        note(self.target, fields("d-note"), "Private.")
        self.guide.write_text("[basis](notes/window.md) ![figure](image.svg)\n", encoding="utf-8")
        r = self.export("--output-root", self.out, ok=False)
        self.assertGreaterEqual(len(r["errors"]), 2)
        self.assertFalse(self.out.exists())
        self.cli("export_clean", "--input", self.project, "--output-root", self.out)
        self.assertTrue((self.out / "guide.md").exists())

    def test_only_allowlisted_assets_including_reference_style_links(self):
        self.guide.write_text("# Guide\n\n![figure][i]\n\n[i]: <figure 1.svg>\n", encoding="utf-8")
        target = self.project / "figure 1.svg"
        target.write_bytes(b'<svg width="8" height="9"/>')
        (self.project / "backup.txt").write_text("Private", encoding="utf-8")
        self.export("--check", ok=False)
        r = self.export("--asset", target, "--output-root", self.out)
        self.assertEqual(r["result"]["files_written"], 2)
        self.assertEqual(set(p.name for p in self.out.iterdir()), {target.name, self.guide.name})
        self.assertEqual((self.out / target.name).read_bytes(), target.read_bytes())

    def test_reference_to_wrong_anchor_leaving_root_or_external_path_blocks(self):
        for text in ["[bad](#missing)", "[file](../outside.md)", "[local](file:///private/tmp/file)",
                     '<img src="lost.svg">', "[doc](%2e%2e/path)", "[[no-such-note]]",
                     "See /home/author/private", "> <!-- task-context {} -->"]:
            with self.subTest(text=text):
                self.guide.write_text("# Heading\n\n" + text + "\n", encoding="utf-8")
                self.export("--output-root", self.out, ok=False)
                self.assertFalse(self.out.exists())

    def test_required_text_only_in_note_is_not_a_reader_condition(self):
        notice = self.export("--require", "48 hours", "--check", ok=False)
        self.assertIn("required", str(notice["errors"]).lower())

    def test_literal_example_kept_live_legacy_record_blocks_release(self):
        literal = "````markdown\n```task-context\n{}\n```\n````\n"
        self.guide.write_text(literal, encoding="utf-8")
        self.export("--check")
        self.guide.write_text(literal + "\n```task-context\n{}\n```\n", encoding="utf-8")
        self.export("--output-root", self.out, ok=False)
        self.assertFalse(self.out.exists())

    def test_private_asset_via_view_or_outside_root_is_not_opened(self):
        outside = self.root / "private.txt"
        outside.write_text("NOT-FOR-EXPORT", encoding="utf-8")
        inside = self.project / "view.svg"
        inside.write_bytes(outside.read_bytes())
        for path in (outside, inside):
            r = self.export("--asset", path, "--view-root", inside, "--output-root", self.out, ok=False)
            self.assertNotIn("NOT-FOR-EXPORT", str(r))
            self.assertFalse(self.out.exists())

    def test_explicit_view_root_prevents_derived_documents_in_delivery(self):
        note(self.target, fields("d-source"), "Origin")
        view = self.project / "view.md"
        view.write_text("# Generated", encoding="utf-8")
        self.export("--output-root", self.out, "--view-root", view)
        self.assertEqual(list(self.out.iterdir()), [self.out / self.guide.name])

    def test_cannot_bypass_check_with_a_renamed_single_target_or_yaml(self):
        self.guide.write_text("[self](guide.md)", encoding="utf-8")
        self.export("--output", self.out, ok=False)
        for header in ['secret: "file:///private/tmp/copy"', 'secret: "[x](notes/missing.md)"',
                       'secret: "thread://private"', 'secret: "/home/author/work"']:
            self.guide.write_text(f"---\n{header}\n---\n# Guide\n", encoding="utf-8")
            self.export("--check", ok=False)

    def test_required_reader_conditions_exclude_invisible_links_and_literal_examples(self):
        for body in ["[site](https://example.test/48hours)", "```txt\n48hours\n```",
                     "<div hidden>48hours</div>", "[unused]: https://example.test/48hours"]:
            with self.subTest(body=body):
                self.guide.write_text("# Guide\n\n" + body + "\n", encoding="utf-8")
                self.export("--require", "48hours", "--check", ok=False)
        self.guide.write_text("**24** hours after completion.\n", encoding="utf-8")
        self.export("--require", "24 hours", "--check")

    def test_internal_metadata_and_markers_in_attachments_are_rejected(self):
        for content in [b"<svg><!-- secret --></svg>", b"<svg><text>[!agent-note]</text></svg>",
                        b"<svg><text>thread://synthetic</text></svg>"]:
            asset = self.project / "picture.svg"
            asset.write_bytes(content)
            self.export("--asset", asset, "--check", ok=False)
        for line in ["title: 'thread://synthetic'", "title: '[!agent-question] Test'",
                     "title: 'Keep' # private note", "cover: 'lost.png'"]:
            self.guide.write_text(f"---\n{line}\n---\n# Guide\n", encoding="utf-8")
            self.export("--check", ok=False)

    def test_java_and_text_attachments_cannot_reintroduce_internal_notes(self):
        java = self.project / "Attachment.java"
        java.write_bytes(b"class Attachment {\n// [ic:begin q]\n// Secret\n// [ic:end q]\nvoid run() {}\n}")
        self.export("--asset", java, "--check", ok=False)
        java.write_bytes(b'class Attachment { String text = "// [ic:begin q]"; }\n')
        self.export("--asset", java, "--check")
        txt = self.project / "explanation.txt"
        txt.write_bytes(b"Internal discussion in thread://synthetic")
        self.export("--asset", txt, "--check", ok=False)
