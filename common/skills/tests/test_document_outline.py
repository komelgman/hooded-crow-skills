from pathlib import Path
import tempfile
import unittest

from common.skills.documentation import outline_errors


class DocumentOutlineTests(unittest.TestCase):
    def check(self, text, name="SKILL.md"):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / name
            path.write_text(text, encoding="utf-8")
            return outline_errors(path)

    def test_short_file_needs_no_outline(self):
        self.assertEqual(self.check("# Title\n" + "text\n" * 99), [])

    def test_long_file_requires_outline(self):
        self.assertTrue(self.check("# Title\n" + "text\n" * 100))

    def test_outline_lines_do_not_count_towards_limit(self):
        text = "# Title\n## Оглавление\n- [Раздел](#раздел)\n## Раздел\n" + "text\n" * 98
        self.assertEqual(self.check(text), [])

    def test_long_skill_outline_must_precede_capability_boundary(self):
        text = "# Title\n## Граница возможностей\n## Оглавление\n- [Раздел](#раздел)\n## Раздел\n" + "text\n" * 101
        self.assertTrue(self.check(text))

    def test_long_file_outline_links_must_point_to_actual_section(self):
        text = "# Title\n## Оглавление\n- [Раздел](#отсутствует)\n## Раздел\n" + "text\n" * 101
        self.assertTrue(self.check(text, "guide.md"))

    def test_text_after_outline_counts_towards_document_length(self):
        text = "# Title\n## Оглавление\n- [Раздел](#раздел)\n" + "text\n" * 100 + "## Раздел\n"
        self.assertTrue(self.check(text.replace("#раздел", "#не-существует"), "guide.md"))

    def test_unlabelled_outline_after_title_is_accepted(self):
        text = "# Title\n\n- [Раздел](#раздел)\n\n## Раздел\n" + "text\n" * 101
        self.assertEqual(self.check(text, "guide.md"), [])

    def test_numbered_outline_is_accepted(self):
        text = "# Title\n## Оглавление\n1. [Раздел](#раздел)\n## Раздел\n" + "text\n" * 101
        self.assertEqual(self.check(text, "guide.md"), [])

    def test_heading_in_code_fence_cannot_satisfy_outline(self):
        text = "# Title\n## Оглавление\n- [Раздел](#раздел)\n```md\n## Раздел\n```\n" + "text\n" * 101
        self.assertTrue(self.check(text, "guide.md"))

    def test_every_skill_and_reference_document(self):
        root = Path(__file__).resolve().parents[3] / "skills"
        errors = []
        for skill in sorted(root.iterdir()):
            if not (skill / "SKILL.md").is_file():
                continue
            for path in skill.rglob("*.md"):
                errors.extend(f"{path.relative_to(root)}: {error}" for error in outline_errors(path))
        self.assertEqual(errors, [], "\n".join(errors))
