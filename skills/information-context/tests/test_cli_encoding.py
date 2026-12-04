"""Installed commands must not depend on the caller's Python or console encoding."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class CliEncodingTests(unittest.TestCase):
    def test_installed_commands_emit_utf8_with_ascii_stdio_and_utf8_mode_off(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            installed = root / 'installed'
            shutil.copytree(Path(__file__).resolve().parents[1], installed,
                            ignore=shutil.ignore_patterns('tests', '__pycache__'))
            source = root / 'Заметка-資料.md'
            source.write_text('# Текст 資料\n', encoding='utf-8')
            context = root / 'Контекст.md'
            context.write_text('# Контекст\n', encoding='utf-8')
            env = dict(os.environ, PYTHONUTF8='0', PYTHONIOENCODING='ascii')
            cases = {
                'clean_context.py': ['--check'],
                'export_clean.py': ['--check'],
                'find_context.py': [],
                'prepare_document.py': ['--check', '--summary', 'Описание 資料', '--context', context.name],
            }
            for script, options in cases.items():
                with self.subTest(script=script):
                    command = [sys.executable, str(installed/'scripts'/script), '--input', str(source), *options]
                    result = subprocess.run([*command, '--format', 'json'], env=env, capture_output=True, timeout=10)
                    self.assertEqual(result.returncode, 0, (result.stdout + result.stderr).decode('utf-8'))
                    decoded = result.stdout.decode('utf-8')
                    self.assertTrue(json.loads(decoded)['complete'])
                    self.assertIn('Заметка-資料.md', decoded)
                    command[command.index(str(source))] = str(root/'Нет-資料.md')
                    failure = subprocess.run(command, env=env, capture_output=True, timeout=10)
                    self.assertNotEqual(failure.returncode, 0)
                    self.assertIn('Нет-資料.md', failure.stderr.decode('utf-8'))
                    self.assertNotIn(b'UnicodeEncodeError', failure.stderr)
