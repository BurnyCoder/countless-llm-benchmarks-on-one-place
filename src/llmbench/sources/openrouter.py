"""OpenRouter Data API adapter: Artificial Analysis indices, Design Arena ratings, OpenRouter's own evals, usage.

Global context:
    OpenRouter republishes three benchmark sources through one keyed endpoint and also publishes daily token usage
    per model. This is the only legal route for Artificial Analysis numbers on this site: AA's own free API is for
    internal use only (plan, "Artificial Analysis direct API"), while OpenRouter's Data API is CC BY 4.0 with a
    required citation. The public /models list doubles as a model registry (OpenRouter-style canonical ids).
    Docs, checked 2026-12-09:
      https://openrouter.ai/docs/cookbook/administration/data-api (licence, citation, rate limits 30/min, 500/day)
      https://openrouter.ai/docs/api/api-reference/benchmarks/list-benchmarks.md (fields, per-source citations)

Local explanation:
    * Artificial Analysis (`source == "artificial-analysis"`): 0-100 indices, each "the model's best across the
      configurations Artificial Analysis evaluated". Category composite-index on the site (excluded from analyses).
      `coding_index`/`agentic_index` are documented as retired (always null) and are not read.
      A best-of-configurations index states no single effort, so effort is "unknown" (AA's label kept in `extra`).
    * Design Arena: an Elo rating per (arena, category) from crowd-voted tournaments. Several upstream configurations
      can map to one OpenRouter slug ("Muse Spark 1.3 (xhigh)", "Muse Spark 1.3 Max"), so the display name is part
      of the row key and the effort is read from it where stated. The key never includes the tournament count,
      which grows daily; entries that share slug, name, arena and category (two "GLM 5.1") get a rank suffix.
    * OpenRouter evals: `accuracy` (0-1, aggregated over runs) for GPQA Diamond and tau-bench, with no run settings
      published (effort "unknown"); search evals report a `primary_score` (0-1), the search engine and surface,
      and, with `include_run_config=true`, the reasoning effort, agent-turn limit and temperature of the published
      configuration. `total_tasks` counts tasks across runs, not distinct items, so it goes to `extra`.
    * rankings-daily: the top 50 models by tokens (prompt + completion) per UTC day over the last 30 days; usage,
      never quality. Written to data/registry/openrouter_usage.csv by fetch.py.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import pandas as pd

from llmbench.http import Http
from llmbench.naming import EFFORTS, label_effort, strip_config_label
from llmbench.schema import MODEL_COLUMNS
from llmbench.sources.base import SourceAdapter, finalize_rows, now_iso, register

log = logging.getLogger(__name__)

API = "https://openrouter.ai/api/v1"
FILES = {  # raw file -> (url, needs the API key)
    "benchmarks.json": (f"{API}/benchmarks?include_run_config=true", True),  # run_config: search evals only.
    "rankings_daily.json": (f"{API}/datasets/rankings-daily", True),
    "models.json": (f"{API}/models", False),
}
CC_BY = "Licensed under CC BY 4.0."
# Citation per upstream source, worded as the benchmarks endpoint's `meta.citation` gives it, plus the date.
CITATIONS = {
    "artificial-analysis": (
        "Source: Artificial Analysis (artificialanalysis.ai) via OpenRouter (openrouter.ai/rankings)"
    ),
    "design-arena": "Source: Design Arena (www.designarena.ai) via OpenRouter (openrouter.ai/rankings)",
    "openrouter": "Source: OpenRouter evals (openrouter.ai) via OpenRouter (openrouter.ai/rankings)",
}
USAGE_CITATION = "Source: OpenRouter (openrouter.ai/rankings), as of {as_of}. " + CC_BY
AA_INDICES = (  # Field -> shown as its own benchmark; docs: all 0-100, higher is better, null when not published.
    "intelligence_index",
    "finance_and_accounting_index",
    "strategy_and_ops_index",
    "legal_index",
    "healthcare_and_medical_index",
    "engineering_index",
    "economics_index",
    "cyber_index",
    "openness_index",
    "multilingual_index",
    "decision_index",
)
PAGES = {
    "artificial-analysis": "https://artificialanalysis.ai/",
    "design-arena": "https://www.designarena.ai/",
    "openrouter": "https://openrouter.ai/rankings",
}
USAGE_COLUMNS = ["date", "model_permaslug", "total_tokens"]
_ORG_PREFIX = re.compile(r"^[^:]{1,40}:\s+")  # "Google: Gemini 4 Argon" -> "Gemini 4 Argon".


def citation(source: str, as_of: str) -> str:
    """Attribution line for one upstream source, as OpenRouter's docs require, with the data date."""
    return f"{CITATIONS[source]}, as of {as_of}. {CC_BY}"


def _payload(raw_dir: Path, name: str) -> dict:
    return json.loads((raw_dir / name).read_text(encoding="utf-8"))


