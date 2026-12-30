"""Shared source of local file locks for standalone skills."""
from contextlib import contextmanager
import errno
import os
import time


@contextmanager
def file_lock(stream, *, blocking=True):
    """Hold an exclusive lock on a dedicated open binary file."""
    if os.name == "nt":
        import msvcrt

        # Lock the first byte even when the lock file is empty.
        stream.seek(0)
        while True:
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError as error:
                if error.errno != errno.EACCES:
                    raise
                if not blocking:
                    raise BlockingIOError(errno.EAGAIN, "File is already locked") from error
                time.sleep(0.05)
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        return

    import fcntl

    flags = fcntl.LOCK_EX if blocking else fcntl.LOCK_EX | fcntl.LOCK_NB
    fcntl.flock(stream, flags)
    try:
        yield
    finally:
        fcntl.flock(stream, fcntl.LOCK_UN)
