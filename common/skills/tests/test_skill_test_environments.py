from pathlib import Path
import sys
import subprocess
import os
import tempfile
import unittest

from common.skills import test_environments
from common.skills import validation


class SkillTestEnvironmentsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.skill = self.root / 'skills/example'
        self.skill.mkdir(parents=True)
        self.cache = self.root / 'cache'

    def test_skill_environment_tracks_its_own_requirements(self):
        requirements = self.skill / 'requirements.txt'
        requirements.write_text('example>=1\n')
        first = test_environments.environment_path(self.root, self.cache, 'example')
        requirements.write_text('example>=2\n')
        second = test_environments.environment_path(self.root, self.cache, 'example')
        self.assertNotEqual(first, second)
        self.assertIn('example', str(first))

    def test_runtime_and_test_requirements_both_change_environment(self):
        (self.skill / 'requirements.txt').write_text('example>=1\n')
        (self.skill / 'test-requirements.txt').write_text('fixture>=1\n')
        first = test_environments.environment_path(self.root, self.cache, 'example')
        (self.skill / 'test-requirements.txt').write_text('fixture>=2\n')
        self.assertNotEqual(first, test_environments.environment_path(self.root, self.cache, 'example'))

    def test_environment_tracks_local_optional_requirements_includes(self):
        suite = self.skill / 'test-requirements.txt'
        suite.write_text('-r requirements-java.txt\n')
        java = self.skill / 'requirements-java.txt'
        java.write_text('fixture>=1\n')
        key = test_environments.environment_path(self.root, self.cache, 'example')
        java.write_text('fixture>=2\n')
        self.assertNotEqual(key, test_environments.environment_path(self.root, self.cache, 'example'))
        self.assertEqual(test_environments.requirements(self.root, 'example'), [suite])

    def test_prepared_empty_environment_is_separate_python(self):
        python = test_environments.prepare(self.root, self.cache, 'example')
        self.assertTrue(python.is_file())
        self.assertNotEqual(subprocess.check_output([str(python), '-c', 'import sys; print(sys.prefix)'], text=True).strip(), sys.prefix)
        self.assertEqual(python, test_environments.prepared_python(self.root, self.cache, 'example'))

    def test_changed_requirements_invalidate_prepared_environment(self):
        test_environments.prepare(self.root, self.cache, 'example')
        (self.skill / 'test-requirements.txt').write_text('example>=1\n')
        self.assertIsNone(test_environments.prepared_python(self.root, self.cache, 'example'))

    def test_suite_runs_in_the_selected_environment(self):
        python = test_environments.prepare(self.root, self.cache, 'example')
        suite = self.skill / 'tests'
        suite.mkdir()
        (suite / 'test_identity.py').write_text(
            'import sys, unittest\nclass T(unittest.TestCase):\n'
            f' def test_prefix(self): self.assertEqual(sys.prefix, {str(python.parent.parent.resolve())!r})\n')
        result = validation.execute_suite(suite, self.root / 'report', python=python)
        self.assertEqual(result['status'], 'PASSED', result)

    def test_isolated_environment_does_not_inherit_pythonpath(self):
        env = validation.clean_environment(self.root / 'home', inherited={
            'PATH': os.defpath, 'PYTHONPATH': '/synthetic/external/packages'}, isolated=True)
        self.assertNotIn('/synthetic/external/packages', env['PYTHONPATH'])
        self.assertEqual(len(env['PYTHONPATH'].split(os.pathsep)), 1)

    def test_cleanup_removes_obsolete_and_deleted_skill_environments(self):
        current = test_environments.prepare(self.root, self.cache, 'example').parent.parent
        stale = self.cache / 'example' / ('a' * 20)
        removed = self.cache / 'removed-skill' / ('b' * 20)
        stale.mkdir(parents=True)
        removed.mkdir(parents=True)
        (stale / '.ready').touch()
        (removed / '.ready').touch()
        self.assertEqual(test_environments.clean_unused(self.root, self.cache, ['example'], all_skills=True), 2)
        self.assertTrue(current.exists())
        self.assertFalse(stale.exists())
        self.assertFalse(removed.exists())
