"""Observable behavior of provenance queries, document maps, and batch cleanup."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml


SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from context_markup import clean_markdown
from find_context import read_notices, read_records, validate_record
from prepare_document import headings, prepare
from context_support import write_tree, write_updated_file

START = "<!-- task-context:agent-only:start -->"
END = "<!-- task-context:agent-only:end -->"


def record(identifier="q-retention", kind="question", status="open", source_kind="dialogue"):
    sources = {
        "dialogue": ("thread://synthetic-discussion#message-12", "message-12", None),
        "code": ("repo:synthetic-project", "src/retention.py:retention_policy", "1" * 40),
        "wiki": ("https://wiki.example.invalid/pages/retention", "section: Retention", "3"),
        "tracker": ("https://tracker.example.invalid/cards/123", "comment: test-comment-1", "test-event-1"),
        "document": ("requirements.md", "section: Retention", "2"),
        "observation": ("artifacts/synthetic-observation.json", "events[0]", "test-build-1"),
    }
    ref, locator, revision = sources.get(source_kind, ("source:synthetic", "test-entry-1", None))
    source = {"kind": source_kind, "ref": ref, "locator": locator, "revision": revision}
    if source_kind == "dialogue":
        source["role"] = "user"
    summary = {"question": "What is the retention period?", "fact": "Retention is configured to 30 days.",
               "decision": "Use a retention period of 30 days.", "proposal": "Reduce retention to 7 days."}.get(kind, "Synthetic retention context")
    return {"schema_version": 1, "id": identifier, "type": kind, "status": status,
            "summary": summary, "applies_to": ["../material.md#storage"],
            "provenance": [source]}


def note(value, body="Full context that is not part of discovery output."):
    return START + "\n# Synthetic context\n\n```task-context\n" + json.dumps(value) + "\n```\n\n" + body + "\n" + END + "\n"


def document(value, body="Question, answer and evidence in ordinary Markdown."):
    properties = {"document-role": "context", "domains": ["synthetic"], "context-layer": "domain"}
    properties.update({"context-" + key.replace("_", "-"): item
                       for key, item in value.items() if key != "schema_version"})
    return "---\n" + yaml.safe_dump(properties, allow_unicode=True, sort_keys=False) + "---\n# Question\n\n" + body + "\n"


def notice(value):
    metadata = {k: v for k, v in value.items() if k not in ("schema_version", "type", "summary")}
    return (f"> [!agent-{value['type']}] {value['summary']}\n"
            f"> <!-- task-context {json.dumps(metadata)} -->\n> Local context.\n\n")


class ContextRecordTests(unittest.TestCase):
    def test_notice_types_statuses_and_cleanup_share_boundaries(self):
        for kind, status in (("question", "answered"), ("note", "recorded"), ("note", "open"), ("decision", "accepted"), ("custom", "pending")):
            value = record(kind=kind, status=status)
            for newline, bom in (("\n", ""), ("\r\n", "\ufeff")):
                text = bom + (notice(value) + "Reader text.\n").replace("\n", newline)
                items, errors, unknown = read_notices(text, Path("working.md"))
                self.assertEqual((errors, unknown), ([], []))
                self.assertEqual(items, [{**value, "document": "working.md", "line": 1}])
                self.assertEqual(clean_markdown(text).text, bom + newline + "Reader text." + newline)

    def test_notice_examples_navigation_and_link_only_notices(self):
        sample = notice(record())
        text = "````markdown\n" + sample + "````\n\n> [!agent-navigation] Map\n> [Context](context.md)\n\n"
        text += "> [!agent-question] Existing question\n> [Full question](question.md)\n\n"
        items, errors, unknown = read_notices(text, Path("working.md"))
        self.assertEqual((items, errors), ([], []))
        self.assertEqual([(r["type"], r["summary"]) for r in unknown], [("question", "Existing question")])
        literal = "> [!agent-note] Example\n> ```html\n> <!-- task-context {} -->\n> ```\n\n"
        self.assertEqual(read_notices(literal, Path("example.md"))[0:2], ([], []))
        literal = "> [!agent-note] Example\n>     <!-- task-context {} -->\n\n"
        self.assertEqual(read_notices(literal, Path("example.md"))[0:2], ([], []))

    def test_invalid_notice_metadata_preserves_other_records(self):
        valid = notice(record("q-valid"))
        invalid = [
            notice(record()).replace('"status": "open"', '"status": "closed", "status": "open"'),
            notice(record()).replace('"status": "open"', '"status": "wrong"'),
            notice(record()).replace('"status": "open"', '"status": "open", "type": "question"'),
            notice(record()).replace('"status": "open"', '"status": NaN'),
            notice(record()).replace(" -->", ""),
            "> [!agent-question] Bad\n> <!-- task-context [] -->\n\n",
            "> [!agent-question] Bad\n> <!-- task-context {} -->\n> <!-- task-context {} -->\n\n",
        ]
        for text in invalid:
            with self.subTest(text=text):
                items, errors, unknown = read_notices(text + valid, Path("working.md"))
                self.assertEqual([r["id"] for r in items], ["q-valid"])
                self.assertTrue(errors)
                self.assertEqual(unknown, [])

    def test_nested_or_ambiguous_notices_are_reported(self):
        for text in (notice(record()).replace("> ", "> > "), notice(record()).rstrip() + "\nReader text.\n"):
            items, errors, unknown = read_notices(text, Path("working.md"))
            self.assertEqual((items, unknown), ([], []))
            self.assertTrue(errors)

    def test_document_properties_preserve_record_and_source_without_body_wrappers(self):
        value = record()
        value["supersedes"] = "q-previous"
        for newline, bom in (("\n", ""), ("\r\n", "\ufeff")):
            with self.subTest(newline=newline):
                original = bom + document(value).replace("\n", newline)
                items, errors = read_records(original, Path("question.md"))
                self.assertEqual(errors, [])
                self.assertEqual(items, [{**value, "document": "question.md", "line": 1}])
                self.assertEqual(clean_markdown(original).text, original)

    def test_document_metadata_errors_keep_distinct_legacy_records(self):
        invalid = [
            document(record()).replace("context-status: open", "context-status: wrong"),
            document(record()).replace("context-status: open", "context-status: open\ncontext-status: closed"),
            document(record()).replace("document-role: context", "document-role: result"),
            document({key: value for key, value in record().items() if key != "provenance"}),
            document(record()).replace("revision: null", "revision: 2026-01-01"),
            document(record()).replace("  role: user", "  role: user\n  role: assistant"),
        ]
        for text in invalid:
            with self.subTest(text=text):
                items, errors = read_records(text, Path("question.md"))
                self.assertEqual(items, [])
                self.assertTrue(errors)
        items, errors = read_records(invalid[0] + note(record("q-legacy")), Path("mixed.md"))
        self.assertEqual([item["id"] for item in items], ["q-legacy"])
        self.assertTrue(errors)

    def test_map_properties_are_not_a_context_record(self):
        items, errors = read_records("---\ndocument-role: context\ncontext-layer: domain\ndomains: [synthetic]\n---\n# Map\n", Path("map.md"))
        self.assertEqual((items, errors), ([], []))

    def test_valid_provenance_kinds_and_extension(self):
        for kind in ("dialogue", "code", "wiki", "tracker", "document", "observation", "custom-source"):
            with self.subTest(kind=kind):
                validate_record(record(source_kind=kind))
        # note was an extensible type in the legacy record format.
        self.assertEqual(read_records(note(record(kind="note", status="open")), Path("legacy.md"))[1], [])

    def test_metadata_and_full_body_are_separate(self):
        items, errors = read_records(note(record(), "Evidence detail only in the full note."), Path("context/question.md"))
        self.assertEqual(errors, [])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], "q-retention")
        self.assertNotIn("Evidence detail only", json.dumps(items))
        self.assertEqual(clean_markdown(note(record())).text, "")

    def test_missing_or_ambiguous_provenance_is_invalid(self):
        cases = []
        missing = record(); missing.pop("provenance"); cases.append(missing)
        empty = record(); empty["provenance"] = []; cases.append(empty)
        no_locator = record(); no_locator["provenance"][0].pop("locator"); cases.append(no_locator)
        no_revision = record(); no_revision["provenance"][0].pop("revision"); cases.append(no_revision)
        no_role = record(); no_role["provenance"][0].pop("role"); cases.append(no_role)
        for value in cases:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_record(value)

    def test_invalid_type_status_and_summary_are_not_guessed(self):
        for change in ({"type": "Question"}, {"status": "accepted"}, {"summary": "Two\nlines"},
                       {"id": ""}, {"applies_to": []}, {"schema_version": True}):
            value = {**record(), **change}
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    validate_record(value)

    def test_examples_in_outer_fences_are_not_records(self):
        text = "````markdown\n" + note(record()) + "````\n\nA plain question?\n"
        items, errors = read_records(text, Path("examples.md"))
        self.assertEqual((items, errors), ([], []))

    def test_yaml_record_examples_are_not_registered_or_allowed_to_hide_body(self):
        example = json.dumps(record("q-property-example"))
        actual = record("q-body")
        body = "```task-context\n" + json.dumps(actual) + "\n```\n"
        for literal in (
                "  ```task-context\n  " + example + "\n  ```\n",
                "  ```\n"):
            with self.subTest(literal=literal):
                prefix = "---\nexample: |\n" + literal + "---\n"
                items, errors = read_records(prefix + body, Path("context.md"))
                self.assertEqual(errors, [])
                self.assertEqual([item["id"] for item in items], ["q-body"])
                self.assertEqual(items[0]["line"], len(prefix.splitlines()) + 1)

    def test_supersedes_requires_a_record_identifier(self):
        valid = {**record("decision-new", "decision", "accepted"), "supersedes": "decision-old"}
        validate_record(valid)
        for previous in (None, 42, [], {}, "not an identifier", float("inf")):
            with self.subTest(previous=previous):
                with self.assertRaisesRegex(ValueError, "supersedes"):
                    validate_record({**valid, "supersedes": previous})

    def test_float_overflow_in_metadata_is_reported_as_invalid_json(self):
        value = record()
        value["provenance"][0]["confidence"] = float("inf")
        payload = json.dumps(value).replace("Infinity", "1e999")
        items, errors = read_records("```task-context\n" + payload + "\n```\n", Path("overflow.md"))
        self.assertEqual(items, [])
        self.assertIn("finite", errors[0])

    def test_unclosed_duplicate_and_nonfinite_json_are_reported(self):
        for payload in ('{"schema_version":1,"schema_version":1}', '{"schema_version":NaN}', 'not-json'):
            with self.subTest(payload=payload):
                items, errors = read_records("```task-context\n" + payload + "\n```\n", Path("bad.md"))
                self.assertEqual(items, [])
                self.assertIn("bad.md:1:", errors[0])
        items, errors = read_records("```task-context\n{}\n", Path("bad.md"))
        self.assertEqual(items, [])
        self.assertIn("unclosed", errors[0])


class ContextToolCommandTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="synthetic-context-tools-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.installed = self.root / "skill"
        shutil.copytree(SKILL, self.installed, ignore=shutil.ignore_patterns("tests", "__pycache__"))
        self.project = self.root / "project"
        self.project.mkdir()
        self.context = self.project / "context"
        self.context.mkdir()
        self.material = self.project / "material.md"
        self.material.write_text("# Synthetic guide\n\n## Storage\nReader content.\n", encoding="utf-8")
        self.full_note = self.context / "question.md"
        self.full_note.write_text(note(record()), encoding="utf-8")

    def run_cli(self, command, *arguments):
        return subprocess.run([sys.executable, str(self.installed / "scripts" / command), *map(str, arguments)],
                              cwd=self.project, text=True, capture_output=True, timeout=10)

    def query(self, *arguments):
        process = self.run_cli("find_context.py", "--input", self.project, "--format", "json", *arguments)
        return process, json.loads(process.stdout)

    def test_full_text_finds_body_and_unindexed_prose_without_assigning_status(self):
        for path in (self.material, self.full_note):
            with path.open("a", encoding="utf-8") as stream:
                stream.write("\nУсловия пилота 17/25\n")
        self.assertEqual(self.query("--text", "17/25")[1]["result"]["records"], [])
        process, value = self.query("--full-text", "ПИЛОТА 17/25")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(value["result"]["coverage"], "markdown-lines")
        hits = value["result"]["matches"]
        self.assertEqual(len(hits), 2)
        self.assertEqual({h["document"] for h in hits}, {str(self.material), str(self.full_note)})
        for hit in hits:
            self.assertNotIn("status", hit)
            line = Path(hit["document"]).read_text(encoding="utf-8").splitlines()[hit["line"] - 1]
            self.assertEqual(line, hit["excerpt"])

    def test_full_text_searches_raw_markdown_and_keeps_matches_inside_excerpt(self):
        path = self.context / "unclassified.markdown"
        path.write_text("Ошибки\n```task-context\n" + "a" * 500 + "[v2.3]\n```\nv2x3\n", encoding="utf-8")
        structured, result = self.query()
        self.assertEqual(structured.returncode, 1)
        self.assertFalse(result["complete"])
        process, result = self.query("--full-text", "[V2.3]")
        self.assertEqual(process.returncode, 0)
        hits = result["result"]["matches"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["line"], 3)
        self.assertIn("[v2.3]", hits[0]["excerpt"])
        self.assertLessEqual(len(hits[0]["excerpt"]), 240)
        text = self.run_cli("find_context.py", "--input", path, "--full-text", "[v2.3]")
        self.assertIn(f"{path}:3:", text.stdout)
        self.assertIn("no status inferred", text.stdout)

    def test_full_text_reports_read_errors_and_rejects_record_filters(self):
        (self.project / "broken.md").write_bytes(b"\xff")
        process, value = self.query("--full-text", "Reader content")
        self.assertEqual(process.returncode, 1)
        self.assertFalse(value["complete"])
        self.assertEqual(len(value["result"]["matches"]), 1)
        for extra in (["--full-text", " "], ["--full-text", "x", "--status", "accepted"]):
            process = self.run_cli("find_context.py", "--input", self.project, *extra)
            self.assertEqual(process.returncode, 2)

    def prepare_cli(self, *arguments):
        return self.run_cli("prepare_document.py", "--input", self.material, "--summary", "Retention countdown, repeat downloads and expiry behavior.",
                            "--context", "context/question.md",
                            "--format", "json", *arguments)

    def test_open_question_search_includes_deferred_and_excludes_closed(self):
        for status in ("deferred", "closed"):
            value = record("q-" + status, status=status)
            (self.context / (status + ".md")).write_text(note(value), encoding="utf-8")
        process, value = self.query("--open-questions")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual({r["id"] for r in value["result"]["records"]}, {"q-retention", "q-deferred"})
        self.assertEqual(value["result"]["coverage"], "structured-records-only")
        self.assertIn(str(self.material), value["result"]["unindexed_files"])

    def test_document_question_lifecycle_uses_one_path_and_source_of_status(self):
        for status in ("open", "answered", "closed", "open"):
            with self.subTest(status=status):
                self.full_note.write_text(document(record(status=status)), encoding="utf-8")
                before = self.full_note.read_bytes()
                process, result = self.query("--open-questions")
                self.assertEqual(process.returncode, 0, process.stderr)
                self.assertEqual([item["id"] for item in result["result"]["records"]],
                                 [] if status == "closed" else ["q-retention"])
                process, result = self.query("--type", "question", "--status", status,
                                             "--document", self.material, "--source-kind", "dialogue")
                self.assertEqual(process.returncode, 0, process.stderr)
                self.assertEqual(result["result"]["records"][0]["document"], str(self.full_note))
                self.assertEqual(result["result"]["records"][0]["status"], status)
                self.assertEqual(self.full_note.read_bytes(), before)

    def test_document_and_legacy_records_coexist_but_duplicate_identity_is_an_error(self):
        self.full_note.write_text(document(record()), encoding="utf-8")
        legacy = self.context / "legacy.md"
        legacy.write_text(note(record("q-legacy")), encoding="utf-8")
        process, result = self.query()
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual({item["id"] for item in result["result"]["records"]}, {"q-retention", "q-legacy"})
        self.full_note.write_text(document(record()) + note(record()), encoding="utf-8")
        process, result = self.query("--type", "fact")
        self.assertEqual(process.returncode, 1)
        self.assertIn("Duplicate record id", result["errors"][0])

    def test_search_combines_unlinked_documents_notices_and_legacy_records(self):
        self.full_note.write_text(document(record()), encoding="utf-8")
        (self.context / "legacy.md").write_text(note(record("q-legacy", status="closed")), encoding="utf-8")
        for status in ("open", "answered", "closed"):
            embedded = record("q-local", status=status)
            embedded["applies_to"] = ["material.md#storage"]
            self.material.write_text("# Working document\n\n" + notice(embedded) +
                                     "> [!agent-question] Unclassified question\n> Check the evidence.\n", encoding="utf-8")
            process, result = self.query("--open-questions")
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assertEqual({r["id"] for r in result["result"]["records"]},
                             {"q-retention"} if status == "closed" else {"q-retention", "q-local"})
            self.assertEqual(result["result"]["unindexed_notices"][0]["type"], "question")
            process, result = self.query("--type", "question", "--status", status, "--document", self.material)
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assertIn("q-local", [r["id"] for r in result["result"]["records"]])
        self.material.write_text(notice(record()), encoding="utf-8")
        process, result = self.query("--type", "fact")
        self.assertEqual(process.returncode, 1)
        self.assertTrue(any("Duplicate record id" in error for error in result["errors"]))

    def test_working_document_callouts_cleanly_export_and_context_stays_intact(self):
        self.full_note.write_text(document(record()) + notice(record("note-local", "note", "recorded")), encoding="utf-8")
        queried, result = self.query("--type", "note")
        self.assertEqual(queried.returncode, 0, queried.stderr)
        self.assertEqual([r["id"] for r in result["result"]["records"]], ["note-local"])
        # The positive case must include the anchor declared by the standalone question.
        reader = "# Synthetic policy\n\n## Storage\n\nThe result expires.\n\n> [!note] Reader note\n> Keep this.\n"
        remarks = "\n> [!agent-question] Timing\n> [Full question](context/question.md)\n\n> [!agent-decision] Agreement\n> See the agreed condition.\n"
        self.material.write_text(reader + remarks, encoding="utf-8")
        before = self.full_note.read_bytes()
        cleaned = self.run_cli("clean_context.py", "--input", self.project, "--in-place")
        self.assertEqual(cleaned.returncode, 0, cleaned.stderr)
        self.assertEqual(self.full_note.read_bytes(), before)
        self.assertIn("Reader note", self.material.read_text(encoding="utf-8"))
        self.assertNotIn("agent-question", self.material.read_text(encoding="utf-8"))
        output = self.root / "export"
        exported = self.run_cli("export_clean.py", "--input", self.project, "--output-root", output)
        self.assertEqual(exported.returncode, 0, exported.stderr)
        self.assertFalse((output / "context/question.md").exists())
        self.assertTrue((output / "material.md").exists())

    def test_invalid_float_metadata_keeps_partial_output_strictly_serializable(self):
        value = record("q-overflow")
        value["provenance"][0]["confidence"] = float("inf")
        self.full_note.with_name("overflow.md").write_text(
            note(value).replace("Infinity", "1e999"), encoding="utf-8")
        process, result = self.query()
        self.assertEqual(process.returncode, 1)
        self.assertFalse(result["complete"])
        self.assertEqual([item["id"] for item in result["result"]["records"]], ["q-retention"])
        json.dumps(result, allow_nan=False)

    def test_discovery_keeps_dialogue_attribution_and_leaves_excerpts_in_full_note(self):
        value = record()
        source = value["provenance"][0]
        source["role"] = "assistant"
        source["excerpt"] = "Evidence detail belongs in the full note."
        self.full_note.write_text(note(value), encoding="utf-8")
        query, index = self.query("--open-questions")
        self.assertEqual(query.returncode, 0, query.stderr)
        result = index["result"]["records"][0]
        self.assertEqual(result["provenance"][0]["role"], "assistant")
        self.assertNotIn("excerpt", result["provenance"][0])
        self.assertEqual(Path(result["document"]), self.full_note)
        self.assertIn(source["excerpt"], self.full_note.read_text())
        text = self.run_cli("find_context.py", "--input", self.full_note, "--open-questions")
        self.assertEqual(text.returncode, 0, text.stderr)
        self.assertIn("dialogue (assistant)", text.stdout)
        self.assertNotIn(source["excerpt"], text.stdout)

    def test_installed_prepare_supports_obsidian_heading_links(self):
        self.material.write_text("# Synthetic guide\n\n## Repeat access\n" + "Content.\n" * 101, encoding="utf-8")
        output = self.root / "obsidian.md"
        process = self.prepare_cli("--link-style", "obsidian", "--output", output)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(json.loads(process.stdout)["result"]["link_style"], "obsidian")
        self.assertIn("](#Repeat%20access)", output.read_text(encoding="utf-8"))

    def test_facts_decisions_and_source_filters(self):
        for kind, status, source in (("fact", "recorded", "code"), ("decision", "accepted", "wiki"),
                                     ("decision", "superseded", "tracker"), ("proposal", "proposed", "dialogue")):
            value = record(kind + "-" + status, kind, status, source)
            (self.context / (value["id"] + ".md")).write_text(note(value), encoding="utf-8")
        process, value = self.query("--type", "fact")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual([r["id"] for r in value["result"]["records"]], ["fact-recorded"])
        process, value = self.query("--type", "decision", "--status", "accepted", "--source-kind", "wiki")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual([r["id"] for r in value["result"]["records"]], ["decision-accepted"])
        self.assertEqual(value["result"]["records"][0]["provenance"][0]["kind"], "wiki")

    def test_target_and_text_filters_keep_full_context_locator(self):
        process, value = self.query("--document", self.material, "--text", "RETENTION")
        self.assertEqual(process.returncode, 0, process.stderr)
        item = value["result"]["records"][0]
        self.assertEqual(item["document"], str(self.full_note))
        self.assertGreater(item["line"], 0)
        process, value = self.query("--document", self.project / "other.md")
        self.assertEqual(value["result"]["records"], [])
        self.full_note.write_text(note({**record(), "applies_to": ["#storage"]}), encoding="utf-8")
        process, value = self.query("--document", self.full_note)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual([r["id"] for r in value["result"]["records"]], ["q-retention"])

    def test_bad_provenance_causes_partial_nonzero_result(self):
        bad = record("q-bad"); bad.pop("provenance")
        (self.context / "bad.md").write_text(note(bad), encoding="utf-8")
        process, value = self.query("--type", "question")
        self.assertEqual(process.returncode, 1)
        self.assertFalse(value["complete"])
        self.assertEqual(value["status"], "partial")
        self.assertIn("provenance", value["errors"][0])
        self.assertEqual([r["id"] for r in value["result"]["records"]], ["q-retention"])

    def test_duplicate_ids_are_reported_even_when_filtered_out(self):
        (self.context / "duplicate.md").write_text(note(record()), encoding="utf-8")
        process, value = self.query("--type", "fact")
        self.assertEqual(process.returncode, 1)
        self.assertIn("Duplicate record id", value["errors"][0])

    def test_query_does_not_change_any_files(self):
        before = {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()}
        process, _ = self.query()
        self.assertEqual(process.returncode, 0)
        self.assertEqual({p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()}, before)

    def test_batch_clean_preserves_paths_and_reader_notes(self):
        self.material.write_text(self.material.read_text() + "> [!note] Keep reader note\n" + START + "\nInternal\n" + END + "\n")
        before = {p: p.read_bytes() for p in self.project.rglob("*.md")}
        output = self.root / "cleaned"
        process = self.run_cli("export_clean.py", "--input", self.project, "--output-root", output, "--format", "json")
        self.assertEqual(process.returncode, 0, process.stderr)
        value = json.loads(process.stdout)
        self.assertEqual(value["result"]["files_scanned"], 2)
        self.assertEqual(value["result"]["removed_blocks"], 2)
        self.assertIn("Keep reader note", (output / "material.md").read_text())
        self.assertNotIn("Internal", (output / "material.md").read_text())
        self.assertEqual((output / "context/question.md").read_bytes(), b"")
        self.assertEqual({p: p.read_bytes() for p in self.project.rglob("*.md")}, before)

    def test_batch_validates_every_file_before_creating_outputs(self):
        (self.project / "bad.md").write_text(START + "\nUnclosed\n")
        output = self.root / "cleaned"
        process = self.run_cli("export_clean.py", "--input", self.project, "--output-root", output)
        self.assertEqual(process.returncode, 1)
        self.assertFalse(output.exists())

    def test_existing_or_nested_output_tree_is_rejected(self):
        output = self.root / "already-exists"
        output.mkdir(); sentinel = output / "reader.txt"; sentinel.write_text("Keep")
        for destination in (output, self.project / "nested-output"):
            with self.subTest(destination=destination):
                process = self.run_cli("export_clean.py", "--input", self.project, "--output-root", destination)
                self.assertEqual(process.returncode, 1)
        self.assertEqual(sentinel.read_text(), "Keep")
        self.assertFalse((self.project / "nested-output").exists())

    def test_repeated_inputs_are_deduplicated(self):
        process = self.run_cli("export_clean.py", "--input", self.material, "--input", self.material, "--check", "--format", "json")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(json.loads(process.stdout)["result"]["files_scanned"], 1)

    def test_map_can_be_checked_and_applied_in_place_idempotently(self):
        raw = self.material.read_bytes()
        checked = self.prepare_cli("--check")
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertEqual(self.material.read_bytes(), raw)
        first = self.prepare_cli("--in-place")
        self.assertEqual(first.returncode, 0, first.stderr)
        mapped = self.material.read_bytes()
        self.assertIn(b"[!agent-navigation]", mapped)
        self.assertNotIn(b"<!-- task-context", mapped)
        self.assertEqual(clean_markdown(mapped.decode()).text.encode(), raw)
        second = self.prepare_cli("--in-place")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertFalse(json.loads(second.stdout)["result"]["changed"])
        self.assertEqual(self.material.read_bytes(), mapped)

    def test_unknown_context_and_empty_summary_do_not_create_output(self):
        output = self.root / "prepared.md"
        process = self.run_cli("prepare_document.py", "--input", self.material, "--summary", "Retention countdown and expiry behavior.",
                               "--context", "missing.md", "--output", output)
        self.assertEqual(process.returncode, 1)
        self.assertFalse(output.exists())
        process = self.run_cli("prepare_document.py", "--input", self.material, "--summary", "",
                               "--context", "context/question.md", "--output", output)
        self.assertEqual(process.returncode, 1)
        self.assertFalse(output.exists())

    def test_all_public_commands_have_offline_help_describe_and_useful_errors(self):
        for name in ("clean_context.py", "export_clean.py", "find_context.py", "prepare_document.py"):
            with self.subTest(name=name):
                described = self.run_cli(name, "--describe")
                self.assertEqual(described.returncode, 0, described.stderr)
                self.assertEqual(json.loads(described.stdout)["schema_version"], "1.0")
                self.assertEqual(self.run_cli(name, "--help").returncode, 0)
                bad = self.run_cli(name, "--unknown-option")
                self.assertEqual(bad.returncode, 2)
                self.assertIn("usage:", bad.stderr)

    def test_prepare_query_and_clean_form_one_workflow(self):
        original = self.material.read_text() + "> [!note]- Контекст\n> Reader guidance\n" + "Content\n" * 101
        self.material.write_text(original, encoding="utf-8")
        for kind, status in (("fact", "recorded"), ("decision", "accepted")):
            value = record(kind + "-retention", kind, status, "code")
            (self.context / (kind + ".md")).write_text(note(value), encoding="utf-8")
        prepared = self.prepare_cli("--in-place")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.assertTrue(json.loads(prepared.stdout)["result"]["navigation_required"])
        process, indexed = self.query("--type", "fact", "--type", "decision", "--document", self.material)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual({r["type"] for r in indexed["result"]["records"]}, {"fact", "decision"})
        self.assertTrue(all(r["provenance"] for r in indexed["result"]["records"]))
        output = self.root / "reader-docs"
        cleaned = self.run_cli("export_clean.py", "--input", self.project, "--output-root", output)
        self.assertEqual(cleaned.returncode, 0, cleaned.stderr)
        self.assertEqual((output / "material.md").read_text(), original)
        self.assertEqual((output / "context/fact.md").read_bytes(), b"")
        self.assertIn("[!agent-navigation]", self.material.read_text())

    def test_multiple_input_roots_keep_distinct_document_paths(self):
        for name in ("a", "b"):
            parent = self.project / name; parent.mkdir()
            (parent / "same.md").write_text(f"# {name}\n{START}\nInternal\n{END}\n")
        output = self.root / "reader-docs"
        process = self.run_cli("export_clean.py", "--input", self.project / "a", self.project / "b",
                               "--root", self.project, "--output-root", output)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual((output / "a/same.md").read_text(), "# a\n")
        self.assertEqual((output / "b/same.md").read_text(), "# b\n")

    def test_local_context_link_rebases_for_a_different_output_directory(self):
        output = self.root / "prepared.md"
        process = self.prepare_cli("--output", output)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIn("project/context/question.md", output.read_text())
        self.assertEqual(self.material.read_text(), "# Synthetic guide\n\n## Storage\nReader content.\n")

    def test_remote_context_reference_is_not_fetched(self):
        process = self.run_cli("prepare_document.py", "--input", self.material, "--summary", "Retention countdown and expiry behavior.",
                               "--context", "https://wiki.example.invalid/context#section", "--check")
        self.assertEqual(process.returncode, 0, process.stderr)


class DocumentMapTests(unittest.TestCase):
    def prepare(self, text, **kwargs):
        return prepare(text, "Retention countdown and expiry behavior.", "context/question.md", **kwargs)

    def test_annotation_complements_the_heading_without_a_reading_instruction(self):
        original = "# Хранение результатов задач\n\n## Хранение\nРезультат доступен 30 суток.\n"
        summary = "Отсчёт срока после завершения задачи, повторное скачивание и доступ после истечения срока."
        mapped, details = prepare(original, summary, "context/question.md")
        self.assertEqual(mapped.count(summary), 1)
        self.assertEqual(mapped.count("# Хранение результатов задач"), 1)
        self.assertNotIn("Когда читать", mapped)
        self.assertNotIn("О чём:", mapped)
        self.assertEqual(details["summary"], summary)
        self.assertEqual(clean_markdown(mapped).text, original)

    def test_exact_100_line_boundary_is_stable(self):
        for count in (100, 101):
            with self.subTest(count=count):
                original = "# Synthetic guide\n" + "Content\n" * (count - 1)
                mapped, result = self.prepare(original)
                self.assertEqual(result["navigation_required"], count > 100)
                self.assertEqual(result["source_lines"], count)
                again, second = self.prepare(mapped)
                self.assertEqual(again, mapped)
                self.assertEqual(second["source_lines"], count)
                self.assertEqual(clean_markdown(mapped).text, original)

    def test_navigation_links_duplicates_unicode_and_actual_line_numbers(self):
        original = "# Synthetic guide\n## Повтор\n## Повтор\n## result_value\n" + "Content\n" * 100
        mapped, details = self.prepare(original)
        self.assertIn("](#повтор-1)", mapped)
        self.assertIn("](#result_value)", mapped)
        for anchor, number in re.findall(r"\]\(#([^)]*)\) — строка (\d+)", mapped):
            line = mapped.splitlines()[int(number) - 1]
            self.assertTrue(line.startswith("#"), (anchor, number, line))
        self.assertEqual(details["navigation_items"], 4)

    def test_yaml_bom_crlf_and_body_are_preserved(self):
        original = "\ufeff---\r\ntitle: Synthetic\r\n---\r\n# Guide\r\nBody without EOF newline"
        mapped, _ = self.prepare(original)
        self.assertTrue(mapped.startswith("\ufeff---\r\ntitle: Synthetic\r\n---\r\n> [!agent-navigation]"))
        self.assertEqual(clean_markdown(mapped).text, original)
        self.assertEqual(self.prepare(mapped)[0], mapped)

    def test_headings_inside_examples_do_not_enter_navigation(self):
        original = "# Actual\n```markdown\n## Example only\n```\n" + "Content\n" * 100
        mapped, details = self.prepare(original)
        self.assertEqual(details["navigation_items"], 1)
        self.assertNotIn("](#example-only)", mapped)

    def test_map_length_is_bounded_and_omissions_are_explicit(self):
        original = "# Guide\n" + "".join(f"## Section {i}\n" for i in range(50)) + "Content\n" * 100
        mapped, details = self.prepare(original, max_items=5)
        self.assertEqual(details["navigation_items"], 5)
        self.assertEqual(details["navigation_omitted"], 46)
        self.assertIn("Ещё 46 разделов", mapped)

    def test_no_heading_or_ambiguous_document_map_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "without usable headings"):
            self.prepare("Content\n" * 101)
        mapped, _ = self.prepare("# Guide\n")
        with self.assertRaisesRegex(ValueError, "Multiple document-map"):
            self.prepare(mapped + mapped)

    def test_full_internal_note_can_have_its_own_large_document_map(self):
        original = note(record(), "## Full context\n" + "Evidence detail\n" * 101)
        mapped, result = self.prepare(original)
        self.assertTrue(result["navigation_required"])
        self.assertEqual(clean_markdown(mapped).text, "")

    def test_setext_headings_are_available(self):
        found = headings("Guide\n=====\n\nStorage\n-------\n")
        self.assertEqual([item["title"] for item in found], ["Guide", "Storage"])
        self.assertEqual([item["line"] for item in found], [1, 4])

    def test_in_place_update_detects_changed_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "synthetic.md"
            path.write_bytes(b"New concurrent edit")
            with self.assertRaisesRegex(ValueError, "Input changed"):
                write_updated_file(path, b"Replacement", b"Original snapshot")
            self.assertEqual(path.read_bytes(), b"New concurrent edit")
            self.assertEqual(list(path.parent.glob(".task-context-*")), [])

    def test_batch_write_failure_removes_only_its_outputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "cleaned"
            with self.assertRaises(FileExistsError):
                write_tree(destination, [(Path("a/doc.md"), b"first"), (Path("a/doc.md"), b"second")])
            self.assertFalse(destination.exists())


if __name__ == "__main__":
    unittest.main()