def _as_of(meta: dict) -> str:
    """meta.as_of is the response time (ISO); the day is what the site shows and what keeps reruns byte-stable."""
    stamp = str(meta.get("as_of") or "")
    if not re.match(r"^\d{4}-\d{2}-\d{2}", stamp):
        raise ValueError(f"benchmarks response has no meta.as_of date: {stamp!r}")
    return stamp[:10]


def _rank_duplicates(items: list[dict]) -> list[dict]:
    """Copy items, adding `_dup_rank` (1, 2, ...) to Design Arena entries that share slug, name, arena and category,
    ordered by tournament count then Elo (descending). Unique entries get no rank, so their ids never change."""
    groups: dict[tuple, list[dict]] = {}
    out = [dict(it) for it in items]
    for it in out:
        if it.get("source") == "design-arena":
            k = (it["model_permaslug"], it.get("display_name"), it["arena"], it["category"])
            groups.setdefault(k, []).append(it)
    for same in (g for g in groups.values() if len(g) > 1):
        ordered = sorted(same, key=lambda x: (-((x.get("tournament_stats") or {}).get("total") or 0), -x["elo"]))
        for rank, it in enumerate(ordered, 1):
            it["_dup_rank"] = rank
    return out


def _plain_name(display: str) -> str:
    return strip_config_label(_ORG_PREFIX.sub("", display.strip()))


def _check_scales(items: list[dict]) -> None:
    """Fail closed on a scale change: AA indices are 0-100 (multilingual moved from 0-1 in Dec 2026, per the docs)."""
    for field in AA_INDICES:
        values = [float(it[field]) for it in items if it.get(field) is not None]
        if any(not 0 <= v <= 100 for v in values):
            raise ValueError(f"artificial-analysis {field}: value outside 0-100")
        if len(values) >= 5 and max(values) <= 1:
            raise ValueError(f"artificial-analysis {field}: looks like a 0-1 scale; check the docs before use")


