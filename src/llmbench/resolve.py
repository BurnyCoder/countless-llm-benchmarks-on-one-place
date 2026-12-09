"""Entity resolution: map every (source, raw model name) to one canonical model id, or leave it unresolved.

Global context:
    Merging scores across sources needs one id per model. Wrong merges are worse than missed ones (a
    wrong merge silently mixes two models' scores), so this module only ever matches exactly and
    reports what it cannot place (plan "Entity resolution"; modelgrep-style id matching).

Local explanation, in lookup order for each distinct (source_id, raw_model):
    1. Reviewed alias in config/model_aliases.yaml (source-scoped first, then global); `ignore` drops it.
    2. The source's own model registry (Epoch maps model versions, including pre-release codenames
       such as `robin-alpha-next-2025-11-24` -> "GPT-5.2", to curated model groups).
    3. The row's own model-group name (Epoch's ECI rows are keyed by group).
    4. Exact key with snapshot, then base key without snapshot (naming.parse_model_name); a key that
       points to more than one canonical model is *ambiguous* and stays unresolved. A base-key match must not
       contradict a date: "Qwen-Max (0919)" never lands on Qwen2.5-Max, whose known version is 2025-01-25.
    5. Otherwise the name is a model no registry knows: a new id from its own organisation and exact key (snapshot
       kept, so two dated releases never share an id).
    6. Within one source, names that differ only by snapshot are different releases. If they reached one model,
       the ones whose date does not fit that model's known versions move to ids of their own, or stay unresolved
       ("dated-sibling") when no distinct id is possible (LMArena's undated "Command R+" next to "(08-2024)").
    Canonical models are registry groups: Epoch groups separate materially different snapshots
    ("GPT-4 Turbo (Nov 2023)" vs "(Apr 2024)"), so the snapshot is part of model identity there.
    Ids are `org/name-key`, with org slugs from config/orgs.yaml (OpenRouter-style prefixes).
"""

from __future__ import annotations

import logging
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import yaml

from llmbench.catalog import slugify
from llmbench.naming import name_key, parse_model_name, snapshots_compatible, strip_group_effort, strip_provider

log = logging.getLogger(__name__)

TABLE_COLUMNS = ["source_id", "raw_model", "model_id", "method"]
UNRESOLVED_COLUMNS = ["source_id", "raw_model", "reason", "candidates", "n_rows"]
MODEL_TABLE_COLUMNS = ["model_id", "name", "org", "org_name", "release_date", "open_weights", "known_names"]


@dataclass
class Aliases:
    """Reviewed aliases (config/model_aliases.yaml)."""

    sources: dict[str, dict[str, str]] = field(default_factory=dict)
    global_: dict[str, str] = field(default_factory=dict)
    ignore: dict[str, set[str]] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> Aliases:
        data = (yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else None) or {}
        return cls(
            sources={s: dict(m or {}) for s, m in (data.get("sources") or {}).items()},
            global_=dict(data.get("global") or {}),
            ignore={s: set(v or []) for s, v in (data.get("ignore") or {}).items()},
        )

    def lookup(self, source_id: str, raw: str) -> str | None:
        return self.sources.get(source_id, {}).get(raw) or self.global_.get(raw)


@dataclass
class Resolution:
    table: pd.DataFrame  # TABLE_COLUMNS: one row per resolved (source_id, raw_model).
    models: pd.DataFrame  # MODEL_TABLE_COLUMNS: canonical models referenced by `table`.
    unresolved: pd.DataFrame  # UNRESOLVED_COLUMNS: ambiguous or ignored names (never in the matrix).
    registry_ids: dict[tuple[str, str], str] = field(default_factory=dict)  # (source, registry id) -> model id.


