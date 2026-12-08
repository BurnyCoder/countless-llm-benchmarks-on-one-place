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
    status = run_fetch(only)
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


def _only_arg(p: argparse.ArgumentParser) -> None:
    p.add_argument("--only", help="Comma-separated source ids to run (default: all registered sources).")


def _no_args(p: argparse.ArgumentParser) -> None:
    """Sub-command without options."""


# Registry of sub-commands: name -> (handler, help text, argument configurator).
Configure = Callable[[argparse.ArgumentParser], None]
COMMANDS: dict[str, tuple[Callable[[argparse.Namespace], int], str, Configure]] = {
    "info": (cmd_info, "Show environment, settings and secret presence (values are never printed).", _no_args),
    "fetch": (cmd_fetch, "Download, parse and gate all sources into data/sources/ (keeps last-good).", _only_arg),
    "catalog-seed": (cmd_catalog_seed, "Append unaliased registry benchmarks to config/benchmarks.yaml.", _no_args),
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
