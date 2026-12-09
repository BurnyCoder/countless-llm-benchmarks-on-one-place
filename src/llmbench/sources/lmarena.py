"""LMArena (arena.ai) adapter: overall arena ratings from the official Hugging Face dataset.

Global context:
    LMArena ranks models by pairwise human votes. Its website's terms forbid scraping, so this adapter reads only
    the CC BY 4.0 dataset `lmarena-ai/leaderboard-dataset` on the Hugging Face Hub (plan, data-source table), which
    the LMArena team updates as leaderboards are published. One subset per arena, split `latest` = the most recent
    published leaderboard. Only the `overall` category is kept (plan M4); per-category ratings (coding, math, ...)
    are a later addition.
    Dataset card: https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset (schema, subsets, notes).

Local explanation:
    * Which subset per arena: the card notes that on 2025-05-16 "style control was made the default for text and
      vision arenas", so those two use their `_style_control` subset (the number arena.ai shows). No such statement
      exists for search and document, so they use the base subset; webdev and agent have only one.
    * Bradley-Terry arenas give `rating` (an Elo-scale "Arena Score") with `rating_lower`/`rating_upper` bounds and
      `vote_count`. The agent arena gives an IPS score (`score`, 95% bounds, `observation_count`) on its own scale
      (https://arena.ai/blog/agent-arena-methodology/), so it is a separate benchmark with unit "score".
    * LMArena runs the arena itself, so rows are `maintainer`-run; the configuration in a display name
      ("Claude Opus 4.5 (High, 32K, 20251101)") becomes reasoning_effort/snapshot via naming.parse_model_name.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pandas as pd

from llmbench.http import Http
from llmbench.naming import label_effort, parse_model_name, pick_effort, strip_config_label
from llmbench.sources.base import SourceAdapter, finalize_rows, now_iso, register

log = logging.getLogger(__name__)

REPO = "lmarena-ai/leaderboard-dataset"
HUB = "https://huggingface.co"
INFO_URL = f"{HUB}/api/datasets/{REPO}"  # Dataset metadata incl. the commit sha, saved for provenance.
SPLIT_FILE = "latest-00000-of-00001.parquet"  # File layout as listed on the Hub (one parquet file per split).
# raw_benchmark (= the subset used) -> arena.ai leaderboard page shown as each row's source link.
SUBSETS = {
    "text_style_control": "https://arena.ai/leaderboard/text",
    "vision_style_control": "https://arena.ai/leaderboard/vision",
    "webdev": "https://arena.ai/leaderboard/webdev",
    "search": "https://arena.ai/leaderboard/search",
    "document": "https://arena.ai/leaderboard/document",
    "agent": "https://arena.ai/leaderboard/agent",
}
IPS_SUBSETS = {"agent"}  # Inverse-propensity-scored arenas: `score` columns instead of `rating`.
OVERALL = "overall"


def subset_url(subset: str, revision: str = "main") -> str:
    """Direct download URL of a subset's `latest` split at a revision (branch or commit sha), as built by
    huggingface_hub.hf_hub_url: {endpoint}/datasets/{repo}/resolve/{revision}/{filename}."""
    return f"{HUB}/datasets/{REPO}/resolve/{revision}/{subset}/{SPLIT_FILE}"


def _num(v: object) -> float | None:
    return None if v is None or pd.isna(v) else float(v)


@register
class LMArenaAdapter(SourceAdapter):
    id = "lmarena"
    name = "LMArena (arena.ai) leaderboards"
    homepage = "https://arena.ai/leaderboard"
    data_url = f"{HUB}/datasets/{REPO}"
    terms_url = f"{HUB}/datasets/{REPO}"  # Dataset card: license cc-by-4.0.
    license = "CC-BY-4.0"
    attribution = (
        "LMArena, 'Arena Leaderboard Dataset', https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset "
        "(CC BY 4.0), as of {as_of}"
    )
    tier = "A"
    cadence = "daily"
    default_run_by = "maintainer"
    redistribute = True

    def fetch(self, raw_dir: Path, http: Http) -> None:
        http.download(INFO_URL, raw_dir / "dataset_info.json")
        # Download the files of the commit just recorded, so a push between the two requests cannot mix revisions.
        sha = json.loads((raw_dir / "dataset_info.json").read_text(encoding="utf-8")).get("sha") or "main"
        for subset in SUBSETS:
            http.download(subset_url(subset, sha), raw_dir / subset / SPLIT_FILE)

    def parse(self, raw_dir: Path) -> pd.DataFrame:
        fetched_at = now_iso()
        info_path = raw_dir / "dataset_info.json"
        revision = json.loads(info_path.read_text(encoding="utf-8")).get("sha") if info_path.is_file() else None
        rows: list[dict] = []
        skipped: dict[str, str] = {}
        for subset, page in SUBSETS.items():
            path = raw_dir / subset / SPLIT_FILE
            if not path.is_file():
                raise FileNotFoundError(f"missing {subset}/{SPLIT_FILE}")  # Fail closed: never a silent gap.
            df = pd.read_parquet(path)
            overall = df[df["category"] == OVERALL]
            if overall.empty:
                raise ValueError(f"{subset}: no '{OVERALL}' rows")
            latest = overall["leaderboard_publish_date"].max()  # One leaderboard per arena: its newest overall.
            overall = overall[overall["leaderboard_publish_date"] == latest]
            skipped[subset] = f"{len(df) - len(overall)} non-overall or older rows (categories: later milestone)"
            ips = subset in IPS_SUBSETS
            value_col, lo_col, hi_col, n_col = (
                ("score", "score_ci_lower", "score_ci_upper", "observation_count")
                if ips
                else ("rating", "rating_lower", "rating_upper", "vote_count")
            )
            # Upstream can list two entries under one display name (webdev, 2026-12-08: "GPT-5.3-Codex (Codex Harness)"
            # twice, different votes). Both are kept; the repeat is numbered by vote count, never by row position.
            overall = overall.sort_values([n_col, value_col], ascending=False, kind="mergesort")
            seen: dict[str, int] = {}
            for r in overall.to_dict("records"):
                if (value := _num(r[value_col])) is None:
                    continue
                name = str(r["model_name"]).strip()
                seen[name] = seen.get(name, 0) + 1
                parsed = parse_model_name(name)
                n = _num(r.get(n_col))
                rows.append(
                    {
                        "raw_model": name,
                        "raw_benchmark": subset,
                        "raw_org": r.get("organization"),
                        "raw_display_name": strip_config_label(name),
                        "value": value,
                        "unit": "score" if ips else "elo",
                        "ci_low": _num(r.get(lo_col)),
                        "ci_high": _num(r.get(hi_col)),
                        "n_samples": int(n) if n is not None else None,
                        "evaluator": "LMArena",
                        "snapshot": parsed.snapshot,
                        "reasoning_effort": pick_effort(parsed.effort, label_effort(name)),
                        "scaffold": parsed.scaffold,
                        "tools": parsed.tools,
                        "eval_date": latest,
                        "source_as_of": latest,
                        "source_url": page,
                        "_row_key": f"{subset}|{name}" + (f"#{seen[name]}" if seen[name] > 1 else ""),
                        "extra": {
                            "rank": _num(r.get("rank")),
                            "model_license": r.get("license"),
                            "sessions": _num(r.get("session_count")) if ips else None,
                            "hf_revision": revision,
                        },
                    }
                )
        self.notes = {"skipped": skipped, "unmapped": {}}
        log.info("lmarena: %d overall ratings from %d arenas", len(rows), len(SUBSETS))
        return finalize_rows(type(self), rows, fetched_at=fetched_at)
