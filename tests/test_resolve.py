"""Entity resolution: registry first, exact keys next, collisions unresolved, never fuzzy."""

from __future__ import annotations

import inspect

import pandas as pd
import pytest

import llmbench.resolve as resolve_mod
from llmbench.resolve import Aliases, org_slug, resolve
from llmbench.schema import MODEL_COLUMNS

ORGS = {"openai": "openai", "google deepmind": "google", "google": "google", "meta ai": "meta"}


def reg(*rows):
    return pd.DataFrame(
        [{c: r.get(c, "") for c in MODEL_COLUMNS} | {"source_id": r.get("source_id", "epoch")} for r in rows]
    )[MODEL_COLUMNS]


def scores(*rows):
    base = {"source_id": "epoch", "raw_model_group": None, "raw_org": None, "raw_display_name": None}
    return pd.DataFrame([base | r for r in rows])


REG = reg(
    {
        "raw_model": "gpt-5-2025-08-07_high",
        "model_group": "GPT-5",
        "organization": "OpenAI",
        "release_date": "2025-08-07",
        "accessibility": "API access",
    },
    {
        "raw_model": "gpt-5-2025-08-07_low",
        "model_group": "GPT-5",
        "organization": "OpenAI",
        "release_date": "2025-08-07",
    },
    {
        "raw_model": "robin-alpha-next-2025-11-24_xhigh",
        "model_group": "GPT-5.2",
        "organization": "OpenAI",
        "release_date": "2025-12-11",
    },  # Pre-release codename: only the registry knows it.
    {
        "raw_model": "Llama-2-70b",
        "model_group": "Llama 2-70B",
        "organization": "Meta AI",
        "accessibility": "Open weights (restricted use)",
    },
    {"raw_model": "gpt-4-turbo", "model_group": "GPT-4 Turbo (Nov 2023)", "organization": "OpenAI"},
    {"raw_model": "gpt-4-turbo-2024-04-09", "model_group": "GPT-4 Turbo (Apr 2024)", "organization": "OpenAI"},
)


def test_org_slug():
    assert org_slug("Google DeepMind,Google", ORGS) == "google"  # First listed organisation is the developer.
    assert org_slug("Some New Lab", ORGS) == "some-new-lab" and org_slug(None, ORGS) == "unknown"


def test_registry_rows_resolve_to_group_ids():
    r = resolve(
        scores({"raw_model": "gpt-5-2025-08-07_high"}, {"raw_model": "robin-alpha-next-2025-11-24_xhigh"}),
        REG,
        ORGS,
        Aliases(),
    )
    t = r.table.set_index("raw_model")
    assert t.loc["gpt-5-2025-08-07_high", "model_id"] == "openai/gpt-5"
    assert t.loc["robin-alpha-next-2025-11-24_xhigh", "model_id"] == "openai/gpt-5-2"
    assert set(t.method) == {"registry"}
    m = r.models.set_index("model_id")
    assert m.loc["openai/gpt-5", "name"] == "GPT-5" and m.loc["openai/gpt-5", "release_date"] == "2025-08-07"


def test_group_name_rows_resolve_eci_style():
    r = resolve(scores({"raw_model": "Llama 2-70B", "raw_model_group": "Llama 2-70B"}), REG, ORGS, Aliases())
    assert (
        r.table.iloc[0].model_id == "meta/llama-2-70b"
        and r.models.set_index("model_id").loc["meta/llama-2-70b", "open_weights"]
    )


def test_exact_key_then_base_key():
    r = resolve(scores({"raw_model": "Llama-2-70b-hf", "source_id": "other"}), REG, ORGS, Aliases())
    assert (r.table.iloc[0].model_id, r.table.iloc[0].method) == ("meta/llama-2-70b", "key")


def test_ambiguous_base_key_is_unresolved_not_guessed():
    # "gpt-4-turbo-0125" strips to base key gpt-4-turbo... only one group has that exact key, but a dated
    # snapshot that matches no exact key and whose base key spans two groups must not be assigned.
    r = resolve(scores({"raw_model": "gpt-4-turbo-2024-01-25", "source_id": "other"}), REG, ORGS, Aliases())
    assert r.table.empty and r.unresolved.iloc[0].reason == "ambiguous"
    assert set(r.unresolved.iloc[0].candidates.split("|")) == {
        "openai/gpt-4-turbo-nov-2023",
        "openai/gpt-4-turbo-apr-2024",
    }


def test_unknown_name_becomes_new_model_with_its_org():
    r = resolve(scores({"raw_model": "Chat-UniVi-7B-v1.5", "raw_org": "PKU"}), REG, ORGS, Aliases())
    assert (r.table.iloc[0].model_id, r.table.iloc[0].method) == ("pku/chat-univi-7b-v1-5", "new")


def test_aliases_and_ignore():
    al = Aliases(sources={"other": {"GPT5 (high)": "openai/gpt-5"}}, ignore={"other": {"junk-model"}})
    r = resolve(
        scores({"raw_model": "GPT5 (high)", "source_id": "other"}, {"raw_model": "junk-model", "source_id": "other"}),
        REG,
        ORGS,
        al,
    )
    assert r.table.iloc[0].model_id == "openai/gpt-5" and r.table.iloc[0].method == "alias"
    assert r.unresolved.iloc[0].reason == "ignored"


def test_no_fuzzy_matching_code_path():
    src = inspect.getsource(resolve_mod)
    assert "rapidfuzz" not in src and "difflib" not in src  # Plan: fuzzy only in aliases-suggest, never here.


def test_alias_to_unknown_id_fails_before_any_output():
    al = Aliases(sources={"other": {"GPT5 (high)": "openai/gpt-5-typo"}})
    with pytest.raises(ValueError, match="gpt-5-typo"):
        resolve(scores({"raw_model": "GPT5 (high)", "source_id": "other"}), REG, ORGS, al)
