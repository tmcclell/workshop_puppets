import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

_LOCKS_GUARD = threading.Lock()
_LOCKS: dict[str, threading.Lock] = {}


@contextmanager
def exclusive_file_lease(lock_path: Path) -> Iterator[None]:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    key = str(lock_path.resolve())
    with _LOCKS_GUARD:
        thread_lock = _LOCKS.setdefault(key, threading.Lock())
    thread_lock.acquire()
    stream = None
    os_locked = False
    try:
        stream = lock_path.open("a+b")
        stream.seek(0)
        if not stream.read(1):
            stream.write(b"\0")
            stream.flush()
            os.fsync(stream.fileno())
        stream.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
            os_locked = True
        else:
            import fcntl

            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            os_locked = True
        yield
    finally:
        try:
            if os_locked and stream is not None:
                stream.seek(0)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        finally:
            try:
                if stream is not None:
                    stream.close()
            finally:
                thread_lock.release()


def recover_incomplete_jsonl_tail(path: Path) -> bool:
    if not path.exists():
        return False
    with path.open("r+b") as stream:
        stream.seek(0, os.SEEK_END)
        size = stream.tell()
        if size == 0:
            return False
        stream.seek(-1, os.SEEK_END)
        if stream.read(1) == b"\n":
            return False
        end = size
        retained_size = 0
        while end > 0:
            start = max(0, end - 8192)
            stream.seek(start)
            chunk = stream.read(end - start)
            last_newline = chunk.rfind(b"\n")
            if last_newline >= 0:
                retained_size = start + last_newline + 1
                break
            end = start
        stream.seek(retained_size)
        stream.truncate()
        stream.flush()
        os.fsync(stream.fileno())
    return True
