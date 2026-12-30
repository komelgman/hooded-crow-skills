import errno
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common.skills import file_lock as locks


class FileLockTests(unittest.TestCase):
    def test_information_context_uses_standalone_copy_of_shared_lock(self):
        shared = Path(locks.__file__)
        packaged = shared.parents[2] / "skills/information-context/scripts/file_lock.py"
        self.assertEqual(packaged.read_bytes(), shared.read_bytes())

    def test_second_process_can_only_lock_after_release(self):
        probe = """
import sys
sys.path.insert(0, sys.argv[1])
from file_lock import file_lock

with open(sys.argv[2], 'a+b') as stream:
    try:
        with file_lock(stream, blocking=False):
            print('acquired')
    except BlockingIOError:
        print('busy')
"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.lock"
            command = [sys.executable, "-I", "-c", probe, str(Path(locks.__file__).parent), str(path)]
            with path.open("a+b") as stream, locks.file_lock(stream):
                busy = subprocess.run(command, capture_output=True, text=True, check=True, timeout=10)
                self.assertEqual(busy.stdout.strip(), "busy")
            acquired = subprocess.run(command, capture_output=True, text=True, check=True, timeout=10)
            self.assertEqual(acquired.stdout.strip(), "acquired")

    def test_windows_waits_for_contention_and_unlocks_after_exception(self):
        operations = []

        def locking(fd, mode, length):
            self.assertEqual(os.lseek(fd, 0, os.SEEK_CUR), 0)
            self.assertEqual(length, 1)
            operations.append(mode)
            if len(operations) == 1:
                raise OSError(errno.EACCES, "contended")

        windows = SimpleNamespace(LK_NBLCK=1, LK_UNLCK=2, locking=locking)
        with tempfile.TemporaryFile("w+b") as stream:
            stream.seek(4)
            with patch.object(locks, "os", SimpleNamespace(name="nt")), \
                 patch.dict(sys.modules, {"msvcrt": windows}):
                with self.assertRaisesRegex(RuntimeError, "body failed"), locks.file_lock(stream):
                    stream.seek(4)
                    raise RuntimeError("body failed")
        self.assertEqual(operations, [windows.LK_NBLCK, windows.LK_NBLCK, windows.LK_UNLCK])

    def test_windows_nonblocking_maps_only_lock_contention_to_busy(self):
        for error, expected in ((errno.EACCES, errno.EAGAIN), (errno.EBADF, errno.EBADF)):
            with self.subTest(error=error), tempfile.TemporaryFile("w+b") as stream:
                def locking(fd, mode, length):
                    raise OSError(error, "lock failed")

                windows = SimpleNamespace(LK_NBLCK=1, locking=locking)
                with patch.object(locks, "os", SimpleNamespace(name="nt")), \
                     patch.dict(sys.modules, {"msvcrt": windows}):
                    with self.assertRaises(OSError) as raised, locks.file_lock(stream, blocking=False):
                        self.fail("Lock was acquired")
                self.assertEqual(raised.exception.errno, expected)
                self.assertEqual(isinstance(raised.exception, BlockingIOError), error == errno.EACCES)
