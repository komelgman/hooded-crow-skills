"""Document-wide roles, callout boundaries, and readable semantic colors."""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from context_markup import clean_markdown, ContextMarkupError
from document_metadata import document_role
from prepare_document import prepare


class DocumentRolesTest(unittest.TestCase):
    def test_explicit_roles_and_unrelated_properties(self):
        for role in ("context", "result"):
            with self.subTest(role=role):
                self.assertEqual(document_role(f'\ufeff---\ntitle: Test\ndocument-role: "{role}" # explicit role\n---\nBody'), role)
        self.assertIsNone(document_role("---\ntags: [context]\n---\nBody"))
        self.assertIsNone(document_role("# Context\ndocument-role: context\n"))

    def test_invalid_or_duplicate_roles_are_not_guessed(self):
        for header in ("document-role: draft", "document-role: [context]", "document-role:",
                       "document-role: result\ndocument-role: context", "document-role: ["):
            with self.subTest(header=header):
                with self.assertRaises(ValueError):
                    document_role("---\n" + header + "\n---\nBody")
        with self.assertRaises(ValueError):
            document_role("---\ndocument-role: context\nBody")

    def run_export(self, *arguments):
        return subprocess.run([sys.executable, str(SKILL / "scripts/export_clean.py"), *map(str, arguments), "--format", "json"],
                              capture_output=True, text=True, timeout=10)

    def test_batch_omits_context_files_and_preserves_reader_notes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(); source = root / "docs"; source.mkdir()
            internal = source / "context.md"
            internal.write_text("---\ndocument-role: context\n---\n# Full internal context\nKeep in workspace.")
            reader = source / "result.md"
            reader.write_text("---\ndocument-role: result\n---\n# Result\n\n> [!agent-question]- Internal\n> Link only\n\n> [!question] Reader question\n> Keep\n")
            unknown = source / "ordinary.md"; unknown.write_text("# Ordinary document\n")
            output = root / "cleaned"
            process = self.run_export("--input", source, "--output-root", output)
            self.assertEqual(process.returncode, 0, process.stderr)
            result = json.loads(process.stdout)["result"]
            self.assertEqual(result["excluded_documents"], [str(internal)])
            self.assertEqual(result["files_written"], 2)
            self.assertFalse((output / "context.md").exists())
            self.assertIn("Reader question", (output / "result.md").read_text())
            self.assertNotIn("Internal", (output / "result.md").read_text())
            self.assertEqual((output / "ordinary.md").read_bytes(), unknown.read_bytes())
            self.assertIn("Keep in workspace", internal.read_text())

    def test_single_context_file_creates_no_empty_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(); source = root / "context.md"; output = root / "reader.md"
            source.write_text("---\ndocument-role: context\n---\nInternal\n")
            process = self.run_export("--input", source, "--output", output)
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assertFalse(output.exists())
            self.assertEqual(json.loads(process.stdout)["artifact_summary"]["count"], 0)
            output.write_bytes(b"Stale reader copy")
            process = self.run_export("--input", source, "--output", output)
            self.assertEqual(process.returncode, 1)
            self.assertIn("already exists", json.loads(process.stdout)["errors"][0])
            self.assertEqual(output.read_bytes(), b"Stale reader copy")

    def test_invalid_role_aborts_batch_before_creating_destination(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(); source = root / "docs"; source.mkdir()
            (source / "a.md").write_text("# Result\n")
            (source / "b.md").write_text("---\ndocument-role: maybe\n---\nBody")
            output = root / "cleaned"
            process = self.run_export("--input", source, "--output-root", output)
            self.assertEqual(process.returncode, 1)
            self.assertFalse(output.exists())


class AgentCalloutTest(unittest.TestCase):
    def test_obsidian_links_preserve_heading_text_and_unicode(self):
        from urllib.parse import quote
        original = "# Guide\n\n## Повторный доступ\n" + "Content.\n" * 101
        mapped, details = prepare(original, "Synthetic content.", "context.md", link_style="obsidian")
        self.assertIn("](#" + quote("Повторный доступ", safe="-._~") + ")", mapped)
        self.assertEqual(details["navigation_ambiguous"], 0)
        self.assertEqual(clean_markdown(mapped).text, original)
        self.assertEqual(prepare(mapped, "Synthetic content.", "context.md", link_style="obsidian")[0], mapped)

    def test_obsidian_duplicate_headings_use_line_locators_instead_of_wrong_links(self):
        original = "# Guide\n\n## Shared topic\nText.\n\n## shared topic\n" + "Content.\n" * 101
        mapped, details = prepare(original, "Synthetic content.", "context.md", link_style="obsidian")
        self.assertEqual(details["navigation_ambiguous"], 2)
        self.assertNotIn("](#Shared%20topic)", mapped)
        self.assertNotIn("](#shared%20topic)", mapped)
        self.assertEqual(mapped.count("(повторяющийся заголовок)"), 2)
        for line in mapped.splitlines():
            if "(повторяющийся заголовок)" in line:
                number = int(re.search(r"строка (\d+)", line)[1])
                self.assertIn(mapped.splitlines()[number - 1], ("## Shared topic", "## shared topic"))

    def test_yaml_callout_examples_are_preserved_byte_for_byte(self):
        for newline in ("\n", "\r\n", "\r"):
            for bom in ("", "\ufeff"):
                with self.subTest(newline=newline, bom=bom):
                    prefix = bom + newline.join((
                        "---", "document-role: result", "example: |",
                        "  > [!agent-question] Literal property example", "  > Keep", "", "---", "",
                    ))
                    body = "> [!agent-context] Internal\n> Remove\n\n# Reader\n".replace("\n", newline)
                    cleaned = clean_markdown(prefix + body)
                    self.assertEqual(cleaned.text, prefix + newline + "# Reader" + newline)
                    self.assertEqual(cleaned.removed_blocks, 1)

    def test_yaml_fences_cannot_hide_actual_agent_callouts(self):
        for opening in ("  ```", "  ~~~markdown"):
            with self.subTest(opening=opening):
                prefix = "---\ndocument-role: result\nexample: |\n" + opening + "\n---\n"
                body = "> [!agent-context] Internal\n> Remove\n\n# Reader\n"
                self.assertEqual(clean_markdown(prefix + body).text, prefix + "\n# Reader\n")

    def test_navigation_example_in_yaml_is_not_treated_as_existing_map(self):
        prefix = "---\ndocument-role: result\nexample: |\n  > [!agent-navigation] Literal example\n  > Keep\n\n---\n"
        original = prefix + "# Reader\n\nContent.\n"
        mapped, _ = prepare(original, "Synthetic reader content.", "context.md")
        self.assertTrue(mapped.startswith(prefix))
        self.assertEqual(clean_markdown(mapped).text, original)
        self.assertEqual(prepare(mapped, "Synthetic reader content.", "context.md")[0], mapped)

    def test_preparing_navigation_leaves_other_named_agent_blocks_in_place(self):
        extra = "> [!agent-document-map] Source imports\n> Working detail.\n\n"
        original = "# Synthetic guide\n\n" + extra
        mapped, _ = prepare(original, "Synthetic reader content.", "context.md")
        self.assertIn(extra, mapped)
        self.assertEqual(prepare(mapped, "Synthetic reader content.", "context.md")[0], mapped)

    def test_each_agent_type_is_removed_but_reader_callout_is_retained(self):
        reader = "> [!question]- Reader question\n> Keep\n"
        for kind in ("context", "navigation", "question", "fact", "decision", "proposal", "risk", "history", "action"):
            with self.subTest(kind=kind):
                text = f"> [!agent-{kind}]- Internal\n> Details\n\n" + reader
                cleaned = clean_markdown(text)
                self.assertEqual(cleaned.removed_blocks, 1)
                self.assertNotIn("Internal", cleaned.text)
                self.assertIn(reader, cleaned.text)

    def test_case_insensitive_types_and_title_only_callouts(self):
        cleaned = clean_markdown("> [!AGENT-FACT] Internal\n\n# Result\n")
        self.assertNotIn("Internal", cleaned.text)
        self.assertIn("# Result", cleaned.text)

    def test_sibling_reader_callout_without_blank_line_is_not_deleted(self):
        reader = "> [!note] Reader\n> Keep\n"
        cleaned = clean_markdown("> [!agent-risk] Internal\n> Details\n" + reader)
        self.assertEqual(cleaned.text, reader)

    def test_examples_in_fenced_indented_and_reader_callout_code_are_retained(self):
        examples = (
            "```markdown\n> [!agent-question] Example\n> Body\n```\n",
            "    > [!agent-question] Example\n    > Body\n",
            "> [!note] Reader example\n> ```markdown\n> [!agent-question] Example\n> Body\n> ```\n",
        )
        for text in examples:
            with self.subTest(text=text):
                self.assertEqual(clean_markdown(text).text, text)

    def test_nested_agent_callout_is_rejected_without_removing_its_parent(self):
        text = "> [!note] Reader\n> > [!agent-question] Nested\n> > Internal\n"
        with self.assertRaisesRegex(ContextMarkupError, "top level"):
            clean_markdown(text)

    def test_nested_reader_quote_can_mention_an_agent_type(self):
        text = "> [!note] Пример для читателя\r\n> > Синтаксис `[!agent-fact]` здесь показан буквально.\r\n"
        self.assertEqual(clean_markdown(text).text, text)

    def test_nested_reader_callout_cannot_be_erased_inside_agent_block(self):
        text = "> [!agent-risk] Internal\n> > [!note] Reader guidance\n> > Keep\n"
        with self.assertRaisesRegex(ContextMarkupError, "reader callout"):
            clean_markdown(text)

    def test_unquoted_continuation_is_rejected(self):
        text = "> [!agent-context] Internal\n> Details\nUnquoted continuation\n"
        with self.assertRaisesRegex(ContextMarkupError, "blank line"):
            clean_markdown(text)

    def test_navigation_is_updated_without_html_markers_or_separator_accumulation(self):
        original = "---\ndocument-role: result\n---\n# Result\n" + "Body\n" * 101
        mapped, result = prepare(original, "Retention countdown and expiry behavior.", "context.md")
        self.assertTrue(result["navigation_required"])
        self.assertNotIn("<!--", mapped)
        self.assertEqual(clean_markdown(mapped).text, original)
        self.assertEqual(prepare(mapped, "Retention countdown and expiry behavior.", "context.md")[0], mapped)


class PaletteContrastTest(unittest.TestCase):
    def test_accent_text_is_readable_on_its_tinted_background_in_both_themes(self):
        css = (SKILL / "assets/obsidian/task-context.css").read_text()
        entries = re.findall(r'\.theme-(light|dark) \.callout\[data-callout="(agent-[a-z-]+)"\] \{ --callout-color: (#[A-Fa-f0-9]{6}); \}', css)
        self.assertEqual(len(entries), 20)
        def luminance(rgb):
            values = [v / 255 for v in rgb]
            return sum(w * (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
                       for w, v in zip((0.2126, 0.7152, 0.0722), values))
        for theme, kind, color in entries:
            with self.subTest(theme=theme, kind=kind):
                accent = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
                base = 255 if theme == "light" else 30
                tinted = [v * 0.1 + base * 0.9 for v in accent]
                l1, l2 = sorted((luminance(accent), luminance(tinted)))
                self.assertGreaterEqual((l2 + 0.05) / (l1 + 0.05), 4.5)


if __name__ == "__main__":
    unittest.main()
