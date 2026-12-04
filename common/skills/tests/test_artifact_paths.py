import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from common.skills import artifact_paths as paths

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / 'common/skills/artifact_paths.py'


class ArtifactPathsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.env = patch.dict(os.environ, {'AGENTS_HOME': '', 'AGENTS_WORK_DIR': '', 'AGENTS_ARTIFACTS_DIR': ''})
        self.env.start()
        self.env_budget = patch.dict(os.environ, {'AGENTS_HOME_RUNS_MAX_BYTES': str(paths.MAX_RUN_BYTES)})
        self.env_budget.start()
        self.addCleanup(self.env_budget.stop)
        self.addCleanup(self.env.stop)

    def resolve(self, **kwargs):
        return paths.resolve_artifact_dir('example-skill', 'test-run-001', self.root, **kwargs)

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.root), *args], check=True, capture_output=True, text=True).stdout.strip()

    def directory_link(self, link, target):
        if os.name == 'nt':
            subprocess.run(['cmd.exe', '/d', '/c', 'mklink', '/J', str(link), str(target)],
                           check=True, capture_output=True)
        else:
            link.symlink_to(target, target_is_directory=True)

    def test_workspace_default_is_predictable_and_no_temp_fallback(self):
        result = self.resolve()
        self.assertEqual(result['base_dir'], str(self.root / '.agents-home'))
        self.assertEqual(result['output_dir'], str(self.root / '.agents-home/example-skill/runs/test-run-001/result'))
        self.assertTrue(Path(result['output_dir']).is_dir())

    def test_new_override_beats_legacy_and_existing_project_directory(self):
        (self.root / '.agents-home').mkdir()
        with patch.dict(os.environ, AGENTS_HOME=str(self.root/'new'), AGENTS_WORK_DIR='relative-ignored', AGENTS_ARTIFACTS_DIR=str(self.root/'old')):
            result = self.resolve()
        self.assertEqual(result['source'], 'environment')
        self.assertTrue(Path(result['base_dir']).is_relative_to(self.root/'new'))
        self.assertFalse((self.root/'old').exists())
        self.assertEqual(list((self.root/'.agents-home').iterdir()), [])

    def test_old_environment_variables_are_ignored(self):
        for variable in ('AGENTS_WORK_DIR', 'AGENTS_ARTIFACTS_DIR'):
            with self.subTest(variable=variable), patch.dict(os.environ, {variable: str(self.root/'old')}):
                result = self.resolve()
                self.assertEqual(result['base_dir'], str(self.root/'.agents-home'))
                self.assertEqual(result['source'], 'project')
                self.assertFalse((self.root/'old').exists())

    def test_shared_override_is_partitioned_by_project(self):
        other = self.root/'other'; other.mkdir()
        with patch.dict(os.environ, AGENTS_HOME=str(self.root/'shared')):
            one = self.resolve()
            two = paths.resolve_artifact_dir('example-skill', 'test-run-001', other)
            again = self.resolve()
        self.assertNotEqual(one['base_dir'], two['base_dir'])
        self.assertEqual(one, again)

    def test_missing_project_is_error_even_with_override(self):
        with patch.dict(os.environ, AGENTS_HOME=str(self.root/'shared')):
            with self.assertRaisesRegex(ValueError, '--project-root'):
                paths.resolve_artifact_dir('example-skill', 'test')
        self.assertFalse((self.root/'shared').exists())

    def test_invalid_paths_fail_without_fallback(self):
        with self.assertRaises(ValueError):
            paths.resolve_artifact_dir('example-skill', 'test', 'relative')
        with patch.dict(os.environ, AGENTS_HOME='relative'):
            with self.assertRaises(ValueError):
                self.resolve()
        (self.root/'.agents-home').write_text('file')
        with self.assertRaises(ValueError):
            self.resolve()

    def test_git_exclusion_precedes_output_creation(self):
        self.git('init', '-q')
        (self.root/'nested').mkdir()
        result = paths.resolve_artifact_dir('example-skill', 'test', self.root/'nested')
        self.assertEqual(result['base_dir'], str(self.root/'.agents-home'))
        self.assertEqual(self.git('status', '--porcelain', '--untracked-files=all'), '')
        self.assertEqual(self.git('check-ignore', '--', '.agents-home/example-skill/runs/test/result/file'), '.agents-home/example-skill/runs/test/result/file')
        self.assertFalse((self.root/'.gitignore').exists())

    def test_tracked_output_is_rejected_before_writing(self):
        self.git('init', '-q')
        target = self.root/'.agents-home'; target.mkdir(); (target/'tracked').write_text('keep')
        self.git('add', '.agents-home/tracked')
        with self.assertRaisesRegex(ValueError, 'tracked'):
            self.resolve()
        self.assertEqual(list(target.iterdir()), [target/'tracked'])

    def test_git_exclusion_failure_stops_before_creating_base(self):
        self.git('init', '-q')
        exclude = self.root/'.git/info/exclude'; exclude.unlink(); exclude.mkdir()
        with self.assertRaises(ValueError):
            self.resolve()
        self.assertFalse((self.root/'.agents-home').exists())

    def test_linked_worktree_uses_git_reported_exclude_path(self):
        self.git('init', '-q')
        self.git('-c', 'user.name=Test', '-c', 'user.email=test@example.test', 'commit', '--allow-empty', '-qm', 'initial')
        worktree = self.root/'checkout'
        self.git('worktree', 'add', '-q', '--detach', str(worktree))
        try:
            paths.resolve_artifact_dir('example-skill', 'test', worktree)
            status = subprocess.run(['git', '-C', str(worktree), 'status', '--porcelain'], capture_output=True, text=True, check=True)
            self.assertEqual(status.stdout, '')
        finally:
            self.git('worktree', 'remove', '--force', str(worktree))

    def test_symlink_and_traversal_rejected(self):
        elsewhere = self.root/'elsewhere'; elsewhere.mkdir()
        self.directory_link(self.root/'.agents-home', elsewhere)
        with self.assertRaises(ValueError): self.resolve()
        if os.name == 'nt':
            (self.root/'.agents-home').rmdir()
        else:
            (self.root/'.agents-home').unlink()
        with self.assertRaises(ValueError): paths.resolve_artifact_dir('example-skill', '../escape', self.root)
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_completed_cleanup_preserves_state_pending_runs_and_explicit_outputs(self):
        result = self.resolve()
        output = Path(result['output_dir']); (output/'report').write_text('old')
        state = Path(result['base_dir'])/'example-skill/state'; state.mkdir(); (state/'baseline').write_text('keep')
        pending = paths.resolve_artifact_dir('example-skill', 'pending', self.root)
        explicit = self.root/'user-output'; paths.prepare_output_dir(explicit); (explicit/'report').write_text('keep')
        paths.finish_artifact_dir(output, now=0)
        paths.cleanup_runs(output.parent.parent, now=8*86400)
        self.assertFalse(output.exists())
        self.assertTrue(Path(pending['output_dir']).is_dir())
        self.assertTrue((state/'baseline').exists())
        self.assertTrue((explicit/'report').exists())

    def test_size_retention_removes_completed_oldest_only(self):
        result = self.resolve(); output = Path(result['output_dir'])
        (output/'data').write_bytes(b'x'*1000)
        pending = paths.resolve_artifact_dir('example-skill', 'pending', self.root)
        paths.finish_artifact_dir(output, now=1)
        paths.cleanup_runs(output.parent.parent, now=2, max_bytes=100)
        self.assertFalse(output.exists())
        self.assertTrue(Path(pending['output_dir']).exists())

    def test_larger_budget_allows_new_run_without_deleting_active_data(self):
        output = Path(self.resolve()['output_dir'])
        (output/'image.tar').write_bytes(b'x' * 2048)
        with patch.dict(os.environ, AGENTS_HOME_RUNS_MAX_BYTES='100'):
            with self.assertRaisesRegex(ValueError, 'run budget'):
                paths.resolve_artifact_dir('example-skill', 'next', self.root)
        with patch.dict(os.environ, AGENTS_HOME_RUNS_MAX_BYTES='10000'):
            next_run = paths.resolve_artifact_dir('example-skill', 'next', self.root)
        self.assertTrue(Path(next_run['output_dir']).is_dir())
        self.assertEqual((output/'image.tar').stat().st_size, 2048)

    def test_invalid_budget_prevents_cleanup_and_explicit_budget_takes_precedence(self):
        output = Path(self.resolve()['output_dir'])
        (output/'data').write_text('keep')
        paths.finish_artifact_dir(output, now=0)
        for invalid in ('', '-1', '1.5', '50GB', 'none'):
            with self.subTest(value=invalid), patch.dict(os.environ, AGENTS_HOME_RUNS_MAX_BYTES=invalid):
                with self.assertRaisesRegex(ValueError, 'AGENTS_HOME_RUNS_MAX_BYTES'):
                    paths.cleanup_runs(output.parent.parent, now=8*86400)
                self.assertTrue(output.exists())
                paths.cleanup_runs(output.parent.parent, now=1, max_bytes=10000)
                self.assertTrue(output.exists())

    def test_unlimited_size_still_expires_completed_runs_only(self):
        output = Path(self.resolve()['output_dir'])
        (output/'data').write_bytes(b'x' * 2048)
        persistent = Path(paths.resolve_persistent_dir('example-skill', 'research', self.root)['persistent_dir'])
        (persistent/'notes.md').write_text('keep context')
        worktree = self.root/'worktrees/project/task'
        worktree.mkdir(parents=True)
        (worktree/'source.py').write_text('keep source')
        paths.finish_artifact_dir(output, now=1)
        with patch.dict(os.environ, AGENTS_HOME_RUNS_MAX_BYTES='0'):
            paths.cleanup_runs(output.parent.parent, now=2)
            self.assertTrue(output.exists())
            paths.cleanup_runs(output.parent.parent, now=8*86400)
        self.assertFalse(output.exists())
        self.assertEqual((persistent/'notes.md').read_text(), 'keep context')
        self.assertEqual((worktree/'source.py').read_text(), 'keep source')

    def test_temporary_download_is_local_and_removed_on_exception(self):
        output = Path(self.resolve()['output_dir'])
        with self.assertRaisesRegex(RuntimeError, 'failed'):
            with paths.temporary_work_dir(output) as temp:
                temp = Path(temp)
                self.assertTrue(temp.is_relative_to(output.parent/'tmp'))
                (temp/'archive.zip').write_bytes(b'test')
                raise RuntimeError('failed')
        self.assertFalse(temp.exists())

    def test_explicit_output_named_result_keeps_tmp_inside_selected_directory(self):
        output = self.root/'chosen'/'result'
        with paths.temporary_work_dir(output) as temp:
            self.assertTrue(temp.is_relative_to(output))
        self.assertFalse((self.root/'chosen'/'tmp').exists())
        output = self.root/'runs'/'explicit'/'result'
        output.mkdir(parents=True)
        (output.parent / paths.RUN_MARKER).write_text('{}')
        with paths.temporary_work_dir(output) as temp:
            self.assertTrue(temp.is_relative_to(output))

    def test_cleanup_busy_preserves_completed_run(self):
        output = Path(self.resolve()['output_dir'])
        paths.finish_artifact_dir(output, now=0)
        with paths._runs_lock(output.parent.parent):
            with self.assertRaisesRegex(ValueError, 'busy'):
                paths.cleanup_runs(output.parent.parent, now=8*86400)
        self.assertTrue(output.exists())

    def test_unknown_or_invalid_completion_marker_is_never_deleted(self):
        output = Path(self.resolve()['output_dir'])
        marker = output.parent / paths.RUN_MARKER
        for data in ([], {'schema': 'agents-home/1', 'completed_at': True},
                     {'schema': 'agents-home/1', 'completed_at': float('nan')}):
            marker.write_text(json.dumps(data))
            paths.cleanup_runs(output.parent.parent, now=8*86400)
            self.assertTrue(output.exists())

    def test_cleanup_never_follows_symlink(self):
        output = Path(self.resolve()['output_dir'])
        paths.finish_artifact_dir(output, now=0)
        outside = self.root/'outside'; outside.mkdir(); (outside/'keep').write_text('keep')
        output.rmdir(); self.directory_link(output, outside)
        with self.assertRaises(ValueError): paths.cleanup_runs(output.parent.parent, now=8*86400)
        self.assertTrue((outside/'keep').exists())

    def test_persistent_area_is_not_limited_or_cleaned_with_runs(self):
        store = paths.resolve_persistent_dir('example-skill', 'cache/native', self.root)
        persistent = Path(store['persistent_dir'])
        self.assertEqual(persistent, self.root/'.agents-home/example-skill/persistent/cache/native')
        (persistent/'fixture').write_bytes(b'x' * 1024)
        output = Path(paths.resolve_artifact_dir('example-skill', 'run', self.root)['output_dir'])
        (output/'report').write_text('synthetic')
        paths.finish_artifact_dir(output, now=0)
        paths.cleanup_runs(output.parent.parent, now=8*86400, max_bytes=100)
        self.assertFalse(output.exists())
        self.assertEqual((persistent/'fixture').stat().st_size, 1024)

    def test_persistent_inspection_summarizes_metadata_without_following_links(self):
        store = paths.resolve_persistent_dir('example-skill', 'cache/native', self.root)
        persistent = Path(store['persistent_dir'])
        (persistent/'fixture.bin').write_bytes(b'fixture')
        outside = self.root/'outside'; outside.mkdir(); (outside/'secret').write_bytes(b'x'*100)
        self.directory_link(persistent/'external-link', outside)
        report = paths.inspect_persistent('example-skill', self.root)
        entry = report['entries'][0]
        self.assertEqual(entry['name'], 'cache')
        self.assertEqual(entry['bytes'], 7)
        self.assertEqual(entry['symlinks'], 1)
        self.assertTrue(entry['modified_at'])
        self.assertTrue((outside/'secret').is_file())

    def test_persistent_scope_rejects_escape_and_does_not_create_runs(self):
        with self.assertRaises(ValueError):
            paths.resolve_persistent_dir('example-skill', '../escape', self.root)
        store = paths.resolve_persistent_dir('example-skill', 'cache', self.root)
        self.assertFalse((Path(store['base_dir'])/'example-skill/runs').exists())

    def test_persistent_operations_do_not_invoke_run_cleanup(self):
        with patch.object(paths, '_cleanup_runs', side_effect=AssertionError('must not clean runs')):
            paths.resolve_persistent_dir('example-skill', 'cache', self.root)
            report = paths.inspect_persistent('example-skill', self.root)
        self.assertEqual(report['status'], 'success')

    def test_inspection_of_absent_storage_does_not_create_directories(self):
        report = paths.inspect_persistent('example-skill', self.root)
        self.assertEqual(report['entries'], [])
        self.assertFalse((self.root/'.agents-home').exists())

    def test_persistent_cli_can_inspect_a_nested_scope(self):
        args = [sys.executable, str(SCRIPT), '--skill', 'example-skill', '--project-root', str(self.root)]
        env = {**os.environ, 'AGENTS_HOME': ''}
        create = subprocess.run([*args, '--persistent', '--scope', 'cache/native'], env=env,
                                capture_output=True, text=True, check=True)
        directory = Path(json.loads(create.stdout)['persistent_dir'])
        (directory/'fixture').write_text('synthetic')
        inspect = subprocess.run([*args, '--inspect-persistent', '--scope', 'cache/native'], env=env,
                                 capture_output=True, text=True, check=True)
        report = json.loads(inspect.stdout)
        self.assertEqual(report['status'], 'success')
        self.assertEqual(report['entries'][0]['name'], 'fixture')

    def test_persistent_inspection_reports_unreadable_entries(self):
        store = paths.resolve_persistent_dir('example-skill', 'cache', self.root)
        denied = Path(store['persistent_dir'])/'denied'
        denied.write_text('synthetic')
        original = Path.lstat
        def restricted(path):
            if path == denied:
                raise PermissionError(13, 'synthetic denial')
            return original(path)
        with patch.object(Path, 'lstat', restricted):
            report = paths.inspect_persistent('example-skill', self.root, 'cache')
        self.assertEqual(report['status'], 'partial')
        self.assertEqual(report['errors'][0]['path'], 'denied')

    def test_persistent_scope_cannot_follow_a_symlink(self):
        store = paths.resolve_persistent_dir('example-skill', 'cache', self.root)
        outside = self.root/'outside'; outside.mkdir()
        self.directory_link(Path(store['persistent_dir'])/'link', outside)
        with self.assertRaises(ValueError):
            paths.resolve_persistent_dir('example-skill', 'cache/link/item', self.root)
        with self.assertRaises(ValueError):
            paths.inspect_persistent('example-skill', self.root, 'cache/link')
        self.assertEqual(list(outside.iterdir()), [])


if __name__ == '__main__': unittest.main()
