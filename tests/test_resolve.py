"""Entity resolution: registry first, exact keys next, collisions unresolved, never fuzzy."""

from __future__ import annotations

from pathlib import Path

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
    # A dated name whose base key spans two groups: a group whose known versions fit the date decides; when no
    # group states a fitting date and one is silent, nothing is guessed.
    fit = resolve(scores({"raw_model": "gpt-4-turbo-0409", "source_id": "o"}), REG, ORGS, Aliases()).table
    r = resolve(scores({"raw_model": "gpt-4-turbo-2024-01-25", "source_id": "other"}), REG, ORGS, Aliases())
    assert fit.iloc[0].model_id == "openai/gpt-4-turbo-apr-2024"  # "0409" fits 2024-04-09 only.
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


FUZZY = ("rapidfuzz", "difflib", "thefuzz", "fuzzywuzzy", "jellyfish", "levenshtein", "get_close_matches")


@pytest.mark.parametrize("path", sorted(Path(resolve_mod.__file__).parent.rglob("*.py")), ids=lambda p: p.name)
def test_no_fuzzy_matching_code_path(path):
    # Plan: fuzzy matching may only *suggest* aliases for human review (a future aliases-suggest module), never merge.
    if path.stem == "aliases_suggest":
        return
    text = path.read_text(encoding="utf-8").lower()
    assert not [f for f in FUZZY if f in text], path


def test_near_miss_names_never_merge():
    # One token apart is a different model: exact keys only, so none of these may resolve to another's id.
    registry = reg(
        {"raw_model": "gpt-4o-2024-05-13", "model_group": "GPT-4o", "organization": "OpenAI"},
        {"raw_model": "claude-opus-4-5", "model_group": "Claude Opus 4.5", "organization": "Anthropic"},
        {"raw_model": "llama-3-1-8b", "model_group": "Llama 3.1 8B", "organization": "Meta AI"},
    )
    s = scores(
        {"source_id": "x", "raw_model": "GPT-4", "raw_org": "OpenAI"},
        {"source_id": "x", "raw_model": "Claude Opus 4.6", "raw_org": "Anthropic"},
        {"source_id": "x", "raw_model": "Llama 3.1 70B", "raw_org": "Meta AI"},
        {"source_id": "x", "raw_model": "gpt4o", "raw_org": "OpenAI"},  # Separator missing: still not the same key.
    )
    t = resolve(s, registry, ORGS, Aliases()).table
    assert set(t.method) == {"new"} and not set(t.model_id) & {"openai/gpt-4o", "anthropic/claude-opus-4-5"}


def test_alias_to_unknown_id_fails_before_any_output():
    al = Aliases(sources={"other": {"GPT5 (high)": "openai/gpt-5-typo"}})
    with pytest.raises(ValueError, match="gpt-5-typo"):
        resolve(scores({"raw_model": "GPT5 (high)", "source_id": "other"}), REG, ORGS, al)


def test_listing_rows_join_curated_groups_by_exact_identifier():
    # M4: OpenRouter's /models is a listing (no curated groups). A listed slug whose key equals a version that a
    # curated registry already groups must join that group, not mint a second id for the same model (seen live:
    # "openai/gpt-4o-2024-05-13" next to Epoch's "GPT-4o (May 2024)").
    registry = pd.concat(
        [
            reg(
                {"raw_model": "gpt-4o-2024-05-13", "model_group": "GPT-4o (May 2024)", "organization": "OpenAI"},
                {"raw_model": "gpt-4o-2024-08-06", "model_group": "GPT-4o (Aug 2024)", "organization": "OpenAI"},
            ),
            reg(
                {"source_id": "openrouter", "raw_model": "openai/gpt-4o-2024-05-13",
                 "display_name": "GPT-4o (2024-05-13)", "organization": "openai", "model_group": None},
                {"source_id": "openrouter", "raw_model": "openai/gpt-4o", "display_name": "GPT-4o",
                 "organization": "openai", "model_group": None},  # Base key matches two groups: its own model.
                {"source_id": "openrouter", "raw_model": "openai/gpt-9-20270101", "display_name": "GPT-9",
                 "organization": "openai", "model_group": None},  # Unknown elsewhere: its own model.
            ),
        ]
    )  # fmt: skip
    s = scores(
        {"source_id": "openrouter", "raw_model": "openai/gpt-4o-2024-05-13", "raw_org": "openai"},
        {"source_id": "openrouter", "raw_model": "openai/gpt-4o", "raw_org": "openai"},
        {"source_id": "openrouter", "raw_model": "openai/gpt-9-20270101", "raw_org": "openai"},
        {"source_id": "lmarena", "raw_model": "GPT-4o (2024-05-13)", "raw_org": "openai"},
        {"source_id": "lmarena", "raw_model": "GPT-4o", "raw_org": "openai"},
    )
    res = resolve(s, registry, ORGS, Aliases())
    t = res.table.set_index(["source_id", "raw_model"])["model_id"]
    may = "openai/gpt-4o-may-2024"  # Epoch's curated group id (org/key of "GPT-4o (May 2024)").
    assert t[("openrouter", "openai/gpt-4o-2024-05-13")] == may == t[("lmarena", "GPT-4o (2024-05-13)")]
    assert t[("openrouter", "openai/gpt-4o")] == "openai/gpt-4o"
    assert t[("openrouter", "openai/gpt-9-20270101")] == "openai/gpt-9"
    # The undated listing serves OpenRouter's own rows only: another source's bare "GPT-4o" is still not guessed.
    assert ("lmarena", "GPT-4o") not in t.index
    assert res.unresolved.set_index("raw_model").loc["GPT-4o", "reason"] == "ambiguous"


