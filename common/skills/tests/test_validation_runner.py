"""The validation entry point must fail on incomplete collection, not just failing assertions."""
import json
import os
import socket
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from common.skills import validation, processes


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        tests = self.root/'tests'; tests.mkdir()
        self.tests = tests

    def worker(self, body):
        (self.tests/'test_example.py').write_text('import unittest\n'+body)
        return validation.execute_suite(self.tests, self.root/'report', environment=validation.clean_environment(self.root/'home'))

    def test_empty_collection_is_not_success(self):
        result = self.worker('')
        self.assertEqual(result['status'], 'NO_TESTS')
        self.assertEqual(result['executed'], 0)

    def test_assertion_failure_is_counted(self):
        result = self.worker('class Example(unittest.TestCase):\n def test_failure(self): self.assertEqual(1, 2)\n')
        self.assertEqual(result['status'], 'FAILED')
        self.assertEqual(result['failed'], 1)
        self.assertEqual(result['executed'], 1)

    def test_unknown_skip_is_not_success(self):
        result = self.worker('class Example(unittest.TestCase):\n def test_skip(self): self.skipTest("unexpected")\n')
        self.assertEqual(result['status'], 'UNEXPECTED_SKIP')
        self.assertEqual(result['executed'], 0)
        self.assertEqual(result['skipped'][0]['reason'], 'unexpected')

    def test_declared_optional_skip_remains_visible(self):
        (self.tests/'test_example.py').write_text('import unittest\nclass Example(unittest.TestCase):\n def test_ok(self): pass\n def test_optional(self): self.skipTest("tool unavailable")\n')
        result = validation.execute_suite(self.tests, self.root/'report', allowed_skips=[
            {'pattern':'test_example.Example.test_optional','reason':'requires optional tool'}],
            environment=validation.clean_environment(self.root/'home'))
        self.assertEqual(result['status'], 'PASSED')
        self.assertEqual(result['executed'], 1)
        self.assertEqual(len(result['skipped']), 1)

    def test_process_error_or_missing_summary_is_not_success(self):
        result = self.worker('import os; os._exit(0)\n')
        self.assertEqual(result['status'], 'NO_SUMMARY')

    def test_timeout_stops_a_detached_child_before_it_can_write(self):
        marker = self.root/'leaked-child'
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            listener.settimeout(10)
            child = (
                'import socket; from pathlib import Path; '
                f'connection=socket.create_connection({listener.getsockname()!r}, timeout=10); '
                'connection.settimeout(None); '
                'connection.sendall(b"r"); '
                'command=connection.recv(1); '
                f'Path({str(marker)!r}).write_text("leaked") if command == b"w" else None; '
                'connection.close()'
            )
            source = ('import unittest,subprocess,sys,time\nclass Example(unittest.TestCase):\n'
                      ' def test_timeout(self):\n'
                      f'  subprocess.Popen([sys.executable,"-c",{child!r}],start_new_session=True)\n'
                      '  time.sleep(30)\n')
            (self.tests/'test_example.py').write_text(source)
            connections = []
            kill_tree = processes._kill_tree

            def kill_ready_tree(process):
                # Synchronize fixture startup before exercising the real cleanup.
                connection, _ = listener.accept()
                self.addCleanup(connection.close)
                connection.settimeout(10)
                connections.append(connection)
                self.assertEqual(connection.recv(1), b'r')
                kill_tree(process)

            with patch.object(processes, '_kill_tree', side_effect=kill_ready_tree):
                result=validation.execute_suite(self.tests,self.root/'report',timeout=1,
                                                environment=validation.clean_environment(self.root/'home'))
            self.assertEqual(result['status'],'TIMEOUT')
            self.assertEqual(len(connections), 1, 'fixture child did not connect')
            connection = connections[0]
            # A surviving child can write only after cleanup has returned.
            try:
                connection.sendall(b'w')
                self.assertEqual(connection.recv(1), b'', 'fixture connection must close on termination')
            except (BrokenPipeError, ConnectionResetError):
                pass
            self.assertFalse(marker.exists(),'child survived suite timeout')

    def test_failed_process_list_refuses_before_starting_fixture(self):
        for code in (0,1):
            with self.subTest(code=code), patch.object(processes.os,'name','posix'), \
                    patch.object(processes.Path,'is_dir',return_value=False), \
                    patch.object(processes.subprocess,'run',return_value=subprocess.CompletedProcess([],code,'','denied')), \
                    patch.object(processes.subprocess,'Popen',side_effect=AssertionError('fixture must not start')):
                with self.assertRaises(PermissionError):
                    processes.run_process([sys.executable,'-c','pass'],timeout=1)

    def test_default_test_home_is_outside_report_tree(self):
        report=self.root/'report'
        source='import unittest,os\nfrom pathlib import Path\nclass Example(unittest.TestCase):\n def test_independent_home(self):\n  self.assertFalse(Path(os.environ["HOME"]).is_relative_to(Path('+repr(str(report))+')))\n'
        (self.tests/'test_example.py').write_text(source)
        result=validation.execute_suite(self.tests,report)
        self.assertEqual(result['status'],'PASSED',Path(result['log_path']).read_text())

    def test_clean_environment_has_no_real_secrets(self):
        env = validation.clean_environment(self.root/'home', inherited={
            'PATH':'/bin','SERVICE_API_KEY':'REAL-SECRET-9f77','API_TOKEN':'REAL-SECRET-9f77',
            'PYTHONPATH':'/private/modules','AGENTS_HOME':'/private/state', 'CUSTOM_PASSWORD':'REAL-SECRET-9f77'})
        self.assertNotIn('REAL-SECRET-9f77', json.dumps(env))
        self.assertNotIn('SERVICE_API_KEY', env)
        self.assertNotIn('API_TOKEN', env)
        self.assertNotEqual(env['PYTHONPATH'], '/private/modules')
        self.assertEqual(env['PATH'], '/bin')
        self.assertEqual(env['AGENTS_HOME'], str(self.root/'home'/'agents'))

    def test_installed_dependencies_survive_isolated_home(self):
        packages = self.root / 'synthetic-packages'
        packages.mkdir()
        (packages / 'synthetic_dependency.py').write_text('VALUE = "available"\n')
        with patch.object(validation.site, 'getsitepackages', return_value=[str(packages)]), \
             patch.object(validation.site, 'getusersitepackages', return_value=str(packages)):
            env = validation.clean_environment(self.root / 'home')
        result = subprocess.run(
            [sys.executable, '-c', 'from synthetic_dependency import VALUE; print(VALUE)'],
            env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'available')

    def test_clean_environment_uses_utf8_in_child_processes(self):
        env = validation.clean_environment(self.root/'home', inherited=dict(os.environ, PYTHONUTF8='0'))
        result = subprocess.run([sys.executable, '-c',
            'import sys,locale; print(sys.flags.utf8_mode); print(locale.getpreferredencoding(False))'],
            env=env, capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout.splitlines(), ['1', 'utf-8'])

    def test_outbound_python_connection_is_blocked(self):
        result = self.worker('import socket\nclass Example(unittest.TestCase):\n def test_external(self): socket.create_connection(("example.invalid", 443), timeout=1)\n')
        self.assertEqual(result['status'], 'FAILED')
        self.assertIn('EXTERNAL_ACCESS_BLOCKED', Path(result['log_path']).read_text())

    def test_installed_metadata_keeps_actual_name_and_length_rules(self):
        root=self.root/'example'; root.mkdir()
        (root/'SKILL.md').write_text('---\nname: example\ndescription: A useful description\n---\n# Example\n')
        self.assertEqual(validation.skill_metadata(root)['name'], 'example')
        (root/'SKILL.md').write_text('---\nname: example\ndescription: '+('x'*201)+'\n---\n')
        with self.assertRaisesRegex(ValueError, '200'):
            validation.skill_metadata(root)


if __name__ == '__main__': unittest.main()
