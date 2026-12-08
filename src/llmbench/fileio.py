"""Deterministic, atomic file writers for CSV and JSON outputs.

Global context:
    Processed data is committed to git by the daily refresh job, and the CI checks that an offline
    rebuild reproduces it byte-for-byte. That only works if every writer is deterministic: fixed
    row order, fixed column order, fixed float formatting and LF line endings on every OS.
    Atomic writes (temp file + os.replace) guarantee a crash never leaves a half-written
    last-good file behind.

Local explanation:
    * pandas `to_csv(lineterminator=..., float_format=...)`:
      https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.to_csv.html
    * `os.replace` is atomic on POSIX and Windows when source and target share a filesystem:
      https://docs.python.org/3/library/os.html#os.replace
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pandas as pd

FLOAT_FORMAT = "%.10g"  # 10 significant digits: lossless enough for scores, stable across platforms.


def _atomic_write_text(path: Path, text: str) -> None:
    """Write text to path atomically with LF newlines and UTF-8 encoding."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")  # Same dir => same filesystem.
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:  # newline="\n" forbids CRLF on Windows.
            fh.write(text)
        os.replace(tmp, path)  # Atomic swap: readers see either the old or the new file.
    except BaseException:
        Path(tmp).unlink(missing_ok=True)  # Never leave temp files around on failure.
        raise


def write_csv(df: pd.DataFrame, path: Path, sort_by: Sequence[str] | None = None) -> None:
    """Write df as CSV with sorted rows/columns order preserved, LF endings and fixed float format."""
    out = df
    if sort_by:  # Stable mergesort keeps ties in input order, making output order deterministic.
        out = df.sort_values(list(sort_by), kind="mergesort", na_position="last").reset_index(drop=True)
    text = out.to_csv(index=False, lineterminator="\n", float_format=FLOAT_FORMAT)
    _atomic_write_text(path, text)


def read_csv(path: Path) -> pd.DataFrame:
    """Read a CSV written by write_csv (empty strings stay NaN so missing stays missing)."""
    return pd.read_csv(path, keep_default_na=True, low_memory=False)


def _default(obj: Any) -> Any:
    """JSON fallback for numpy/pandas scalars and timestamps."""
    if hasattr(obj, "item"):  # numpy scalar -> Python scalar.
        return obj.item()
    if hasattr(obj, "isoformat"):  # datetime/date/Timestamp -> ISO string.
        return obj.isoformat()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serialisable")


def write_json(obj: Any, path: Path, compact: bool = False) -> None:
    """Write obj as JSON with sorted keys; compact=True for browser payloads, pretty otherwise."""
    # allow_nan=False: NaN is not valid JSON; callers must convert missing values to None (null) first.
    shape = {"separators": (",", ":")} if compact else {"indent": 2}
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, default=_default, allow_nan=False, **shape)
    _atomic_write_text(path, text + "\n")


def read_json(path: Path) -> Any:
    """Read a UTF-8 JSON file."""
    return json.loads(path.read_text(encoding="utf-8"))