def test_listing_never_joins_by_base_key_and_lends_its_org():
    registry = pd.concat(
        [
            reg(
                {"raw_model": "ministral-3b-2410", "model_group": "Ministral 3B", "organization": "Mistral AI"},
                {"raw_model": "chutes/Qwen3-Next-80B-A3B-Instruct",
                 "model_group": "chutes/Qwen3-Next-80B-A3B-Instruct"},  # Epoch: grouped, but no organisation.
            ),
            reg(
                {"source_id": "openrouter", "raw_model": "mistralai/ministral-3b-2512", "model_group": None,
                 "display_name": "Ministral 3 3B 2512", "organization": "mistralai"},
                {"source_id": "openrouter", "raw_model": "qwen/qwen3-next-80b-a3b-instruct-2509", "model_group": None,
                 "display_name": "Qwen3 Next 80B A3B Instruct", "organization": "qwen"},
            ),
        ]
    )  # fmt: skip
    s = scores(
        {"source_id": "openrouter", "raw_model": "mistralai/ministral-3b-2512", "raw_org": "mistralai"},
        {"source_id": "epoch", "raw_model": "chutes/Qwen3-Next-80B-A3B-Instruct"},
    )
    t = resolve(s, registry, ORGS | {"mistral ai": "mistralai"}, Aliases()).table.set_index("raw_model")["model_id"]
    assert t["mistralai/ministral-3b-2512"] == "mistralai/ministral-3-3b-2512"  # Not the 2024 "Ministral 3B".
    assert t["chutes/Qwen3-Next-80B-A3B-Instruct"] == "qwen/qwen3-next-80b-a3b-instruct"  # Org from the listing.


def test_dated_releases_never_pool_and_undated_sibling_is_not_guessed():
    # Review M4 #1, as seen on LMArena: one source lists several releases of one name.
    registry = reg(
        {"raw_model": "qwen-max-2025-01-25", "model_group": "Qwen2.5-Max", "organization": "Alibaba"},
        {"raw_model": "c4ai-command-r-plus-08-2024", "model_group": "Command R+", "organization": "Cohere"},
    )
    s = scores(
        {"source_id": "arena", "raw_model": "Qwen-Max (0919)", "raw_org": "Alibaba"},  # Sep 2024: not Qwen2.5-Max.
        {"source_id": "arena", "raw_model": "Qwen2.5-Max", "raw_org": "Alibaba"},
        {"source_id": "arena", "raw_model": "Command R+ (08-2024)", "raw_org": "Cohere"},  # Fits the group's version.
        {"source_id": "arena", "raw_model": "Command R+", "raw_org": "Cohere"},  # The earlier, undated release.
        {"source_id": "arena", "raw_model": "ERNIE-5.0-Preview (1022)", "raw_org": "Baidu"},
        {"source_id": "arena", "raw_model": "ERNIE-5.0-Preview (1203)", "raw_org": "Baidu"},
    )
    orgs = ORGS | {"alibaba": "qwen", "cohere": "cohere", "baidu": "baidu"}
    res = resolve(s, registry, orgs, Aliases())
    t = res.table.set_index("raw_model")["model_id"]
    assert t["Qwen2.5-Max"] == "qwen/qwen2-5-max" != t["Qwen-Max (0919)"]
    assert t["Command R+ (08-2024)"] == "cohere/command-r-plus" and "Command R+" not in t.index
    assert res.unresolved.set_index("raw_model").loc["Command R+", "reason"] == "dated-sibling"
    assert t["ERNIE-5.0-Preview (1022)"] != t["ERNIE-5.0-Preview (1203)"]  # New ids keep the snapshot.


def test_split_siblings_with_one_exact_key_share_their_new_model():
    # On an undated curated model, dated siblings all move; two spellings of one release must land together, not the
    # second one in unresolved.
    registry = reg({"raw_model": "hunyuan-turbos", "model_group": "Hunyuan TurboS", "organization": "Tencent"})
    s = scores(
        {"source_id": "arena", "raw_model": "Hunyuan TurboS (20250226)", "raw_org": "Tencent"},
        {"source_id": "arena", "raw_model": "Hunyuan TurboS 20250226", "raw_org": "Tencent"},
        {"source_id": "arena", "raw_model": "Hunyuan TurboS (20250416)", "raw_org": "Tencent"},
    )
    res = resolve(s, registry, ORGS | {"tencent": "tencent"}, Aliases())
    t = res.table.set_index("raw_model")["model_id"]
    assert res.unresolved.empty, res.unresolved.to_dict("records")
    assert t["Hunyuan TurboS (20250226)"] == t["Hunyuan TurboS 20250226"] != t["Hunyuan TurboS (20250416)"]


def test_split_siblings_keep_every_configuration_of_one_release():
    # PR #6 review: two effort configurations of one dated release both join that release's new model.
    registry = reg({"raw_model": "example", "model_group": "Example", "organization": "OpenAI"})
    s = scores(
        {"source_id": "arena", "raw_model": "Example (High, 20250101)", "raw_org": "OpenAI"},
        {"source_id": "arena", "raw_model": "Example (Low, 20250101)", "raw_org": "OpenAI"},
        {"source_id": "arena", "raw_model": "Example (20250201)", "raw_org": "OpenAI"},
    )
    res = resolve(s, registry, ORGS, Aliases())
    t = res.table.set_index("raw_model")["model_id"]
    assert res.unresolved.empty, res.unresolved.to_dict("records")
    assert t["Example (High, 20250101)"] == t["Example (Low, 20250101)"] != t["Example (20250201)"]
