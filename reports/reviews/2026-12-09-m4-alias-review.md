# M4 alias review: LMArena and OpenRouter model names (2026-12-09)

**Scope.** M4 adds two sources whose model names must map onto the canonical ids that Epoch's curated registry
defines. The plan's M4 check: **the top 100 LMArena text models are resolved or explicitly ignored**, with **no
fuzzy auto-merge** anywhere. This file logs how names were reviewed, what changed in the resolver, every alias added
to `config/model_aliases.yaml` with its evidence, and the judgment calls left open.

**Data.** Epoch zip of 2026-12-09, LMArena HF dataset `lmarena-ai/leaderboard-dataset` (`latest` split, newest
subset published 2026-12-08), OpenRouter `/models` and `/benchmarks` of 2026-12-09. Numbers below come from
`data/processed/resolution.csv`, `unresolved.csv` and the build log.

## Method

1. Build, then list the 100 highest-rated rows of LMArena's `text_style_control` subset and how each resolved
   (`resolution.csv`, column `method`). Script: `tests/test_data_invariants.py::test_top_100_lmarena_text_models_are_resolved_or_ignored`
   (the same query, with a tolerance of 5 for future names).
2. For every ambiguous name (`unresolved.csv`) and every top-100 name that minted a `new` id, search both registries
   (`data/registry/epoch_models.csv`, `openrouter_models.csv`) for the same model under another spelling.
3. Add an alias only when a registry entry names the same release: same version and, where present, the same date.
   Otherwise leave the name on its own id or unresolved. No similarity score is computed anywhere.
4. Diff the resolution table against the previous build and read every changed row.

## Resolver changes this review led to

| Problem found | Example | Fix (`src/llmbench/resolve.py`, `naming.py`) | Test |
|---|---|---|---|
| OpenRouter `/models` rows formed their own groups, minting twins of curated models | `openai/gpt-4o-2024-05-13` next to Epoch's "GPT-4o (May 2024)" | Curated groups are built first. A listing row joins a group only if its exact key (snapshot included) matches exactly one group. | `test_listing_rows_join_curated_groups_by_exact_identifier` |
| Joining by base key would merge different releases | `mistralai/ministral-3b-2512` (Ministral 3 3B, 2025) vs Epoch's "Ministral 3B" (2024) | No base-key joins for listing rows. | `test_listing_never_joins_by_base_key_and_lends_its_org` |
| An undated listing turned a bare name into a guess | OpenRouter's `openai/gpt-4o` caught every source's bare "gpt-4o", although there are three dated GPT-4o releases | A listing that fits several curated models gets a model only for its own source's rows and stays out of the key indices. | golden case `gpt-4o`, extended listing test |
| Registry groups without an organisation became `unknown/...` | Epoch `chutes/Qwen3-Next-80B-A3B-Instruct` | Organisation falls back to the listing row with the same exact key. | same test |
| A word-final "+" was dropped | "Command R+" resolved to Command R | `naming.normalize`: word-final `+` becomes `-plus`; a joining " + " does not | `test_word_final_plus_is_part_of_the_name` |
| LMArena / OpenRouter spellings of organisations | `zai`, `thinky`, `ibm-granite` | `config/orgs.yaml` | build |

Against the first M4 build, 39 resolutions changed. All were read. They fall into four groups:
- **Twin ids merged into curated models**, e.g. `deepseek/deepseek-r1-0528` → `deepseek/deepseek-r1-may-2025`,
  `openai/gpt-4o-2024-08-06` → `openai/gpt-4o-aug-2024`.
- **Command R+ / Command A+ separated** from Command R / Command A.
- **Organisation slugs**: `zai/` → `z-ai/`, `ibm/` → `ibm-granite/`.
- **Two Qwen listings moved onto Epoch's `qwen-3-…` group ids** (`qwen/qwen3.6-plus-04-02` → `qwen/qwen-3-6-plus`).

No change merged two different releases.

## Aliases (`config/model_aliases.yaml`)

The independent review (`2026-12-09-m4-review.md`) made the resolver date-aware and taught it to drop Epoch's effort
suffix from group names. Afterwards 4 of the 7 aliases below were redundant: removing them left every resolved id
unchanged. They were removed and are struck through. One alias was added. 5 remain.

