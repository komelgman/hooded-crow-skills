"""Safety properties for cooperative writers and resumable notice promotion."""
import subprocess
import sys
from unittest import mock

import yaml

from paths_fixture import CommandTest, fields, note, question, snapshot, PACKAGE

sys.path.insert(0, str(PACKAGE / "scripts"))
from context_support import locked_paths, write_updated_file
import promote_context


class MoveTests(CommandTest):
    def promote(self, *args, **kwargs):
        return self.cli("promote_context", "--root", self.project, "--input", self.guide,
                        "--id", "q-window", "--output", self.target, *args, **kwargs)

    def test_move_preserves_body_source_status_and_exact_target_in_both_processes(self):
        before = snapshot(self.project)
        token = self.promote("--check")["result"]["token"]
        self.assertEqual(snapshot(self.project), before)
        self.promote("--apply", token)
        after = snapshot(self.project)
        text = self.target.read_text(encoding="utf-8")
        meta = yaml.safe_load(text.split("---\n")[1])
        self.assertIn("Consider 48 hours.", text)
        self.assertNotIn("Consider 48 hours.", self.guide.read_text(encoding="utf-8"))
        self.assertIn("notes/window.md", self.guide.read_text(encoding="utf-8"))
        self.assertEqual(meta["context-applies-to"], ["../guide.md#download"])
        self.assertEqual(meta["context-status"], "open")
        self.assertEqual(meta["context-provenance"], fields("q-window")["context-provenance"])
        result = self.find("--document", self.guide, "--audit")["result"]
        self.assertEqual([x["id"] for x in result["records"]], ["q-window"])
        self.assertEqual(self.promote("--apply", token)["result"]["state"], "already-applied")
        self.assertEqual(after, snapshot(self.project))
        self.cli("clean_context", "--input", self.project, "--in-place")
        self.assertEqual(self.target.read_bytes(), after[self.target.relative_to(self.project)])

    def test_same_id_is_not_permission_to_drop_either_version(self):
        note(self.target, fields("q-window", "question", "Longer window?", "../guide.md#download"),
             "Consider 24 hours.")
        before = snapshot(self.project)
        for flag in ["--check", "--in-place"]:
            self.cli("clean_context", "--input", self.project, flag, ok=False)
        self.promote("--check", ok=False)
        self.assertEqual(snapshot(self.project), before)

    def test_stale_preview_and_ambiguous_anchor_preserve_originals(self):
        token = self.promote("--check")["result"]["token"]
        self.guide.write_text("# Download\n\n" + question("72 hours now."), encoding="utf-8")
        self.promote("--apply", token, ok=False)
        self.assertFalse(self.target.exists())
        for heading in ["# Renamed", "# Download\n\n# Download"]:
            self.guide.write_text(heading + "\n\n" + question(), encoding="utf-8")
            self.promote("--check", ok=False)
            self.assertFalse(self.target.exists())

    def test_crash_after_destination_can_resume_but_divergent_source_cannot(self):
        for changed in [False, True]:
            with self.subTest(changed=changed):
                self.target.unlink(missing_ok=True)
                self.guide.write_text("# Download\n\n" + question(), encoding="utf-8")
                token = self.promote("--detach", "--check")["result"]["token"]
                original = self.guide.read_bytes()
                args = ["--root", str(self.project), "--input", str(self.guide), "--output",
                        str(self.target), "--id", "q-window", "--detach", "--apply", token]
                with mock.patch.object(promote_context, "replace_locked", side_effect=OSError("interrupted")), \
                        mock.patch("sys.stderr"):
                    self.assertEqual(promote_context.main(args), 1)
                self.assertEqual(self.guide.read_bytes(), original)
                self.assertTrue(self.target.exists())
                self.assertIn("Duplicate", str(self.find(ok=False)["errors"]))
                if changed:
                    self.guide.write_bytes(original.replace(b"48", b"72"))
                self.promote("--detach", "--apply", token, ok=not changed)
                self.assertIn(b"48", self.target.read_bytes())
                if changed:
                    self.assertIn(b"72", self.guide.read_bytes())
                    self.cli("clean_context", "--input", self.guide, "--in-place", ok=False)
                else:
                    self.assertNotIn(b"agent-", self.guide.read_bytes())
                    self.assertTrue(self.find("--audit")["complete"])

    def test_provenance_and_newlines_survive_cross_root_promotion(self):
        storage = self.root / "Knowledge base"
        storage.mkdir()
        target = storage / "window.md"
        src = self.guide.read_text(encoding="utf-8").replace("thread://synthetic", "guide.md")
        src = src.replace('"kind": "dialogue"', '"kind": "document"')
        self.guide.write_bytes(("\ufeff" + src).replace("\n", "\r\n").encode())
        args = ["--root", self.project, "--input", self.guide, "--output", target, "--id", "q-window"]
        self.cli("promote_context", *args, "--check", ok=False)
        args.extend(["--store-root", storage])
        token = self.cli("promote_context", *args, "--check")["result"]["token"]
        self.cli("promote_context", *args, "--apply", token)
        result = self.find("--input", storage, "--document", self.guide, "--audit")["result"]
        self.assertIn("guide.md", result["records"][0]["provenance"][0]["ref"])
        self.assertTrue(result["records"][0]["provenance"][0]["ref"].startswith("../"))
        self.assertIn(b"Knowledge%20base", self.guide.read_bytes())
        self.assertTrue(self.guide.read_bytes().startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\n", self.guide.read_bytes().replace(b"\r\n", b""))

    def test_other_process_cannot_pass_compare_replace_gap(self):
        before = self.guide.read_bytes()
        with locked_paths([self.guide]):
            step = subprocess.run([sys.executable, "-B", "-c",
                                   "from context_support import *; import sys; "
                                   "p=Path(sys.argv[1]);write_updated_file(p,b'B',p.read_bytes())",
                                   str(self.guide)], cwd=PACKAGE / "scripts", timeout=10,
                                  capture_output=True, encoding="utf-8")
            self.assertNotEqual(step.returncode, 0)
            self.assertIn("Concurrent writer", step.stderr)
            self.assertEqual(before, self.guide.read_bytes())
        write_updated_file(self.guide, before + b"A\n", before)
        with self.assertRaisesRegex(ValueError, "changed"):
            write_updated_file(self.guide, b"B", before)
        self.assertEqual(before + b"A\n", self.guide.read_bytes())

    def test_never_follow_or_replace_newly_linked_destination(self):
        token = self.promote("--check")["result"]["token"]
        self.target.symlink_to(self.guide)
        old = self.guide.read_bytes()
        self.promote("--apply", token, ok=False)
        self.assertEqual(self.guide.read_bytes(), old)
        self.assertTrue(self.target.is_symlink())

    def test_removing_a_pointer_requires_a_selected_note_bound_to_the_actual_section(self):
        token = self.promote("--check")["result"]["token"]
        self.promote("--apply", token)
        original = self.target.read_bytes()
        source = self.guide.read_bytes()
        self.cli("clean_context", "--input", self.guide, "--check", ok=False)
        for ref in (b"../guide.md#gone", b"../other.md#download", b"../guide.md#download"):
            with self.subTest(ref=ref):
                self.target.write_bytes(original.replace(b"../guide.md#download", ref))
                invalid = source + (b"\n# Download\n" if ref.endswith(b"guide.md#download") else b"")
                self.guide.write_bytes(invalid)
                self.cli("clean_context", "--input", self.project, "--in-place", ok=False)
                self.assertEqual(self.guide.read_bytes(), invalid)

    def test_promotion_preserves_non_record_content_and_rejects_view_sources(self):
        view = self.project / "show"
        view.mkdir()
        (view / "x.html").write_text("PRIVATE-PROBE", encoding="utf-8")
        working = self.guide.read_text(encoding="utf-8")
        self.guide.write_text(working.replace("thread://synthetic", "show/x.html"), encoding="utf-8")
        before = snapshot(self.project)
        response = self.promote("--check", "--view-root", view, ok=False)
        self.assertNotIn("PRIVATE-PROBE", str(response))
        self.assertEqual(before, snapshot(self.project))

    def test_replacing_a_pointers_owner_after_promotion_cannot_silently_discard_the_link(self):
        token = self.promote("--check")["result"]["token"]
        self.promote("--apply", token)
        self.target.write_bytes(self.target.read_bytes().replace(b"q-window", b"q-other"))
        before = snapshot(self.project)
        self.cli("clean_context", "--input", self.project, "--in-place", ok=False)
        self.assertEqual(snapshot(self.project), before)

    def test_detach_preserves_only_the_reader_separator(self):
        token = self.promote("--detach", "--check")["result"]["token"]
        self.promote("--detach", "--apply", token)
        self.assertEqual(self.guide.read_text(encoding="utf-8"),
                         "# Download\n\n24 hours after completion.\n\nDownload again.\n")