@register
class OpenRouterAdapter(SourceAdapter):
    id = "openrouter"
    name = "OpenRouter Data API (Artificial Analysis, Design Arena, OpenRouter evals)"
    homepage = "https://openrouter.ai/rankings"
    data_url = f"{API}/benchmarks"
    terms_url = "https://openrouter.ai/docs/cookbook/administration/data-api"
    license = "CC-BY-4.0"
    # Site-wide line: the required OpenRouter citation, plus credit to the upstream evaluators whose scores it
    # relays (rows carry their own per-source CITATIONS line, which pages show next to the data).
    attribution = (
        "Source: OpenRouter (openrouter.ai/rankings), as of {as_of}; benchmark data by Artificial Analysis "
        "(artificialanalysis.ai), Design Arena (www.designarena.ai) and OpenRouter evals. " + CC_BY
    )
    tier = "A"
    cadence = "daily"
    default_run_by = "third_party"
    redistribute = True
    requires_env = ("OPENROUTER_API_KEY",)

    def fetch(self, raw_dir: Path, http: Http) -> None:
        auth = {"Authorization": f"Bearer {self.secrets['OPENROUTER_API_KEY']}"}  # Sent, never logged.
        for name, (url, keyed) in FILES.items():
            http.download(url, raw_dir / name, headers=auth if keyed else None)

    def parse(self, raw_dir: Path) -> pd.DataFrame:
        fetched_at = now_iso()
        payload = _payload(raw_dir, "benchmarks.json")
        as_of, items = _as_of(payload.get("meta") or {}), payload.get("data")
        if not isinstance(items, list) or not items:
            raise ValueError("benchmarks response has no data")
        _check_scales([it for it in items if it.get("source") == "artificial-analysis"])
        names = self._clean_names(items)
        rows, unmapped = [], {}
        for it in _rank_duplicates(items):
            source = it.get("source")
            if source not in CITATIONS:
                unmapped[str(source)] = "unknown upstream source; not shown until reviewed"
                continue
            slug, display = it["model_permaslug"], str(it.get("display_name") or "")
            base = {
                "raw_model": slug,
                "raw_org": slug.split("/")[0] if "/" in slug else None,
                "raw_display_name": names.get(slug) or _plain_name(display) or slug,
                "source_as_of": as_of,
                "attribution": citation(source, as_of),
                "source_url": PAGES[source],
            }
            rows += getattr(self, f"_{source.replace('-', '_')}")(it, base, display)
        self.notes = {"skipped": {"coding_index, agentic_index": "retired by Artificial Analysis (always null)"}}
        self.notes["unmapped"] = unmapped
        log.info("openrouter: %d score rows as of %s", len(rows), as_of)
        return finalize_rows(type(self), rows, fetched_at=fetched_at)

    @staticmethod
    def _clean_names(items: list[dict]) -> dict[str, str]:
        """Display name per slug for models no registry knows: OpenRouter's own eval name, else Design Arena's,
        else AA's (AA names carry configuration such as "(Max, Default Fallback)")."""
        out: dict[str, str] = {}
        for source in ("artificial-analysis", "design-arena", "openrouter"):  # Later sources overwrite earlier.
            for it in items:
                if it.get("source") == source and it.get("display_name"):
                    out[it["model_permaslug"]] = _plain_name(str(it["display_name"]))
        return out

    @staticmethod
    def _artificial_analysis(it: dict, base: dict, display: str) -> list[dict]:
        return [
            base
            | {
                "raw_benchmark": f"artificial-analysis/{field}",
                "value": float(it[field]),
                "unit": "score",
                "evaluator": "Artificial Analysis",
                "reasoning_effort": "unknown",  # Best across configurations: no single effort (docstring).
                "_row_key": f"aa|{base['raw_model']}|{field}",
                "extra": {"display_name": display, "note": "best across AA-evaluated configurations"},
            }
            for field in AA_INDICES
            if it.get(field) is not None
        ]

    @staticmethod
    def _design_arena(it: dict, base: dict, display: str) -> list[dict]:
        stats = it.get("tournament_stats") or {}
        key = f"da|{base['raw_model']}|{display}|{it['arena']}|{it['category']}"
        dup_safe = key + (f"#{it['_dup_rank']}" if it.get("_dup_rank") else "")  # Stable across days (docstring).
        return [
            base
            | {
                "raw_benchmark": f"design-arena/{it['arena']}/{it['category']}",
                "value": float(it["elo"]),
                "unit": "elo",
                "run_by": "maintainer",
                "evaluator": "Design Arena",
                "reasoning_effort": label_effort(display),
                "_row_key": dup_safe,
                "extra": {"display_name": display, "win_rate": it.get("win_rate"), "tournaments": stats.get("total")},
            }
        ]

    @staticmethod
    def _openrouter(it: dict, base: dict, display: str) -> list[dict]:
        score = it.get("primary_score") if it.get("primary_score") is not None else it.get("accuracy")
        if score is None:
            return []
        engine, surface = it.get("search_engine"), it.get("search_surface")
        run = it.get("run_config") or {}
        effort = str(run.get("reasoning_effort") or "").lower()
        return [
            base
            | {
                "raw_benchmark": f"openrouter/{it['benchmark_type']}",
                "value": float(score) * 100,  # Docs: 0-1, higher is better.
                "unit": "percent",
                "evaluator": "OpenRouter",
                "reasoning_effort": effort if effort in EFFORTS else "unknown",
                "tools": f"web search: {engine} ({surface})" if engine else None,
                "eval_date": str(it.get("last_run_timestamp") or "")[:10] or None,
                "_row_key": f"or|{base['raw_model']}|{it['benchmark_type']}|{engine}|{surface}",
                "extra": {
                    "display_name": display,
                    "metric": it.get("primary_metric") or "accuracy",
                    "accuracy_stddev_across_runs": it.get("accuracy_stddev"),
                    "avg_cost_per_task_usd": it.get("avg_cost_per_task"),
                    "tasks_across_runs": it.get("total_tasks"),
                    "max_agent_turns": run.get("max_agent_turns"),
                    "temperature": run.get("temperature"),
                },
            }
        ]

    def registry(self, raw_dir: Path) -> pd.DataFrame:
        """Public /models list as registry rows keyed by canonical_slug (what the benchmark rows use).

        Deployment variants (`:free`, `:tee`, `:batch`) share their base model's slug and are dropped when the base
        is listed; a variant-only model keeps its row with the "(free)"-style label removed from the name. `~`
        ids are rolling aliases ("latest") that point at other models, so they are skipped. `created` is the date
        a model was listed on OpenRouter, not its release date, so release_date stays empty. model_group stays empty
        too: this is a listing, not a curated grouping, so resolve.py first joins each row to a curated group by key.
        """
        models = _payload(raw_dir, "models.json").get("data") or []
        rows: dict[str, dict] = {}
        for m in sorted(models, key=lambda m: (":" in m["id"], m["id"])):  # Base ids first.
            mid, slug = m["id"], m.get("canonical_slug") or m["id"]
            if mid.startswith("~") or slug in rows:
                continue
            name = _ORG_PREFIX.sub("", str(m.get("name") or "").strip())
            if ":" in mid:  # "Muse Ember 1.1 (free)" for id meta/muse-ember-1.1:free.
                name = re.sub(rf"\s*\({re.escape(mid.split(':', 1)[1])}\)$", "", name, flags=re.I)
            rows[slug] = {
                "source_id": self.id,
                "raw_model": slug,
                "model_group": None,
                "display_name": name or slug,
                "organization": mid.split("/")[0],
                "release_date": None,
                "accessibility": "Open weights" if m.get("is_open_weight") else "API access",
            }
        return pd.DataFrame(list(rows.values()), columns=MODEL_COLUMNS)

    def usage(self, raw_dir: Path) -> pd.DataFrame:
        """Daily tokens per model (top 50 per day; the `other` bucket dropped), with the response date."""
        payload = _payload(raw_dir, "rankings_daily.json")
        df = pd.DataFrame(payload.get("data") or [], columns=USAGE_COLUMNS)
        df = df[df["model_permaslug"] != "other"].copy()
        df["total_tokens"] = df["total_tokens"].astype("int64")  # Sent as strings so 64-bit values survive JSON.
        return df.assign(as_of=_as_of(payload.get("meta") or {}))