| Source | Raw name | Canonical id | Evidence |
|---|---|---|---|
| ~~lmarena~~ | ~~GLM-4.7-Flash~~ | z-ai/glm-4-7-flash | Epoch lists `glm-4.7-flash` and its reasoning-off run `glm-4.7-flash_none` as two groups, so the exact key was ambiguous. Both are the one model. **Removed:** group keys now drop the `_none` suffix. |
| ~~lmarena~~ | ~~Grok 2 (2024-08-13)~~ | x-ai/grok-2-aug-2024 | Epoch `grok-2-0813` = "Grok-2 (Aug 2024)": the same date. **Removed:** the date now selects it. |
| ~~lmarena~~ | ~~Qwen-Plus (0125)~~ | qwen/qwen-plus-jan-2025 | Epoch `qwen-plus-2025-01-25` = "Qwen Plus (Jan 2025)": the same date. **Removed:** the date now selects it. |
| lmarena | Grok 4.20 Beta (Reasoning, 0309) | x-ai/grok-4-20 | Epoch `grok-4.20-0309-reasoning` is in group "Grok 4.20": the same date and the reasoning setting. |
| lmarena | Grok 4.20 Multi-Agent Beta (0309) | x-ai/grok-4-20-multi-agent | OpenRouter `x-ai/grok-4.20-multi-agent-20260309`: the same date. |
| ~~epoch~~ | ~~glm-4.7-flash_none~~ | z-ai/glm-4-7-flash | The reasoning-off configuration (effort "none") of glm-4.7-flash. Effort stays a separate column, so the configuration is kept. **Removed:** group keys now drop the `_none` suffix. |
| epoch | c4ai-command-r-08-2024 | cohere/command-r-08-2024 | **Added after the review.** OpenRouter's listing of `cohere/command-r-08-2024` names [`CohereLabs/c4ai-command-r-08-2024`](https://huggingface.co/CohereLabs/c4ai-command-r-08-2024) as its `hugging_face_id`: the open weights of the same release. Without the alias, Epoch's group had no organisation (`unknown/…`). |
| openrouter | qwen/qwen3.8-max-20260803 | qwen/qwen-3-8-max | Epoch has "Qwen 3.8 Max" (`qwen3.8-max`) and its September update "Qwen3.8 Max (0902)". The 2026-08-03 slug is the original. |

## Result

- **Top 100 LMArena text models: 100 placed.** 89 by exact key, 2 by the aliases above, 9 as models of their own.
  This is unchanged after the review fixes. Two ids now keep their dates: `baidu/ernie-5-0-0110` and
  `baidu/ernie-5-0-preview-1203`, which LMArena lists next to other dated ERNIE 5.0 releases.
- **The 9 models of their own** were checked against both registries. None has a curated entry for the same release,
  so none is merged:
  - `baidu/ernie-5-0-0110`, `baidu/ernie-5-0-preview-1203`, `baidu/ernie-5-1`: not in Epoch. OpenRouter lists only ERNIE 5.5
    Flash Preview and ERNIE Light DT.
  - `openai/gpt-5-3-chat`: OpenRouter lists only GPT-5.2 Chat.
  - `deepseek/deepseek-v4-pro-preview`, `qwen/qwen3-5-max-preview`, `qwen/qwen3-7-max-preview`,
    `x-ai/grok-4-20-beta-1`: previews or betas of models that Epoch lists only in their final or dated form, which
    are separate checkpoints.
  - `bytedance/dola-seed-2-0-pro`: see open questions.
- **Still unresolved (shown in `unresolved.csv`, never in the matrix): 2 names** (after the review fixes).
  - `lmarena / GPT-4o (Search)`: the search arena entry does not say which GPT-4o snapshot it is. It matches three
    dated releases, and is correctly not guessed.
  - `lmarena / Command R+` (reason `dated-sibling`): LMArena lists it next to "Command R+ (08-2024)" in the same
    arena. The dated one is Epoch's "Command R+" (`c4ai-command-r-plus-08-2024`), so the undated one is the earlier
    release, and no curated id exists for it.
  - Before the fixes, `openrouter / mistralai/devstral-small-2507` (Devstral Small 1.1) was unresolved. It is now a
    model of its own, because its date (2507) fits neither of Epoch's releases (2505, 2512).

## Open questions

- **"Dola Seed 2.0 Pro" (LMArena) vs "Doubao-Seed-2.0 Pro" (Epoch, released 2026-02-14).** Probably one model under
  ByteDance's two brand names, but no primary source says so:
  - ByteDance's [Seed 2.0 launch post](https://seed.bytedance.com/en/blog/seed-2-0-official-launch) does not use the
    name "Dola";
  - the [arena.ai model page](https://arena.ai/leaderboard/chat/text/models/dola-seed-2.0-pro-k47i) gives no
    mapping.

  Kept separate until a primary source confirms it. A wrong merge would pool two models' scores, and a missed merge
  only splits one model's page.
- **Undated LMArena names that Epoch splits by date.** Only GPT-4o (Search) is affected today. If more appear, an
  arena-side date field (the HF dataset has none) or LMArena's model card would be the evidence to use.
