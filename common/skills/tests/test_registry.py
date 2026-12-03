import json
from pathlib import Path
import tempfile
import shutil
import unittest
from common.skills import validation


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.skill=self.root/'skills/example';(self.skill/'scripts').mkdir(parents=True)
        (self.skill/'tests').mkdir();(self.skill/'tests/test_cli.py').write_text('')
        (self.skill/'SKILL.md').write_text('---\nname: example\ndescription: Example capability\n---\n')
        (self.skill/'scripts/cli.py').write_text('if __name__ == "__main__": pass\n')
        self.spec={'tests':'tests','commands':[{'path':'scripts/cli.py','describe':'none'}],
                   'internal_entrypoints':[], 'optional_skips':[], 'requirements':[], 'platforms':['darwin','linux']}
        (self.root/'common/skills').mkdir(parents=True)
        self.path=self.root/'common/skills/registry.json'
        self.save()

    def save(self): self.path.write_text(json.dumps({'schema_version':1,'skills':{'example':self.spec}}))

    def test_existing_and_declared_skills_must_match(self):
        other=self.root/'skills/missing';other.mkdir();(other/'SKILL.md').write_text('')
        with self.assertRaisesRegex(ValueError,'registry mismatch'):validation.load_registry(self.root)

    def test_new_cli_cannot_be_silently_omitted(self):
        (self.skill/'scripts/new.py').write_text('if __name__ == "__main__": pass\n')
        with self.assertRaisesRegex(ValueError,'command registry mismatch'):validation.load_registry(self.root)

    def test_executable_shebang_python_cli_cannot_bypass_registry(self):
        script=self.skill/'scripts/new.py'
        script.write_text('#!/usr/bin/env python3\nimport argparse\nargparse.ArgumentParser().parse_args()\n')
        script.chmod(0o755)
        with self.assertRaisesRegex(ValueError,'command registry mismatch'):
            validation.load_registry(self.root)

    def test_missing_public_command_is_rejected(self):
        (self.skill/'scripts/cli.py').unlink()
        with self.assertRaisesRegex(ValueError,'command registry mismatch'):validation.load_registry(self.root)

    def test_empty_suite_is_rejected(self):
        (self.skill/'tests/test_cli.py').unlink()
        with self.assertRaisesRegex(ValueError,'test suite'):validation.load_registry(self.root)

    def test_instruction_only_requires_explicit_kind_and_no_entrypoints(self):
        (self.skill/'scripts/cli.py').unlink()
        self.spec['commands'] = []
        with self.assertRaisesRegex(ValueError, 'no public commands'):
            self.save(); validation.load_registry(self.root)
        self.spec['kind'] = 'instruction-only'; self.save()
        self.assertEqual(list(validation.load_registry(self.root)), ['example'])
        (self.skill/'scripts/cli.py').write_text('if __name__ == "__main__": pass\n')
        self.spec['commands'] = [{'path':'scripts/cli.py', 'describe':'none'}]; self.save()
        with self.assertRaisesRegex(ValueError, 'instruction-only skill cannot declare entrypoints'):
            validation.load_registry(self.root)

    def test_valid_registry_loads(self):
        self.assertEqual(list(validation.load_registry(self.root)),['example'])

    def test_installed_catalog_detects_missing_and_stale_bundle(self):
        installed=self.root/'installed';installed.mkdir()
        result=validation.check_installed_catalog(self.root,installed,{'example':self.spec})
        self.assertEqual(result['skills'][0]['status'],'MISSING')
        shutil.copytree(self.skill,installed/'example')
        self.assertEqual(validation.check_installed_catalog(self.root,installed,{'example':self.spec})['status'],'PASSED')
        (installed/'example/scripts/cli.py').write_text('print("old version")')
        result=validation.check_installed_catalog(self.root,installed,{'example':self.spec})
        self.assertEqual(result['skills'][0]['status'],'STALE')
        self.assertIn('scripts/cli.py',result['skills'][0]['changed'])

    def test_removed_runtime_file_is_stale_in_installed_bundle(self):
        installed=self.root/'installed';installed.mkdir()
        shutil.copytree(self.skill,installed/'example')
        (installed/'example/scripts/removed.py').write_text('print("obsolete")')
        result=validation.check_installed_catalog(self.root,installed,{'example':self.spec})
        self.assertEqual(result['status'],'FAILED')
        self.assertEqual(result['skills'][0]['status'],'STALE')
        self.assertIn('scripts/removed.py',result['skills'][0]['changed'])

    def test_actual_registry_includes_every_skill(self):
        actual = {p.parent.name for p in validation.ROOT.glob('skills/*/SKILL.md')}
        self.assertEqual(set(validation.load_registry()), actual)


if __name__=='__main__':unittest.main()
