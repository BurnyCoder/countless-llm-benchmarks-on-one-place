"""Fetch phase: run every source adapter in isolation and keep last-good data on any failure.

Global context:
    First phase of the pipeline. For each registered adapter: download raw payloads, parse to
    score rows, validate, apply gates, and only then atomically replace data/sources/<id>.csv.
    A failing source (network error, upstream format change, gate violation, missing API key)
    never breaks the run: its previous committed CSV stays in place and data/status/sources.json
    records what happened, which the site shows as a status/staleness badge.

Local explanation:
    `run_fetch(only, offline, force)` is called by `llmbench fetch`. `force` skips only the gates
    that compare with last-good (for a reviewed parser change); schema validation still applies.
    LLMBENCH_DISABLE=a,b skips sources; LLMBENCH_FORCE_FAIL=a simulates a failure (used by tests,
    and by the refresh workflow's `force_fail` input to prove isolation works).
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from llmbench.catalog import source_aliases
from llmbench.fileio import FLOAT_FORMAT, read_json, write_csv, write_json
from llmbench.http import Http
from llmbench.schema import BENCHMARK_COLUMNS, MODEL_COLUMNS, SCORE_COLUMNS, read_scores
from llmbench.settings import get_settings, load_secrets, paths
from llmbench.sources import REGISTRY
from llmbench.sources.base import SourceAdapter
from llmbench.validate import source_gate_failures

log = logging.getLogger(__name__)
SORT_KEYS = ["raw_benchmark", "raw_model", "score_id"]  # Deterministic row order for committed CSVs.
# Columns that change when an upstream merely rebuilds its export (fetch time, snapshot date): ignored when deciding
# whether the data changed, so an unchanged upstream causes no commit. The citation line embeds the snapshot date,
# so it is compared with that date masked: a new date alone is no change, a corrected citation template is.
VOLATILE = ("fetched_at", "source_as_of")
_QUERY = re.compile(r"(https?://[^\s?#'\"]+)\?[^\s'\"]*")  # URL query strings may hold keys: never stored.


def _csv_list(value: str | None) -> set[str]:
    """Parse a comma-separated env switch into a set of ids."""
    return {v.strip() for v in (value or "").split(",") if v.strip()}


def _csv_text(df: pd.DataFrame) -> str:
    """Serialise exactly as write_csv would, minus the VOLATILE columns."""
    cols = [c for c in SCORE_COLUMNS if c not in VOLATILE]
    masked = [
        a.replace(d, "\x00as_of\x00") if isinstance(a, str) and isinstance(d, str) and d else a  # Never "{as_of}".
        for a, d in zip(df["attribution"], df["source_as_of"], strict=True)
    ]
    ordered = df.assign(attribution=masked)[cols].sort_values(SORT_KEYS, kind="mergesort").reset_index(drop=True)
    return ordered.to_csv(index=False, lineterminator="\n", float_format=FLOAT_FORMAT)


def _same_data(new: pd.DataFrame, old: pd.DataFrame | None) -> bool:
    """True if new equals old ignoring VOLATILE columns (avoids daily commits when nothing changed upstream)."""
    return old is not None and len(new) == len(old) and _csv_text(new) == _csv_text(old)


def _latest_raw_dir(source_dir: Path) -> Path:
    """Newest dated (YYYY-MM-DD) raw payload folder of a source; ISO dates sort lexicographically."""
    dated = sorted(d for d in source_dir.glob("????-??-??") if d.is_dir())
    if not dated:
        raise FileNotFoundError(f"no raw payload under {source_dir}; run a normal fetch first")
    return dated[-1]


def _today() -> str:
    """UTC date for the status file. Day precision on purpose: staleness is counted in days, and a second run on
    the same day must leave the file byte-identical so the refresh workflow makes no commit (plan M3)."""
    return datetime.now(UTC).strftime("%Y-%m-%d")


def _redact(text: str) -> str:
    """Drop URL query strings from an error message before it is logged into the committed status file."""
    return _QUERY.sub(r"\1?<redacted>", text)


def run_source(
    adapter_cls: type[SourceAdapter],
    secrets: dict[str, str],
    http: Http,
    force_fail: set[str],
    offline: bool = False,
    force: bool = False,
) -> dict:
    """Fetch+parse+gate one source; returns its status dict. Never raises.

    offline=True re-parses the newest local raw payload instead of downloading, so a parser change can be
    applied without mixing in upstream data changes. force=True skips the gates that compare with last-good.
    """
    p, s = paths(), get_settings()
    sid = adapter_cls.id
    status: dict = {"last_attempt": _today(), **adapter_cls.metadata()}
    last_good_path = p["sources"] / f"{sid}.csv"
    missing_env = [k for k in adapter_cls.requires_env if not secrets.get(k)]
    if missing_env:
        log.warning("%s: skipped, missing secret(s) %s; keeping last-good", sid, missing_env)
        return status | {"status": "skipped", "error": f"missing env: {missing_env}"}
    try:
        old = read_scores(last_good_path) if last_good_path.is_file() else None  # A corrupt file fails this source.
        if sid in force_fail:
            raise RuntimeError("forced failure (LLMBENCH_FORCE_FAIL)")
        adapter = adapter_cls(secrets)
        if offline:
            raw_dir = _latest_raw_dir(p["raw"] / sid)
            log.info("%s: offline re-parse of %s", sid, raw_dir)
        else:
            raw_dir = p["raw"] / sid / datetime.now(UTC).strftime("%Y-%m-%d")  # Gitignored verbatim payloads.
            adapter.fetch(raw_dir, http)
        # Prepare every output before publishing any, so a registry parse error cannot leave new scores next to
        # stale registries while the status claims failure (all-or-nothing per source).
        new = adapter.parse(raw_dir)
        reg = adapter.registry(raw_dir)
        if reg is not None:
            reg = reg[MODEL_COLUMNS]
        bench = adapter.benchmarks(raw_dir)
        if bench is not None:
            bench = bench[BENCHMARK_COLUMNS]
        usage = adapter.usage(raw_dir)
        notes = adapter.notes or None
        required = source_aliases(p["config"] / "benchmarks.yaml", sid)
        reasons = source_gate_failures(new, None if force else old, s.gates, required)
        if reasons:
            log.error("%s: rejected by gates (keeping last-good): %s", sid, "; ".join(reasons))
            return status | {"status": "rejected", "error": "; ".join(reasons)[:1000], "notes": notes}
        if force and old is not None:
            log.warning("%s: --force: comparison gates skipped (%s)", sid, source_gate_failures(new, old, s.gates))
        if _same_data(new, old):
            log.info("%s: unchanged upstream (%d rows); last-good kept as is", sid, len(new))
        else:
            write_csv(new[SCORE_COLUMNS], last_good_path, sort_by=SORT_KEYS)
            log.info("%s: wrote %d rows (previous: %s)", sid, len(new), len(old) if old is not None else "none")
        if reg is not None:
            write_csv(reg, p["registry"] / f"{sid}_models.csv", sort_by=["raw_model"])
        if bench is not None:
            write_csv(bench, p["registry"] / f"{sid}_benchmarks.csv", sort_by=["raw_benchmark"])
        if usage is not None:
            write_csv(usage, p["registry"] / f"{sid}_usage.csv", sort_by=list(usage.columns[:2]))
        dates = new["source_as_of"].dropna()
        as_of = str(dates.max()) if len(dates) else None  # NaN is not valid JSON; missing -> null.
        return status | {
            "status": "ok",
            "last_success": status["last_attempt"],
            "rows": len(new),
            "n_models": int(new["raw_model"].nunique()),
            "n_benchmarks": int(new["raw_benchmark"].nunique()),
            "as_of": as_of,
            "error": None,
            "notes": notes,
            "forced": force or None,
        }
    except Exception as exc:  # Isolation: any adapter bug or upstream break is contained here.
        log.exception("%s: failed (keeping last-good)", sid)
        return status | {"status": "failed", "error": _redact(f"{type(exc).__name__}: {exc}")[:1000]}


def run_fetch(only: set[str] | None = None, offline: bool = False, force: bool = False) -> dict[str, dict]:
    """Run all (or `only`) registered sources; merge results into data/status/sources.json."""
    p, s = paths(), get_settings()
    secrets = load_secrets(p["root"])
    disabled = _csv_list(secrets.get("LLMBENCH_DISABLE"))
    force_fail = _csv_list(secrets.get("LLMBENCH_FORCE_FAIL"))
    status_path: Path = p["status"] / "sources.json"
    all_status: dict[str, dict] = read_json(status_path) if status_path.is_file() else {}
    http = Http(s.user_agent, timeout_s=s.http_timeout_s)
    try:
        for sid, cls in sorted(REGISTRY.items()):
            if only and sid not in only:
                continue
            prev = all_status.get(sid, {})
            if sid in disabled:
                all_status[sid] = prev | cls.metadata() | {"status": "disabled"}
                log.info("%s: disabled via LLMBENCH_DISABLE", sid)
                continue
            result = run_source(cls, secrets, http, force_fail, offline, force)
            if offline:  # A re-parse is not a fetch: keep the download time that staleness is measured from.
                result["last_success"] = prev.get("last_success")
            if result["status"] != "ok":  # Preserve last success info for staleness display.
                for key in ("last_success", "rows", "n_models", "n_benchmarks", "as_of"):
                    if key in prev:
                        result.setdefault(key, prev[key])
            all_status[sid] = result
    finally:
        http.close()
    write_json(all_status, status_path)
    ok = sum(1 for v in all_status.values() if v.get("status") == "ok")
    log.info("fetch finished: %d/%d sources ok", ok, len(all_status))
    return all_status
