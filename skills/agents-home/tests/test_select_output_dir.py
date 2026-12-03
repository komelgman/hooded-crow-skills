import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class ChooseOutputDirectoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.project = self.root / 'example-project'
        self.project.mkdir()
        self.home = self.root / 'agents-home'
        installed = self.root / 'installed'
        shutil.copytree(Path(__file__).resolve().parents[1], installed,
                        ignore=shutil.ignore_patterns('tests', '__pycache__'))
        self.scripts = installed / 'scripts'

    def run_selector(self, *args, agents_home=None):
        env = dict(os.environ, AGENTS_HOME=str(self.home) if agents_home is None else agents_home)
        return subprocess.run([sys.executable, str(self.scripts / 'select_output_dir.py'), *args],
                              cwd=self.project, env=env, capture_output=True, text=True, timeout=10)

    def select(self, *args, **kwargs):
        result = self.run_selector(*args, **kwargs)
        self.assertEqual(result.returncode, 0, result.stderr)
        return Path(json.loads(result.stdout)['output_dir'])

    def test_explicit_path_beats_project_rule_and_agents_home(self):
        explicit = self.root / 'explicit'
        project_output = self.project / 'raw' / 'card-123'
        self.assertEqual(self.select('--output-dir', str(explicit),
                                     '--project-output-dir', str(project_output)), explicit)
        self.assertFalse(explicit.exists())
        self.assertFalse(project_output.exists())
        self.assertFalse(self.home.exists())

    def test_project_rule_beats_agents_home(self):
        project_output = self.project / 'raw' / 'card-123'
        self.assertEqual(self.select('--project-output-dir', str(project_output)), project_output)
        self.assertFalse(project_output.exists())
        self.assertFalse(self.home.exists())

    def test_invalid_explicit_path_does_not_fall_back(self):
        project_output = self.project / 'raw' / 'card-123'
        result = self.run_selector('--output-dir', 'relative',
                                   '--project-output-dir', str(project_output))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('--output-dir must be absolute', result.stderr)
        self.assertFalse(project_output.exists())
        self.assertFalse(self.home.exists())

    def test_agents_home_allocates_a_compatible_managed_result(self):
        output = self.select('--project-root', str(self.project), '--skill', 'example-skill',
                             '--scope', 'test-run')
        self.assertTrue(output.is_relative_to(self.home / 'projects'))
        self.assertEqual(output.parts[-4:], ('example-skill', 'runs', 'test-run', 'result'))
        self.assertTrue(output.is_dir())
        marker = json.loads((output.parent / '.agents-run.json').read_text(encoding='utf-8'))
        self.assertEqual(marker, {'schema': 'agents-home/1', 'completed_at': None})
        self.assertFalse((self.project / '.agents-home').exists())

    def test_project_fallback_supports_persistent_output(self):
        output = self.select('--project-root', str(self.project), '--skill', 'example-skill',
                             '--scope', 'results/test-run', '--persistent', agents_home='')
        self.assertEqual(output, self.project / '.agents-home/example-skill/persistent/results/test-run')
        self.assertTrue(output.is_dir())
