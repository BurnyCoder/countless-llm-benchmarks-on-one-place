"""Rebuild the trimmed OpenRouter Data API fixture from a full download (run by hand; output is committed).

Usage: uv run python tests/fixtures/openrouter/make_fixture.py <raw dir>
(the raw dir holds benchmarks.json, rankings_daily.json and models.json as fetch() saves them).
Keeps real items only: a few per benchmark source, the cases the adapter must handle (two Design Arena entries for one
slug, a search eval with engine and surface, an AA name with configuration), a variant-only model, a `~` alias, and
three days of usage including the `other` bucket. Prices and descriptions are dropped to keep the files small.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

SLUGS = {
    "anthropic/claude-fable-5.2-20261109",
    "meta/muse-spark-1.3-20260902",
    "google/gemini-4-argon-20261013",
    "anthropic/claude-opus-5",
    "anthropic/claude-3-7-sonnet-20250219",
}


def load(src: Path, name: str) -> dict:
    return json.loads((src / name).read_text(encoding="utf-8"))


def dump(dst: Path, name: str, obj: dict) -> None:
    (dst / name).write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def main(src: Path, dst: Path) -> None:
    b = load(src, "benchmarks.json")
    items = [it for it in b["data"] if it["model_permaslug"] in SLUGS]
    items = [it for it in items if it["source"] != "design-arena" or it["category"] in {"website", "gamedev"}]
    dump(dst, "benchmarks.json", {"data": items, "meta": b["meta"]})
    r = load(src, "rankings_daily.json")
    days = sorted({x["date"] for x in r["data"]})[-3:]
    keep = [
        x for x in r["data"] if x["date"] in days and (x["model_permaslug"] in SLUGS or x["model_permaslug"] == "other")
    ]
    dump(dst, "rankings_daily.json", {"data": keep, "meta": r["meta"]})
    m = load(src, "models.json")
    ids = {
        "google/gemini-4-argon",
        "google/gemini-4-neon",
        "google/gemini-4-neon:batch",
        "meta/muse-ember-1.1:free",
        "~recursive/flint-latest:free",
        "anthropic/claude-fable-5.2",
    }
    fields = ("id", "canonical_slug", "hugging_face_id", "is_open_weight", "name", "created")
    dump(dst, "models.json", {"data": [{k: x.get(k) for k in fields} for x in m["data"] if x["id"] in ids]})


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(__file__).parent)
