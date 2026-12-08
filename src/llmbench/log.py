"""Timestamped logging to logs/<UTC timestamp>_<command>.log and the terminal.

Global context:
    Every CLI invocation (fetch, build, refresh, ...) gets its own log file so a scheduled CI run
    can be audited afterwards (logs are uploaded as a workflow artifact). The same messages are
    streamed to stderr in real time.

Local explanation:
    Uses only the standard library `logging` module with an ISO-8601 UTC formatter.
    Source: https://docs.python.org/3/library/logging.html#formatter-objects
"""

from __future__ import annotations

import logging
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"  # e.g. 2026-12-08T22:01:02Z INFO llmbench.fetch: ...
DATEFMT = "%Y-%m-%dT%H:%M:%SZ"  # ISO-8601, explicit Z because we force UTC below.


def setup_logging(command: str, logs_dir: Path, level: int = logging.INFO) -> Path:
    """Configure root logging for one CLI command; return the path of the new log file."""
    logs_dir.mkdir(parents=True, exist_ok=True)  # logs/ is gitignored, create on demand.
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")  # Sortable, filesystem-safe timestamp.
    log_path = logs_dir / f"{stamp}_{command}.log"
    formatter = logging.Formatter(FORMAT, DATEFMT)
    formatter.converter = time.gmtime  # Render asctime in UTC so local and CI logs line up.
    file_handler = logging.FileHandler(log_path, encoding="utf-8")  # Full, untruncated record.
    file_handler.setFormatter(formatter)
    stream_handler = logging.StreamHandler(sys.stderr)  # Real-time terminal output.
    stream_handler.setFormatter(formatter)
    root = logging.getLogger()
    for handler in list(root.handlers):  # Idempotent: tests may call setup_logging repeatedly.
        root.removeHandler(handler)
        handler.close()
    root.addHandler(file_handler)
    root.addHandler(stream_handler)
    root.setLevel(level)
    for noisy in ("httpx", "httpcore", "urllib3", "matplotlib", "fsspec", "huggingface_hub"):
        logging.getLogger(noisy).setLevel(logging.WARNING)  # Keep third-party chatter out of our logs.
    return log_path
