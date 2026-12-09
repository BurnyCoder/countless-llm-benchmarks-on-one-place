"""Command-line orchestrator: the ONLY place that wires pipeline phases together.

Global context:
    The pipeline is fetch -> resolve -> validate -> merge -> popularity -> analysis -> export.
    Each phase lives in its own module and exposes one `run(...)` style function; this file just
    parses arguments, sets up logging and calls those functions in order. Scheduled CI runs
    `llmbench refresh`; developers run individual phases.

Local explanation:
    Sub-commands are registered in `COMMANDS`; each maps to a small handler taking the parsed
    argparse namespace. Handlers import their phase module lazily so `llmbench --help` stays fast
    and a broken optional dependency cannot break unrelated commands.
    Source for sub-command pattern: https://docs.python.org/3/library/argparse.html#sub-commands
"""

from __future__ import annotations

import argparse
import logging
import platform
import sys
from collections.abc import Callable

from llmbench import __version__
from llmbench.log import setup_logging
from llmbench.settings import SECRET_KEYS, SWITCH_KEYS, get_settings, load_secrets, mask, paths

log = logging.getLogger("llmbench")


def cmd_info(args: argparse.Namespace) -> int:
    """Print environment, settings and which secrets are present (never their values)."""
    p = paths()
    s = get_settings()
    secrets = load_secrets(p["root"])
    log.info("llmbench %s on Python %s (%s)", __version__, platform.python_version(), platform.system())
    log.info("project root: %s", p["root"])
    log.info("settings: seed=%d bootstrap_b=%d gates=%s", s.seed, s.bootstrap_b, s.gates.model_dump())
    for key in SECRET_KEYS:
        log.info("secret %-20s %s", key, mask(secrets.get(key)))  # Presence only.
    for key in SWITCH_KEYS:
        log.info("switch %-20s %s", key, secrets.get(key, "-"))  # Switches are not secret.
    return 0


def cmd_fetch(args: argparse.Namespace) -> int:
    """Phase 1: download + parse + gate every source (failures keep last-good data)."""
    from llmbench.fetch import run_fetch  # Lazy import keeps `--help` fast.

    only = {s.strip() for s in args.only.split(",")} if args.only else None
    status = run_fetch(only, offline=args.offline, force=args.force)
    for sid, st in sorted(status.items()):
        if only is None or sid in only:
            log.info("source %-12s %-9s rows=%s %s", sid, st.get("status"), st.get("rows"), st.get("error") or "")
    return 0  # Per-source failures are isolated by design; global gates run in `build`.


def cmd_catalog_seed(args: argparse.Namespace) -> int:
    """Append benchmarks seen in source registries but missing from config/benchmarks.yaml (for review)."""
    from llmbench.catalog import load_registries, seed_catalog

    p = paths()
    added = seed_catalog(p["config"] / "benchmarks.yaml", load_registries(p["registry"]))
    log.info("catalog-seed: %d new entr%s: %s", len(added), "y" if len(added) == 1 else "ies", ", ".join(added) or "-")
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    """Phases 2-4 + export: resolve models, merge headline cells, global gate, write data/processed + site JSON."""
    from datetime import UTC, datetime

    import pandas as pd

    from llmbench import export_site, merge, resolve
    from llmbench.catalog import build_catalog, load_curated, load_registries
    from llmbench.fileio import read_json
    from llmbench.schema import INDEPENDENT_RUN_BY
    from llmbench.validate import global_gate_failures

    p, s = paths(), get_settings()
    scores = merge.load_scores(p["sources"])
    models_reg = load_registries(p["registry"], kind="models")
    bench_reg = load_registries(p["registry"])
    catalog = build_catalog(load_curated(p["config"] / "benchmarks.yaml"), bench_reg)
    res = resolve.resolve(
        scores,
        models_reg,
        resolve.load_org_map(p["config"] / "orgs.yaml"),
        resolve.Aliases.load(p["config"] / "model_aliases.yaml"),
    )
    tables = merge.build_tables(scores, bench_reg, catalog, res, s.conflict_pp)
    if (usage_csv := p["registry"] / "openrouter_usage.csv").is_file():
        tables.usage = merge.model_usage(pd.read_csv(usage_csv), res.registry_ids, set(tables.models.model_id))
    status_path, summary_path = p["status"] / "sources.json", p["processed"] / "summary.json"
    status = read_json(status_path) if status_path.is_file() else {}
    previous = read_json(summary_path) if summary_path.is_file() else None
    reasons = global_gate_failures(tables.summary["n_cells"], previous, status, s.gates, datetime.now(UTC))
    if tables.summary["n_cells"] == 0:  # Never publishable, even with --force: it would blank the site.
        log.error("build: 0 headline cells; nothing written")
        return 1
    if reasons and not args.force:
        log.error("build: global gate failed, nothing written (use --force to override): %s", "; ".join(reasons))
        return 1
    merge.write_processed(tables, p["processed"])
    method = {  # Settings the About page explains; exported so the site never hard-codes them.
        "conflict_pp": s.conflict_pp,
        "stale_days": s.gates.stale_days,
        "min_cell_ratio": s.gates.min_cell_ratio,
        "effort_rank": merge.EFFORT_RANK,
        "unstated_rank": merge.UNSTATED_RANK,
        "independent_run_by": list(INDEPENDENT_RUN_BY),
    }
    export_site.export(tables, status, method, p["site_gen"], p["site_public"])
    log.info("build: %s", {k: v for k, v in tables.summary.items() if k.startswith("n_")})
    return 0


