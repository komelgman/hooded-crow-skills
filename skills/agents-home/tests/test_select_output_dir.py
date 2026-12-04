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

    def test_installed_selector_obeys_run_budget_from_environment(self):
        output = self.select('--project-root', str(self.project), '--skill', 'example-skill', '--scope', 'large')
        (output / 'image.tar').write_bytes(b'x' * 2048)
        args = [sys.executable, str(self.scripts / 'select_output_dir.py'),
                '--project-root', str(self.project), '--skill', 'example-skill', '--scope', 'next']
        env = dict(os.environ, AGENTS_HOME=str(self.home), AGENTS_HOME_RUNS_MAX_BYTES='100')
        failed = subprocess.run(args, env=env, capture_output=True, text=True, timeout=10)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn('run budget', failed.stderr)
        env['AGENTS_HOME_RUNS_MAX_BYTES'] = '10000'
        passed = subprocess.run(args, env=env, capture_output=True, text=True, timeout=10)
        self.assertEqual(passed.returncode, 0, passed.stderr)
        self.assertTrue(Path(json.loads(passed.stdout)['output_dir']).is_dir())
        self.assertEqual((output / 'image.tar').stat().st_size, 2048)

    def test_unicode_git_root_without_utf8_environment(self):
        project = self.root / 'Проект-資料'
        project.mkdir()
        subprocess.run(['git', '-C', str(project), 'init', '-q'], check=True, capture_output=True)
        nested = project / 'nested'
        nested.mkdir()
        env = dict(os.environ, AGENTS_HOME='', PYTHONUTF8='0', PYTHONIOENCODING='ascii')
        command = [sys.executable, str(self.scripts/'select_output_dir.py'), '--project-root', str(nested),
                   '--skill', 'example-skill', '--scope', 'encoding']
        result = subprocess.run(command, env=env, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8'))
        output = Path(json.loads(result.stdout.decode('utf-8'))['output_dir'])
        self.assertEqual(output, project/'.agents-home/example-skill/runs/encoding/result')
        command[command.index(str(nested))] = str(project/'Нет-資料')
        failure = subprocess.run(command, env=env, capture_output=True, timeout=10)
        self.assertNotEqual(failure.returncode, 0)
        self.assertIn('Нет-資料', failure.stderr.decode('utf-8'))
