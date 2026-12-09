"""Golden set of hard model names (tests/golden/alias_cases.csv), checked against the real committed registry.

Global context:
    The plan's guard against wrong merges includes a hand-written set of about 60 hard names: dated snapshots
    that are different releases, minis and distills that must not merge with their parent, effort and budget
    suffixes that are configurations rather than models, provider prefixes, and undated names that must stay
    unresolved. Expected values were written from what each model is (release history, Epoch's registry
    groups), not copied from the resolver's output, so a failure means either a resolver bug or a wrong
    expectation, and must be investigated rather than re-snapshotted.

Local explanation:
    `resolve` rows run through resolve.resolve() as names from a source with no registry of its own, so they
    exercise the exact-key and base-key paths against data/registry/epoch_models.csv. Expected model id
    AMBIGUOUS = reported as unresolved; NEW = minted as a model of its own. `parse` rows check
    naming.parse_model_name field by field; "-" means the field must be None.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from llmbench.catalog import load_registries
from llmbench.naming import parse_model_name
from llmbench.resolve import Aliases, load_org_map, resolve

ROOT = Path(__file__).resolve().parents[1]
CASES = pd.read_csv(ROOT / "tests" / "golden" / "alias_cases.csv", dtype=str, keep_default_na=False)
RESOLVE = CASES[CASES.kind == "resolve"]
PARSE = CASES[CASES.kind == "parse"]


@pytest.fixture(scope="module")
def resolution():
    """Resolve every golden name at once, each as its own source without a registry: cases are independent name
    checks, while names listed side by side by one source are tested in test_resolve (dated siblings)."""
    scores = pd.DataFrame(
        {
            "source_id": [f"golden-{i}" for i in range(len(RESOLVE))],
            "raw_model": RESOLVE.raw.tolist(),
            "raw_model_group": None,
            "raw_org": None,
            "raw_display_name": None,
            "raw_release_date": None,
        }
    )
    return resolve(
        scores,
        load_registries(ROOT / "data" / "registry", kind="models"),
        load_org_map(ROOT / "config" / "orgs.yaml"),
        Aliases.load(ROOT / "config" / "model_aliases.yaml"),
    )


def test_golden_set_size():
    assert len(CASES) >= 60  # Plan: about 60 hard name cases.


@pytest.mark.parametrize("case", RESOLVE.to_dict("records"), ids=RESOLVE.raw.tolist())
def test_golden_resolution(resolution, case):
    table = resolution.table.set_index("raw_model")
    unresolved = resolution.unresolved.set_index("raw_model")
    raw, want = case["raw"], case["expect_model_id"]
    if want == "AMBIGUOUS":
        assert raw in unresolved.index and unresolved.loc[raw, "reason"] == "ambiguous", case["why"]
    elif want == "NEW":
        assert table.loc[raw, "method"] == "new", case["why"]
    else:
        assert raw in table.index, f"{raw} unresolved: {case['why']}"
        assert table.loc[raw, "model_id"] == want, case["why"]


@pytest.mark.parametrize("case", PARSE.to_dict("records"), ids=PARSE.raw.tolist())
def test_golden_parse(case):
    p = parse_model_name(case["raw"])
    for field in ("key", "snapshot", "effort", "budget", "provider"):
        want = case[f"expect_{field}"]
        if want == "":
            continue  # Not asserted for this case.
        got = getattr(p, field)
        expected = None if want == "-" else (int(want) if field == "budget" else want)
        assert got == expected, f"{field}: {case['why']}"