def load_org_map(path: Path) -> dict[str, str]:
    """config/orgs.yaml -> {lowercased source spelling: canonical slug}."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return {name.lower(): slug for slug, names in (data or {}).items() for name in [slug, *names]}


def org_slug(raw: object, org_map: dict[str, str]) -> str:
    """Canonical org slug from a raw organisation string; the first listed organisation is the developer."""
    first = str(raw).split(",")[0].strip() if isinstance(raw, str) and raw.strip() else ""
    return org_map.get(first.lower(), slugify(first)) if first else "unknown"


def _exact_key(raw: str) -> str:
    """Key including the snapshot (provider, effort and budget removed)."""
    p = parse_model_name(raw)
    return f"{p.key}-{name_key(p.snapshot)}" if p.snapshot else p.key


def _text(v: object) -> str:
    return v.strip() if isinstance(v, str) else ""


def _snaps(r: dict) -> set[str]:
    """Snapshot tokens a registry row states, in its version id, group name or display name."""
    names = (r.get("raw_model"), r.get("model_group"), r.get("display_name"))
    return {s for n in names if (t := _text(n)) and (s := parse_model_name(t).snapshot)}


def _split_dated_siblings(
    table: list[dict],
    unresolved: list[dict],
    models: _Models,
    counts: pd.Series,
    first: pd.DataFrame,
    benches: pd.Series,
) -> list[dict]:
    """Step 6 of the module docstring. Only key matches move; aliases and registries are curated decisions.

    Siblings are names on one model that one source lists in the same benchmark ("Claude Opus 4 (Search)" in the
    search arena and "Claude Opus 4 (20250514)" in the text arena are one model in two settings, not siblings).
    Which names stay: those whose date fits the model's known versions; an undated name stays only if no dated
    sibling fits (it is then the name the registry itself uses). The others go to `org/<exact key>`: a new model, or
    the model already holding that dated id (another spelling of the same release). An undated name, or an id that
    is the curated model itself or a private listing, goes to unresolved instead (review M4 #1: 12 LMArena cells
    had pooled different releases)."""
    by_model: defaultdict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in table:
        by_model[(r["source_id"], r["model_id"])].append(r)
    out = []
    for (sid, mid), rows in by_model.items():
        snap = {r["raw_model"]: parse_model_name(r["raw_model"]).snapshot for r in rows}
        known = models.records[mid]["snaps"]
        moving = set()
        for bench in set().union(*(benches[(sid, r["raw_model"])] for r in rows)):
            here = {raw: s for raw, s in snap.items() if bench in benches[(sid, raw)]}
            if len({name_key(s) if s else "" for s in here.values()}) < 2:
                continue
            fit = {raw for raw, s in here.items() if s and any(snapshots_compatible(s, k) for k in known)}
            moving |= {raw for raw, s in here.items() if raw not in fit and (s or fit)}
        for r in rows:
            raw, s = r["raw_model"], snap[r["raw_model"]]
            if r["method"] != "key" or raw not in moving:
                out.append(r)
                continue
            new = f"{models.records[mid]['org']}/{_exact_key(raw)}"
            taken = models.records.get(new)
            if taken is not None and (not s or new == mid or taken["private"]):
                unresolved.append(
                    {"source_id": sid, "raw_model": raw, "reason": "dated-sibling", "candidates": mid,
                     "n_rows": int(counts[(sid, raw)])}
                )  # fmt: skip
                continue
            row = first.loc[(sid, raw)]
            rec = models.records[models.add(new, _text(row.get("raw_display_name")) or raw, *_org_of(models, mid))]
            rec["names"].add(raw)
            rec["snaps"] |= {s}
            log.info("resolve: %s %r is a different release than %s -> %s", sid, raw, mid, new)
            out.append(r | {"model_id": new, "method": "key" if taken is not None else "new"})
    return out


def _org_of(models: _Models, mid: str) -> tuple[str, str]:
    return models.records[mid]["org"], models.records[mid]["org_name"]


class _Models:
    """Canonical models built from registry groups, plus exact/base key indices."""

    def __init__(self, registry: pd.DataFrame, org_map: dict[str, str], org_hints: dict[tuple[str, str], str]) -> None:
        self.org_map = org_map
        self.records: dict[str, dict] = {}
        self.by_registry: dict[tuple[str, str], str] = {}
        self.exact: defaultdict[str, set[str]] = defaultdict(set)
        self.base: defaultdict[str, set[str]] = defaultdict(set)
        rows = registry.to_dict("records")
        # Curated groups first (Epoch). Listing rows without a group (OpenRouter /models) then join a group whose
        # exact key (snapshot included) equals the listed slug's or display name's; only a listing that matches no
        # group, or several, becomes a model of its own. Without this, "openai/gpt-4o-2024-05-13" minted a twin of
        # "GPT-4o (May 2024)". Base keys are not used here: "mistralai/ministral-3b-2512" (Ministral 3 3B) shares
        # its base key with the 2024 "Ministral 3B" (review of the first M4 build, 2026-12-09).
        listed = [r for r in rows if not _text(r.get("model_group"))]
        listing_org = {k: _text(r.get("organization")) for r in listed for k in self._listing_keys(r)}
        self._add_groups([r for r in rows if _text(r.get("model_group"))], org_hints, listing_org)
        # A listing whose name fits several curated models (OpenRouter's undated "openai/gpt-4o" vs three dated
        # GPT-4o releases) still gets a model, for its own source's rows, but stays out of the key indices: other
        # sources' bare "gpt-4o" must stay ambiguous, never silently pooled (golden case "gpt-4o"). Decisions are
        # taken against the curated indices only, before any join, so they never depend on row order.
        keys = {id(r): self._listing_keys(r) for r in listed}
        hits = {id(r): {mid for k in keys[id(r)] for mid in self.exact.get(k, set())} for r in listed}
        for r in listed:  # No exact key: a curated group whose known version has the same date is the same release.
            if not hits[id(r)]:
                names = (r["raw_model"], _text(r.get("display_name")))
                hits[id(r)] = {mid for n in names if n and (mid := self.dated_match(n))}
        fuzzy = {id(r): any(len(self.by_key(k)[1]) > 1 for k in keys[id(r)]) for r in listed}
        own, private = [], []
        for r in listed:
            if len(hits[id(r)]) == 1:
                self._join(r, next(iter(hits[id(r)])))
            elif hits[id(r)] or fuzzy[id(r)]:
                private.append(r)
            else:
                own.append(r)
        self._add_groups(own, org_hints, {}, listing=True)
        self._add_groups(private, org_hints, {}, index=False, listing=True)

    @staticmethod
    def _listing_keys(r: dict) -> set[str]:
        """Exact keys a listing row is known by: its slug's and its display name's (snapshot kept, provider dropped)."""
        return {k for k in (_exact_key(r["raw_model"]), _exact_key(_text(r.get("display_name")))) if k}

    def _join(self, r: dict, mid: str) -> None:
        """Map a listing row to an existing model: its name becomes a known name, its exact key an index entry."""
        rec = self.records[mid]
        rec["names"].add(r["raw_model"])  # No snapshot recorded: a listing slug's date is when it was listed.
        if _text(r.get("accessibility")).lower().startswith("open weights"):
            rec["open"] = True
        self.by_registry[(r["source_id"], r["raw_model"])] = mid
        self.exact[_exact_key(r["raw_model"])].add(mid)

    def _add_groups(
        self,
        rows: list[dict],
        org_hints: dict[tuple[str, str], str],
        listing_org: dict[str, str],
        index: bool = True,
        listing: bool = False,
    ) -> None:
        """One model per registry group (a row without a group is its own model, keyed by its display name).

        index=False: reachable only through (source, registry id), never by another source's name key.
        listing=True: rows of a listing (no curated groups). The id keeps the display name's snapshot ("Command R
        (08-2024)" is cohere/command-r-08-2024, not the undated March 2024 Command R), and only that snapshot is a
        known version: a dated slug like qwen/qwen3.7-max-20260520 states when OpenRouter listed it, not the
        vendor's snapshot (2026-05-17). An id that is already taken goes to the slug's exact key instead, so a
        listing never lands on an existing model through an id collision.

        Organisation: the registry's, else the source's score rows', else that of a listing row with the same exact
        key (Epoch lists "chutes/Qwen3-Next-80B-A3B-Instruct" without one; OpenRouter says qwen)."""
        group_of = {id(r): _text(r.get("model_group")) or _text(r.get("display_name")) or r["raw_model"] for r in rows}
        # Group keys drop only a provider prefix (Epoch writes groups like "chutes/GLM-4.5-FP8"); snapshots stay,
        # since they separate distinct groups ("Kimi K2 (Jul 2025)" vs "(Sep 2025)").
        key_of = {
            id(r): _exact_key(group_of[id(r)])
            if listing
            else name_key(strip_group_effort(strip_provider(_text(r.get("model_group")))[1]))
            or parse_model_name(group_of[id(r)]).key
            for r in rows
        }
        orgs: defaultdict[str, Counter] = defaultdict(Counter)  # Majority org per group (rows may disagree).
        names: defaultdict[str, Counter] = defaultdict(Counter)
        for r in rows:  # Registry organisation first; the source's score rows break ties or fill gaps.
            raw_org = (
                _text(r.get("organization"))
                or org_hints.get((r["source_id"], r["raw_model"]), "")
                or listing_org.get(_exact_key(r["raw_model"]), "")
                or listing_org.get(key_of[id(r)], "")
            )
            if (slug := org_slug(raw_org, self.org_map)) != "unknown":
                orgs[key_of[id(r)]][slug] += 1
                names[slug][raw_org.split(",")[0].strip()] += 1
        for r in rows:
            group, key = group_of[id(r)], key_of[id(r)]
            org = orgs[key].most_common(1)[0][0] if orgs[key] else "unknown"
            org_name = names[org].most_common(1)[0][0] if names[org] else ""
            mid = f"{org}/{key}"
            if listing and mid in self.records:
                mid = f"{org}/{_exact_key(r['raw_model'])}"
            mid = self.add(mid, group, org, org_name)
            rec = self.records[mid]
            rec["snaps"] |= _snaps({"display_name": r.get("display_name")} if listing else r)  # See docstring.
            rec["private"] = rec["private"] or not index
            rec["dates"].add(_text(r.get("release_date")))
            if access := _text(r.get("accessibility")).lower():  # Missing says nothing: open stays None (unknown).
                rec["open"] = bool(rec["open"]) or access.startswith("open weights")
            rec["names"].add(r["raw_model"])
            self.by_registry[(r["source_id"], r["raw_model"])] = mid
            if not index:
                continue
            self.exact[key].add(mid)
            self.exact[_exact_key(r["raw_model"])].add(mid)
            # Group keys go in the base index too, so a dated name whose base key equals a group key is matched
            # (or flagged ambiguous) here rather than minting a "new" id that coincides with that group's id.
            self.base[key].add(mid)
            self.base[parse_model_name(group).key].add(mid)
            self.base[parse_model_name(r["raw_model"]).key].add(mid)

    def add(self, mid: str, name: str, org: str, org_name: str) -> str:
        self.records.setdefault(
            mid,
            {
                "name": name,
                "org": org,
                "org_name": org_name,
                "dates": set(),
                "open": None,
                "names": set(),
                "snaps": set(),  # Snapshot tokens of the versions this model is known by ("2025-01-25").
                "private": False,  # True: reachable only through its own source's registry id.
            },
        )
        return mid

    def fits(self, mid: str, snapshot: str | None) -> bool:
        """A dated name may join a model whose known versions are undated or carry a compatible date."""
        known = self.records[mid]["snaps"]
        return not snapshot or not known or any(snapshots_compatible(snapshot, k) for k in known)

    @staticmethod
    def _unique(ids: set[str]) -> tuple[str | None, set[str]]:
        return (next(iter(ids)), ids) if len(ids) == 1 else (None, ids)

    def dated_match(self, raw: str) -> str | None:
        """The one model with this base key whose known versions include a date fitting the name's own date (positive
        evidence only: "cohere/command-r-plus-08-2024" -> Epoch's "Command R+" = c4ai-command-r-plus-08-2024)."""
        p = parse_model_name(raw)
        if not p.snapshot:
            return None
        fit = {m for m in self.base.get(p.key, set()) if self.records[m]["snaps"] and self.fits(m, p.snapshot)}
        return next(iter(fit)) if len(fit) == 1 else None

    def by_key(self, raw: str) -> tuple[str | None, set[str]]:
        """Exact key first, then base key among models whose versions fit the name's date; (id, candidates) with
        id None when absent or ambiguous."""
        if ids := self.exact.get(_exact_key(raw)):
            return self._unique(ids)
        p = parse_model_name(raw)
        cands = self.base.get(p.key, set())
        if not p.snapshot or not cands:
            return self._unique(cands) if cands else (None, set())
        dated = {mid for mid in cands if self.records[mid]["snaps"]}
        if fit := {mid for mid in dated if self.fits(mid, p.snapshot)}:  # Positive date evidence decides.
            return self._unique(fit)
        if not dated:  # No candidate states a date: nothing to check against.
            return self._unique(cands)
        if dated == cands:  # Every candidate's known versions contradict the date: a different release.
            return None, set()
        return None, set(cands)  # Some contradict, others are silent: do not guess between them.

    def frame(self, used: set[str]) -> pd.DataFrame:
        rows = [
            {
                "model_id": mid,
                "name": r["name"],
                "org": r["org"],
                "org_name": r["org_name"] or None,
                "release_date": min((d for d in r["dates"] if d), default=None),
                "open_weights": r["open"],
                "known_names": "|".join(sorted(r["names"])),
            }
            for mid, r in sorted(self.records.items())
            if mid in used
        ]
        return pd.DataFrame(rows, columns=MODEL_TABLE_COLUMNS)


