"""
digest_logging.py  ·  Shared run-logging for the digest scripts
─────────────────────────────────────────────────────────────────
Captures a script's stdout/stderr for the duration of the run (still
echoing to the terminal) and, on exit, prepends that output — newest
run first — to logs/<name>/YYYYMM.log.

Usage (at the top of main()):
    from digest_logging import capture_log
    with capture_log("aiml_digest"):
        ...
"""

import atexit
import io
import sys
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

LOG_DIR = Path.home() / "Documents/Daily/logs"


class _Tee(io.TextIOBase):
    def __init__(self, *streams):
        self.streams = streams

    def write(self, s):
        for stream in self.streams:
            stream.write(s)
        return len(s)

    def flush(self):
        for stream in self.streams:
            stream.flush()


@contextmanager
def capture_log(name: str):
    buffer = io.StringIO()
    real_stdout, real_stderr = sys.stdout, sys.stderr
    sys.stdout = _Tee(real_stdout, buffer)
    sys.stderr = _Tee(real_stderr, buffer)

    def flush_to_file():
        sys.stdout, sys.stderr = real_stdout, real_stderr
        captured = buffer.getvalue()
        if not captured:
            return
        log_path = LOG_DIR / name / f"{datetime.now().strftime('%Y%m')}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        existing = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
        log_path.write_text(captured + existing, encoding="utf-8")

    atexit.register(flush_to_file)
    try:
        yield
    finally:
        atexit.unregister(flush_to_file)
        flush_to_file()