def cmd_refresh(args: argparse.Namespace) -> int:
    """Scheduled job: fetch every source, then build. Non-zero exit (global gate) means no commit and no deploy.

    --force applies to both phases: the fetch comparison gates and the build's global gate (refresh.yml's
    `accept_drop` input, used after a maintainer has reviewed the change). A build with 0 cells still fails.
    """
    from llmbench.fetch import run_fetch

    only = {s.strip() for s in args.only.split(",")} if args.only else None
    run_fetch(only, offline=False, force=args.force)
    return cmd_build(args)


def cmd_status(args: argparse.Namespace) -> int:
    """Print the run summary (Markdown) to stdout; refresh.yml appends it to the GitHub job summary."""
    from llmbench.fileio import read_json
    from llmbench.status import markdown

    p = paths()
    status_path, summary_path = p["status"] / "sources.json", p["processed"] / "summary.json"
    status = read_json(status_path) if status_path.is_file() else {}
    summary = read_json(summary_path) if summary_path.is_file() else None
    sys.stdout.write(markdown(status, summary))  # Logs go to stderr, so stdout is the Markdown alone.
    return 0


def _force_arg(p: argparse.ArgumentParser) -> None:
    p.add_argument("--force", action="store_true", help="Write outputs even if the global gate fails.")


def _fetch_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--only", help="Comma-separated source ids to run (default: all registered sources).")
    p.add_argument("--offline", action="store_true", help="Re-parse the newest local raw payload; no download.")
    p.add_argument(
        "--force",
        action="store_true",
        help="Skip the gates that compare with last-good (after reviewing a parser change); schema checks still run.",
    )


def _refresh_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--only", help="Comma-separated source ids to fetch (default: all registered sources).")
    p.add_argument(
        "--force",
        action="store_true",
        help="Accept a reviewed change: skip fetch comparison gates and the global gate.",
    )


def _no_args(p: argparse.ArgumentParser) -> None:
    """Sub-command without options."""


# Registry of sub-commands: name -> (handler, help text, argument configurator).
Configure = Callable[[argparse.ArgumentParser], None]
COMMANDS: dict[str, tuple[Callable[[argparse.Namespace], int], str, Configure]] = {
    "info": (cmd_info, "Show environment, settings and secret presence (values are never printed).", _no_args),
    "fetch": (cmd_fetch, "Download, parse and gate all sources into data/sources/ (keeps last-good).", _fetch_args),
    "catalog-seed": (cmd_catalog_seed, "Append unaliased registry benchmarks to config/benchmarks.yaml.", _no_args),
    "build": (cmd_build, "Resolve, merge and export: data/processed/ plus the site's JSON.", _force_arg),
    "refresh": (cmd_refresh, "Fetch all sources, then build (the daily scheduled job).", _refresh_args),
    "status": (cmd_status, "Print a Markdown summary of source status and build counts.", _no_args),
}


def build_parser() -> argparse.ArgumentParser:
    """Construct the argparse parser with one sub-parser per registered command."""
    parser = argparse.ArgumentParser(
        prog="llmbench",
        description="Aggregate public LLM benchmark leaderboards into one provenance-tracked dataset and website.",
    )
    parser.add_argument("--version", action="version", version=f"llmbench {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable DEBUG logging.")
    sub = parser.add_subparsers(dest="command", required=True, metavar="<command>")
    for name, (_handler, help_text, configure) in COMMANDS.items():
        configure(sub.add_parser(name, help=help_text, description=help_text))
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point (pyproject [project.scripts] llmbench = llmbench.pipeline:main)."""
    args = build_parser().parse_args(argv)
    log_path = setup_logging(args.command, paths()["logs"], logging.DEBUG if args.verbose else logging.INFO)
    log.info("command=%s log=%s", args.command, log_path)
    handler, _, _ = COMMANDS[args.command]
    return handler(args)


if __name__ == "__main__":  # Allows `python -m llmbench.pipeline ...`.
    sys.exit(main())
