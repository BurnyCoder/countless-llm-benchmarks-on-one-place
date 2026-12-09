"""Rebuild the trimmed LMArena fixture from a full download (run by hand; output is committed).

Usage: uv run python tests/fixtures/lmarena/make_fixture.py <raw dir with <subset>/latest-00000-of-00001.parquet>
Keeps, per subset, the top 3 overall rows, the names that exercise configuration parsing, and one row of another
category (which the adapter must drop). Real rows only; source: huggingface.co/datasets/lmarena-ai/leaderboard-dataset.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

SUBSETS = ["text_style_control", "vision_style_control", "webdev", "search", "document", "agent"]
HARD = {"Claude Opus 4.5 (High, 32K, 20251101)", "Grok 4.20 Beta (Reasoning, 0309)", "GPT-5.2 Chat (20260210)"}
FILE = "latest-00000-of-00001.parquet"


def main(src: Path, dst: Path) -> None:
    for subset in SUBSETS:
        df = pd.read_parquet(src / subset / FILE)
        overall = df[df["category"] == "overall"].sort_values("rank")
        keep = pd.concat(
            [overall.head(3), overall[overall["model_name"].isin(HARD)], df[df["category"] != "overall"].head(1)]
        )
        (dst / subset).mkdir(parents=True, exist_ok=True)
        keep.drop_duplicates().to_parquet(dst / subset / FILE, index=False)
    (dst / "dataset_info.json").write_text(
        json.dumps({"id": "lmarena-ai/leaderboard-dataset", "sha": "fixture"}), "utf-8"
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(__file__).parent)
