"""Only syntactically valid, anchored Java references are eligible for removal."""
import hashlib
from paths_fixture import CommandTest, fields, fixture_git, note, snapshot


CLASS = '''package demo;

public class Report {
    String constant = "// [ic:begin literal]";
    /// Public API.
    public static int hours() { return 24; }

    /** Author's documentation. */
    @Deprecated
    public static int hours(final int limit) { return limit; }
}
'''


class JavaContextTests(CommandTest):
    def setUp(self):
        super().setUp()
        self.java = self.project / "Report.java"
        self.java.write_bytes(CLASS.encode())
        self.working = self.root / "work" / self.java.name
        self.out = self.root / "ready" / self.java.name
        self.working.parent.mkdir()
        self.out.parent.mkdir()
        self.revision = "sha256:" + hashlib.sha256(self.java.read_bytes()).hexdigest()
        self.set_record()

    def set_record(self, symbol="demo.Report.hours(int)", revision="default", body="Preserve me"):
        meta = fields("q-limits", "question", "Check **large** reports", "../Report.java#" + symbol)
        meta["context-provenance"].append({"kind": "code", "ref": "../Report.java",
                                          "locator": symbol,
                                          "revision": self.revision if revision == "default" else revision})
        note(self.target, meta, body)

    def cli_java(self, *args, **kwargs):
        return self.cli("java_context", "--input", self.java, *args, **kwargs)

    def test_external_binding_insert_and_clean_roundtrip_without_editing_sources(self):
        proof = self.cli_java("--check")["result"]
        self.assertEqual(proof["revision"], self.revision)
        self.assertEqual(set(proof["symbols"]), {"demo.Report.hours()", "demo.Report.hours(int)"})
        self.cli_java("--check", "--context", self.target)
        before = self.target.read_bytes()
        self.cli_java("--context", self.target, "--insert", "q-limits", "--output", self.working)
        code = self.working.read_text(encoding="utf-8")
        self.assertIn("    // Check **large** reports", code)
        self.assertLess(code.index("// [ic:begin q-limits]"), code.index("/** Author"))
        self.cli("java_context", "--input", self.working, "--source", self.java,
                 "--context", self.target, "--output", self.out)
        self.assertEqual(self.java.read_bytes(), self.out.read_bytes())
        self.assertEqual(CLASS.encode(), self.java.read_bytes())
        self.assertEqual(self.target.read_bytes(), before)
        check = self.cli("java_context", "--input", self.out, "--check")["result"]
        self.assertFalse(check["markers"])

    def test_different_module_overload_revision_or_missing_note_block_writes(self):
        self.cli_java("--context", self.target, "--insert", "q-limits", "--output", self.working)
        data = self.working.read_bytes()
        for symbol, version in [("demo.Report.hours()", "default"), ("demo.Report.hours(int)", None),
                                ("demo.Report.hours(int)", "sha256:" + "1" * 64)]:
            self.set_record(symbol=symbol, revision=version)
            self.cli("java_context", "--input", self.working, "--source", self.java,
                     "--context", self.target, "--output", self.out, ok=False)
        self.set_record()
        self.cli("java_context", "--input", self.working, "--context", self.target, "--check", ok=False)
        self.cli("java_context", "--input", self.working, "--output", self.out, ok=False)
        self.assertFalse(self.out.exists())
        self.assertEqual(data, self.working.read_bytes())

    def test_manual_comment_review_protects_new_content_javadoc_and_code(self):
        for part in ["// [ic:begin q-limits]\n    // Lost insight\n    // [ic:end q-limits]",
                     "// [ic:begin q-limits]\n    // Preserve me\n    // [ic:end another]",
                     "// [ic:begin q-limits]\n    // [ic:begin another]\n    // [ic:end q-limits]",
                     "// [ic:begin q-limits]\n    int hidden = 1;\n    // [ic:end q-limits]",
                     "/// [ic:begin q-limits]\n    /// Check\n    /// [ic:end q-limits]",
                     r"// text \u000a escape", "// [ic:begin q-limits]", "invalid() {"]:
            with self.subTest(part=part):
                code = CLASS.replace("    /**", "    " + part + "\n    /**").encode()
                self.java.write_bytes(code)
                self.cli_java("--context", self.target, "--output", self.out, ok=False)
                self.assertEqual(code, self.java.read_bytes())
                self.assertFalse(self.out.exists())

    def test_markers_in_text_block_are_not_comments_and_nonascii_crlf_is_preserved(self):
        code = CLASS.replace('    String', '    String content = """\n    // [ic:begin not-a-marker]\n    """;\n    String')
        data = code.replace("Author", "Автор").replace("\n", "\r\n").encode()
        self.java.write_bytes(data)
        self.revision = "sha256:" + hashlib.sha256(data).hexdigest()
        self.set_record(symbol="demo.Report.hours()")
        self.cli_java("--context", self.target, "--insert", "q-limits", "--output", self.working)
        self.cli("java_context", "--input", self.working, "--source", self.java,
                 "--context", self.target, "--output", self.out)
        self.assertEqual(self.out.read_bytes(), data)
        self.assertNotIn(b"\n", self.working.read_bytes().replace(b"\r\n", b""))

    def test_can_remove_a_manually_recorded_excerpt(self):
        marked = CLASS.replace("    /**", "    // [ic:begin q-limits]\n    // Preserve me\n"
                               "    // [ic:end q-limits]\n    /**")
        self.java.write_bytes(marked.encode())
        self.cli_java("--context", self.target, "--output", self.out)
        self.assertEqual(self.out.read_bytes(), CLASS.encode())

    def test_release_checks_staged_content_and_each_commit_even_with_clean_working_file(self):
        def git(*args):
            return fixture_git(self.project, *args)
        git("init", "-q")
        git("add", "Report.java")
        git("commit", "-qm", "Start")
        base = git("rev-parse", "HEAD").decode("ascii").strip()
        self.cli_java("--context", self.target, "--insert", "q-limits", "--output", self.working)
        original = self.java.read_bytes()
        self.java.write_bytes(self.working.read_bytes())
        git("add", "Report.java")
        self.java.write_bytes(original)
        self.cli_java("--check")
        args = ["--check", "--git-root", self.project]
        before = snapshot(self.project)
        staged = self.cli_java(*args, "--staged", ok=False)
        self.assertIn("index", str(staged["errors"]))
        self.assertEqual(before, snapshot(self.project))
        git("commit", "-qm", "Interim")
        dirty = git("rev-parse", "HEAD").decode("ascii").strip()
        git("add", "Report.java")
        git("commit", "-qm", "Clean again")
        before = snapshot(self.project)
        self.assertEqual(self.cli_java(*args, "--staged")["result"]["versions_checked"], 1)
        history = self.cli_java(*args, "--since", base, ok=False)
        self.assertIn(dirty, str(history["errors"]))
        self.assertEqual(self.cli_java(*args, "--since", dirty)["result"]["versions_checked"], 1)
        self.cli_java(*args, "--since", "HEAD", ok=False)
        self.cli_java(*args, "--since", "0" * len(base), ok=False)
        self.assertEqual(before, snapshot(self.project))