def resolve(scores: pd.DataFrame, registry: pd.DataFrame, org_map: dict[str, str], aliases: Aliases) -> Resolution:
    """Resolve each distinct (source_id, raw_model) in `scores` (see module docstring for the order)."""
    first = scores.drop_duplicates(["source_id", "raw_model"]).set_index(["source_id", "raw_model"])
    hints = {k: o for k, o in first["raw_org"].items() if isinstance(o, str) and o.strip()}
    models = _Models(registry, org_map, hints)
    counts = scores.groupby(["source_id", "raw_model"], sort=True).size()
    table, unresolved = [], []
    for (sid, raw), n in counts.items():
        row = first.loc[(sid, raw)]
        if raw in aliases.ignore.get(sid, set()):
            unresolved.append(
                {"source_id": sid, "raw_model": raw, "reason": "ignored", "candidates": None, "n_rows": n}
            )
            continue
        mid, method, candidates = aliases.lookup(sid, raw), "alias", set()
        if mid is None and (mid := models.by_registry.get((sid, raw))):
            method = "registry"
        if mid is None and (group := _text(row.get("raw_model_group"))):
            mid, candidates = models._unique(models.exact.get(name_key(group), set()))
            method = "group"
        if mid is None and not candidates:
            mid, candidates = models.by_key(raw)
            method = "key"
        if mid is None and len(candidates) > 1:
            unresolved.append(
                {
                    "source_id": sid,
                    "raw_model": raw,
                    "reason": "ambiguous",
                    "candidates": "|".join(sorted(candidates)),
                    "n_rows": n,
                }
            )
            continue
        if mid is None:  # Unknown everywhere: a model of its own, named after itself (snapshot kept).
            org = org_slug(row.get("raw_org"), org_map)
            new = f"{org}/{_exact_key(raw)}"
            if models.records.get(new, {}).get("private"):  # A listing-only model's id is never claimed by a name.
                unresolved.append(
                    {"source_id": sid, "raw_model": raw, "reason": "ambiguous", "candidates": new, "n_rows": n}
                )
                continue
            name = _text(row.get("raw_display_name")) or raw
            mid, method = models.add(new, name, org, _text(row.get("raw_org"))), "new"
            models.records[mid]["names"].add(raw)
            models.records[mid]["dates"].add(_text(row.get("raw_release_date")))
            models.records[mid]["snaps"] |= _snaps({"raw_model": raw})
        table.append({"source_id": sid, "raw_model": raw, "model_id": mid, "method": method})
    dangling = sorted({r["model_id"] for r in table if r["method"] == "alias" and r["model_id"] not in models.records})
    if dangling:  # Fail before any output is written; a typo in model_aliases.yaml must not mint a model.
        raise ValueError(f"config/model_aliases.yaml points to unknown model id(s): {', '.join(dangling)}")
    with_bench = scores.assign(raw_benchmark=scores.get("raw_benchmark", ""))  # No column: one benchmark.
    benches = with_bench.groupby(["source_id", "raw_model"])["raw_benchmark"].agg(set)
    table = _split_dated_siblings(table, unresolved, models, counts, first, benches)
    t = pd.DataFrame(table, columns=TABLE_COLUMNS)
    u = pd.DataFrame(unresolved, columns=UNRESOLVED_COLUMNS)
    log.info(
        "resolve: %d names -> %d models; methods %s; %d unresolved",
        len(t),
        t.model_id.nunique(),
        dict(Counter(t.method)),
        len(u),
    )
    return Resolution(t, models.frame(set(t.model_id)), u, dict(models.by_registry))
