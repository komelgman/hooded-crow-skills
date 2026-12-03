"""Exercise selective cleanup, lossless output, and standalone CLI behavior."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import context_markup as markup
import context_support as support
import clean_context

START = "<!-- task-context:agent-only:start -->"
END = "<!-- task-context:agent-only:end -->"


class MarkdownCleanupTests(unittest.TestCase):
    def test_only_marked_context_is_removed(self):
        before = (
            "# Synthetic guide\n\n> [!abstract]- Контекст\n> Keep this reader note.\n\n"
            "> [!warning] Reader limitation\n> The result can be stale.\n\n"
        )
        after = "<!-- ordinary comment -->\nUnresolved text: уточнить.\n"
        text = before + START + "\n> [!question]- Контекст: уточнение\n> Internal navigation.\n" + END + "\n" + after
        result = markup.clean_markdown(text)
        self.assertEqual(result.text, before + after)
        self.assertEqual(result.removed_blocks, 1)

    def test_multiple_blocks_and_empty_block(self):
        result = markup.clean_markdown(f"A\n{START}\n{END}\nB\n{START}\ninternal\n{END}\nC")
        self.assertEqual(result.text, "A\nB\nC")
        self.assertEqual(result.removed_blocks, 2)

    def test_canonical_markers_allow_small_indent_and_trailing_whitespace(self):
        result = markup.clean_markdown(f"Keep\n   {START} \t\nDrop\n {END}\t\nKeep")
        self.assertEqual(result.text, "Keep\nKeep")

    def test_idempotent(self):
        once = markup.clean_markdown(f"A\n{START}\ninternal\n{END}\nB")
        twice = markup.clean_markdown(once.text)
        self.assertEqual(twice.text, once.text)
        self.assertEqual(twice.removed_blocks, 0)

    def test_literals_in_fenced_and_indented_code_are_preserved(self):
        for opening, closing in (("```markdown", "```"), ("~~~~ markdown", "~~~~~"), ("  ````", "  ````")):
            with self.subTest(opening=opening):
                text = f"{opening}\n{START}\nexample\n{END}\n{closing}\n"
                self.assertEqual(markup.clean_markdown(text).text, text)
        text = f"    {START}\n    example\n    {END}\n\t{START}\n\t{END}\n"
        self.assertEqual(markup.clean_markdown(text).text, text)

    def test_shorter_or_other_fence_does_not_end_code(self):
        text = f"````markdown\n```\n{START}\n~~~\n{END}\n````\n"
        self.assertEqual(markup.clean_markdown(text).text, text)

    def test_fence_with_trailing_text_does_not_end_code(self):
        text = f"~~~markdown\n~~~ trailing\n{START}\n{END}\n~~~\n"
        self.assertEqual(markup.clean_markdown(text).text, text)

    def test_examples_inside_removed_block_do_not_close_it(self):
        text = f"A\n{START}\n```markdown\n{END}\n{START}\n```\n{END}\nB"
        self.assertEqual(markup.clean_markdown(text).text, "A\nB")

    def test_inline_and_quoted_examples_are_preserved(self):
        text = f"Inline `{START}` and `{END}`.\n> {START}\n> example\n> {END}\n"
        self.assertEqual(markup.clean_markdown(text).text, text)

    def test_invalid_markers_report_line(self):
        cases = (
            (f"Title\n{START}\ninternal", "Line 2.*no closing"),
            (f"Title\n{END}\n", "Line 2.*without a start"),
            (f"{START}\n{START}\n{END}\n{END}\n", "Line 2.*nested"),
            ("<!-- task-context:agent-only:stop -->\n", "Line 1.*invalid"),
            (f"{START} trailing\n", "Line 1.*invalid"),
        )
        for text, message in cases:
            with self.subTest(text=text):
                with self.assertRaisesRegex(markup.ContextMarkupError, message):
                    markup.clean_markdown(text)

    def test_lossless_newlines_bom_and_no_final_newline(self):
        for newline in ("\n", "\r\n", "\r"):
            for bom in ("", "\ufeff"):
                with self.subTest(newline=newline, bom=bom):
                    text = bom + newline.join(("# Тест", START, "internal", END, "Читателю"))
                    self.assertEqual(markup.clean_markdown(text).text, bom + "# Тест" + newline + "Читателю")

    def test_unchanged_text_is_exact(self):
        text = "\ufeff# Тест\r\n\n> [!note] Keep\r\nНет завершающего перевода"
        self.assertEqual(markup.clean_markdown(text).text, text)


class ExportCommandTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="synthetic-task-context-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.installed = self.root / "task-context"
        shutil.copytree(SKILL, self.installed, ignore=shutil.ignore_patterns("tests", "__pycache__"))
        self.source = self.root / "working.md"
        self.output = self.root / "final.md"
        self.raw = f"# Synthetic guide\n{START}\nInternal\n{END}\n> [!note] Keep\n".encode()
        self.source.write_bytes(self.raw)

    def run_cli(self, *arguments):
        return subprocess.run(
            [sys.executable, str(self.installed / "scripts/export_clean.py"), *map(str, arguments)],
            cwd=self.root, text=True, capture_output=True, timeout=10,
        )

    def run_output(self):
        return self.run_cli("--input", self.source, "--output", self.output, "--format", "json")

    def test_installed_command_creates_only_clean_copy(self):
        process = self.run_output()
        self.assertEqual(process.returncode, 0, process.stderr)
        value = json.loads(process.stdout)
        self.assertEqual(value["status"], "success")
        self.assertEqual(value["result"]["removed_blocks"], 1)
        self.assertEqual(value["artifact_summary"]["count"], 1)
        self.assertEqual(self.output.read_bytes(), b"# Synthetic guide\n> [!note] Keep\n")
        self.assertEqual(self.source.read_bytes(), self.raw)
        self.assertEqual(list(self.root.glob(".task-context-*")), [])

    def test_check_has_no_output_side_effect(self):
        before = set(self.root.iterdir())
        process = self.run_cli("--input", "working.md", "--check", "--format", "json")
        self.assertEqual(process.returncode, 0, process.stderr)
        value = json.loads(process.stdout)
        self.assertEqual(value["result"]["mode"], "check")
        self.assertTrue(value["result"]["changed"])
        self.assertEqual(value["artifact_summary"]["count"], 0)
        self.assertEqual(set(self.root.iterdir()), before)

    def test_existing_output_and_input_cannot_be_overwritten(self):
        self.output.write_bytes(b"Original reader material")
        for output in (self.output, self.source):
            with self.subTest(output=output):
                process = self.run_cli("--input", self.source, "--output", output)
                self.assertEqual(process.returncode, 1)
                self.assertIn("already exists", process.stderr)
        self.assertEqual(self.output.read_bytes(), b"Original reader material")
        self.assertEqual(self.source.read_bytes(), self.raw)

    def test_markup_error_does_not_create_output(self):
        self.source.write_text(f"# Synthetic guide\n{START}\nInternal\n", encoding="utf-8")
        process = self.run_output()
        self.assertEqual(process.returncode, 1)
        value = json.loads(process.stdout)
        self.assertEqual(value["status"], "error")
        self.assertFalse(value["complete"])
        self.assertIn("Line 2", value["errors"][0])
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob(".task-context-*")), [])

    def test_invalid_utf8_and_missing_input_have_no_output(self):
        for source in (self.source, self.root / "missing.md"):
            with self.subTest(source=source):
                self.source.write_bytes(b"\xff\xfeinvalid")
                process = self.run_cli("--input", source, "--output", self.output)
                self.assertEqual(process.returncode, 1)
                self.assertIn("CONTEXT_EXPORT_ERROR", process.stderr)
                self.assertFalse(self.output.exists())

    def test_relative_output_and_conflicting_modes_are_rejected(self):
        for arguments in (
            ("--input", self.source, "--output", "relative.md"),
            ("--input", self.source, "--check", "--output", self.output),
            ("--input", self.source), (), ("--unknown-option",),
        ):
            with self.subTest(arguments=arguments):
                process = self.run_cli(*arguments)
                self.assertEqual(process.returncode, 2)
                self.assertIn("usage:", process.stderr)
                self.assertFalse(self.output.exists())

    def test_missing_output_parent_is_not_created(self):
        process = self.run_cli("--input", self.source, "--output", self.root / "missing" / "final.md")
        self.assertEqual(process.returncode, 1)
        self.assertFalse((self.root / "missing").exists())

    def test_describe_and_help_do_not_read_or_write_files(self):
        before = set(self.root.iterdir())
        describe = self.run_cli("--describe", "--input", "missing.md")
        self.assertEqual(describe.returncode, 0, describe.stderr)
        value = json.loads(describe.stdout)
        self.assertEqual(value["schema_version"], "1.0")
        self.assertEqual(value["operation"], "task-context.export-clean")
        self.assertIn("side_effects", value)
        help_result = self.run_cli("--help")
        self.assertEqual(help_result.returncode, 0)
        self.assertIn("task-context:agent-only:start", help_result.stdout)
        self.assertEqual(set(self.root.iterdir()), before)

    def test_cli_preserves_raw_encoding_and_line_endings(self):
        raw = "\ufeff# Тест\r\n".encode() + START.encode() + b"\r\ninternal\r\n" + END.encode() + "\r\nКонец".encode()
        self.source.write_bytes(raw)
        process = self.run_output()
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(self.output.read_bytes(), "\ufeff# Тест\r\nКонец".encode())
        self.assertEqual(self.source.read_bytes(), raw)

    def test_unchanged_source_is_copied(self):
        self.source.write_bytes(b"> [!note]- Context\n> Keep this note.")
        process = self.run_output()
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertFalse(json.loads(process.stdout)["result"]["changed"])
        self.assertEqual(self.output.read_bytes(), self.source.read_bytes())

    def test_failed_atomic_publication_leaves_no_partial_file(self):
        with mock.patch.object(support.os, "link", side_effect=OSError("Synthetic publish failure")):
            with self.assertRaisesRegex(OSError, "Synthetic publish failure"):
                support.write_new_file(self.output, b"Clean material")
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob(".task-context-*")), [])

    def test_publication_race_never_replaces_competing_output(self):
        def competing_publish(*_):
            self.output.write_bytes(b"Competing reader material")
            raise FileExistsError("Synthetic destination race")
        with mock.patch.object(support.os, "link", side_effect=competing_publish):
            with self.assertRaises(FileExistsError):
                support.write_new_file(self.output, b"Clean material")
        self.assertEqual(self.output.read_bytes(), b"Competing reader material")
        self.assertEqual(list(self.root.glob(".task-context-*")), [])

    def test_package_links_resolve_outside_examples(self):
        for path in self.installed.rglob("*.md"):
            text = path.read_text(encoding="utf-8")
            text = re.sub(r"^```.*?^```[^\n]*$", "", text, flags=re.M | re.S)
            self.assertNotIn("/Users/", text)
            for target in re.findall(r"\]\(([^)]+)\)", text):
                if target.startswith(("https:", "http:", "#")):
                    continue
                self.assertTrue((path.parent / target.split("#")[0]).is_file(), (path, target))


class InPlaceCleanupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="synthetic-clean-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        self.script = self.root / "installed" / "scripts"
        shutil.copytree(SKILL / "scripts", self.script, ignore=shutil.ignore_patterns("__pycache__"))
        self.reader = self.project / "a.md"
        self.raw = ("\ufeff---\r\ndocument-role: result\r\n---\r\n"
                    "> [!agent-navigation]- Map\r\n> Internal\r\n\r\n"
                    "# Материал\r\n> [!note] Keep\r\n> Reader").encode()
        self.reader.write_bytes(self.raw)

    def cli(self, name, *args):
        return subprocess.run([sys.executable, str(self.script / name), *map(str, args)],
                              cwd=self.root, capture_output=True, text=True, timeout=10)

    def test_preview_export_and_in_place_keep_distinct_audiences(self):
        full = self.project / "context.md"
        original_context = b"---\ndocument-role: context\n---\n# Evidence\n> [!agent-fact] Important source\n"
        full.write_bytes(original_context)
        untouched = self.project / "plain.md"
        untouched.write_bytes(b"# Original reader note\n")
        previous = untouched.stat()
        legacy = self.project / "legacy.markdown"
        legacy.write_text(f"# Legacy\n{START}\nInternal\n{END}\n")
        out = self.root / "readers"
        expected = self.raw.replace(b"> [!agent-navigation]- Map\r\n> Internal\r\n\r\n", b"")
        preview = self.cli("clean_context.py", "--input", self.project, self.reader, "--check", "--format", "json")
        self.assertEqual(preview.returncode, 0, preview.stderr)
        plan = json.loads(preview.stdout)["result"]
        self.assertEqual((plan["files_to_update"], plan["files_written"], plan["removed_blocks"]), (2, 0, 0))
        self.assertEqual(plan["skipped_context_documents"], [str(full)])
        self.assertEqual(self.reader.read_bytes(), self.raw)
        export = self.cli("export_clean.py", "--input", self.project, "--output-root", out)
        self.assertEqual(export.returncode, 0, export.stderr)
        self.assertEqual(self.reader.read_bytes(), self.raw)
        self.assertFalse((out / full.name).exists())
        self.reader.chmod(0o640)
        mode = self.reader.stat().st_mode
        applied = self.cli("clean_context.py", "--input", self.project, "--in-place", "--format", "json")
        self.assertEqual(applied.returncode, 0, applied.stderr)
        result = json.loads(applied.stdout)["result"]
        self.assertEqual((result["files_written"], result["removed_blocks"]), (2, 2))
        self.assertEqual(self.reader.read_bytes(), expected)
        self.assertEqual(self.reader.stat().st_mode, mode)
        self.assertEqual(self.reader.read_bytes(), (out / self.reader.name).read_bytes())
        self.assertEqual(legacy.read_bytes(), (out / legacy.name).read_bytes())
        self.assertEqual(full.read_bytes(), original_context)
        self.assertEqual(untouched.stat().st_mtime_ns, previous.st_mtime_ns)
        inode = self.reader.stat().st_ino
        again = self.cli("clean_context.py", "--input", self.project, "--in-place", "--format", "json")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual(json.loads(again.stdout)["result"]["files_written"], 0)
        self.assertEqual(self.reader.stat().st_ino, inode)

    def test_incomplete_or_legacy_invocations_cannot_mutate(self):
        dest = self.root / "copy"
        for flags, hint in (([], "--in-place"), (["--check", "--in-place"], "--check"),
                            (["--output", dest], "export_clean.py"), ([f"--output-root={dest}"], "export_clean.py")):
            with self.subTest(flags=flags):
                result = self.cli("clean_context.py", "--input", self.reader, *flags)
                self.assertEqual(result.returncode, 2)
                self.assertIn(hint, result.stderr)
                self.assertEqual(self.reader.read_bytes(), self.raw)
                self.assertFalse(dest.exists())
        self.assertEqual(self.cli("export_clean.py", "--input", self.reader, "--in-place").returncode, 2)
        self.assertEqual(self.reader.read_bytes(), self.raw)

    def test_invalid_last_file_prevents_all_source_changes(self):
        bad = self.project / "z.md"
        for malformed in (b"---\ndocument-role: unknown\n---\n", (START + "\nUnclosed\n").encode(), b"\xff"):
            with self.subTest(malformed=malformed):
                bad.write_bytes(malformed)
                result = self.cli("clean_context.py", "--input", self.project, "--in-place", "--format", "json")
                self.assertEqual(result.returncode, 1)
                message = json.loads(result.stdout)
                self.assertIn(str(bad), message["errors"][0])
                self.assertEqual(message["artifact_summary"]["count"], 0)
                self.assertEqual(self.reader.read_bytes(), self.raw)
                self.assertEqual(bad.read_bytes(), malformed)

    def test_reader_quotes_survive_both_commands(self):
        quotes = (b"> ```markdown\n> [!agent-question] Literal\n> ```\n\n"
                  b"> Ordinary quote\n> [!agent-fact] Literal quoted text\n\n"
                  b"> [!note] Reader text\n> [!agent-decision] Literal in this note\n\n")
        self.reader.write_bytes(quotes + b"> [!agent-fact] Real internal note\n> To remove\n")
        target = self.root / "copy.md"
        export = self.cli("export_clean.py", "--input", self.reader, "--output", target)
        self.assertEqual(export.returncode, 0, export.stderr)
        clean = self.cli("clean_context.py", "--input", self.reader, "--in-place")
        self.assertEqual(clean.returncode, 0, clean.stderr)
        self.assertEqual(self.reader.read_bytes(), quotes)
        self.assertEqual(target.read_bytes(), quotes)

    def test_conflict_reports_completed_and_pending_then_resumes(self):
        second, third = self.project / "b.md", self.project / "c.md"
        second.write_bytes(self.raw)
        third.write_bytes(self.raw)

        def concurrent_edit(path, content, expected):
            if path == second:
                path.write_bytes(b"# Concurrent user edit\n")
            return support.write_updated_file(path, content, expected)

        with mock.patch.object(clean_context, "write_updated_file", side_effect=concurrent_edit):
            report = clean_context.run([self.project], None, False)
        self.assertFalse(report["complete"])
        self.assertEqual(report["status"], "partial")
        self.assertEqual([d["state"] for d in report["result"]["documents"]], ["updated", "failed", "pending"])
        self.assertEqual(report["artifact_summary"]["count"], 1)
        self.assertEqual(report["artifact_summary"]["bytes"], len(self.reader.read_bytes()))
        self.assertEqual(second.read_bytes(), b"# Concurrent user edit\n")
        self.assertEqual(third.read_bytes(), self.raw)
        retry = clean_context.run([self.project], None, False)
        self.assertTrue(retry["complete"])
        self.assertEqual(retry["result"]["files_written"], 1)
        self.assertEqual(third.read_bytes(), self.reader.read_bytes())
        self.assertEqual(second.read_bytes(), b"# Concurrent user edit\n")

    def test_explicit_input_through_linked_directory_is_rejected(self):
        alias = self.root / "linked"
        if sys.platform == "win32":
            subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(alias), str(self.project)],
                           check=True, capture_output=True, timeout=10)
        else:
            alias.symlink_to(self.project, target_is_directory=True)
        result = self.cli("clean_context.py", "--input", alias / self.reader.name, "--in-place")
        self.assertEqual(result.returncode, 1)
        self.assertIn("symlink", result.stderr)
        self.assertEqual(self.reader.read_bytes(), self.raw)


if __name__ == "__main__":
    unittest.main()
