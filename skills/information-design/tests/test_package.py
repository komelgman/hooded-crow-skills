"""Check the guidance remains usable as a standalone skill."""
from pathlib import Path
import re
import shutil
import tempfile
import unittest


class StandaloneSkillTest(unittest.TestCase):
    def test_copy_resolves_local_references_without_machine_specific_paths(self):
        source = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / 'information-design'
            shutil.copytree(source, target, ignore=shutil.ignore_patterns('tests', '__pycache__'))
            for doc in target.rglob('*.md'):
                text = doc.read_text(encoding='utf-8')
                self.assertNotIn('/Users/', text)
                for link in re.findall(r'\]\(([^)]+)\)', text):
                    if not link.startswith(('http:', 'https:', '#')):
                        self.assertTrue((doc.parent / link.split('#')[0]).is_file(), (doc, link))


if __name__ == '__main__':
    unittest.main()
