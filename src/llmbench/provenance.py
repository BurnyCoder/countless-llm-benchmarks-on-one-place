"""Classify who produced a score from the URL it was taken from, and whether it may be redistributed.

Global context:
    Aggregated rows (notably Epoch AI's `*_external.csv` mirrors) cite a source URL per score.
    The host of that URL is the best available evidence of who ran the evaluation:
    a model developer's own site => self-reported ("developer"); the benchmark's leaderboard =>
    "maintainer"; an independent evaluator => "third_party". This matters because analyses use
    independent scores by default and the site labels self-reported numbers
    (reports/preregistration.md §2; reports/literature-review.md §5).

Local explanation:
    Host lists are explicit and conservative. Paper venues (arXiv, JMLR, OpenReview, ...) are ambiguous
    (benchmark paper vs a model developer's tech report), so they map to "unknown" rather than guessing.
    Hosts not listed fall back to the adapter's default, which for Epoch comes from its registry's
    per-benchmark `evaluator` field.
"""

from __future__ import annotations

from urllib.parse import urlparse

# Model developers: scores published on their own domains are self-reports.
DEVELOPER_HOSTS = (
    "anthropic.com",
    "openai.com",
    "deepmind.google",
    "blog.google",
    "ai.google.dev",
    "ai.meta.com",
    "llama.com",
    "x.ai",
    "mistral.ai",
    "qwenlm.github.io",
    "qwen.ai",
    "deepseek.com",
    "moonshot.ai",
    "moonshot.cn",
    "kimi.com",
    "z.ai",
    "zhipuai.cn",
    "minimax.io",
    "nvidia.com",
    "microsoft.com",
    "amazon.science",
    "cohere.com",
    "ai21.com",
    "01.ai",
    "inflection.ai",
)
# Benchmark leaderboards whose maintainers run every listed model themselves (checked per host; leaderboards that
# collect numbers from papers, e.g. scienceqa.github.io, do not qualify).
MAINTAINER_HOSTS = (
    "livebench.ai",  # LiveBench authors evaluate all models with their own harness (arXiv 2406.19314, §4).
)
# Developer documents on shared hosts, matched as host + path prefix (e.g. the Gemini 1.5 technical report).
DEVELOPER_URL_PREFIXES = ("storage.googleapis.com/deepmind-media/",)
# Paper venues: a paper may be the benchmark's own or a developer's report with other labs' models as baselines,
# so the host alone does not say who ran the evaluation (review 2026-12-09, finding 1).
PAPER_HOSTS = (
    "arxiv.org",
    "jmlr.org",
    "openreview.net",
    "aclanthology.org",
    "proceedings.neurips.cc",
    "papers.nips.cc",
    "proceedings.mlr.press",
)
# Independent third-party evaluators that run models themselves.
THIRD_PARTY_HOSTS = (
    "epoch.ai",
    "artificialanalysis.ai",
    "vals.ai",
    "crfm.stanford.edu",
    "lmcouncil.ai",
    "openrouter.ai",
)
# Hosts whose data licence permits redistribution in our HF dataset (licence verified 2026-12-08; see
# reports/state-of-the-art-review.md §2). Everything else is shown on the site with attribution only.
PERMISSIVE_UPSTREAM_HOSTS = (
    "epoch.ai",  # CC BY 4.0
    "livebench.ai",  # Results CC BY 4.0 (github.com/LiveBench/LiveBench)
    "arena.ai",  # LMArena leaderboard dataset CC BY 4.0
    "lmarena.ai",
    "aider.chat",  # Apache-2.0 repo data
    "openrouter.ai",  # Data API CC BY 4.0
)


def host_of(url: str | None) -> str | None:
    """Return the lowercase host of a URL without a leading 'www.', or None if not a URL."""
    if not url or not str(url).startswith(("http://", "https://")):
        return None
    host = urlparse(str(url)).netloc.lower()
    return host.removeprefix("www.")


def _matches(host: str, suffixes: tuple[str, ...]) -> bool:
    """True if host equals or is a subdomain of any suffix (e.g. assets.anthropic.com ~ anthropic.com)."""
    return any(host == s or host.endswith("." + s) for s in suffixes)


def classify_run_by(url: str | None, default: str) -> str:
    """Infer run_by from a source URL; fall back to the adapter's default when the host is not informative."""
    host = host_of(url)
    if host is None:
        return default
    path = host + urlparse(str(url)).path
    if _matches(host, DEVELOPER_HOSTS) or path.startswith(DEVELOPER_URL_PREFIXES):
        return "developer"
    if _matches(host, THIRD_PARTY_HOSTS):
        return "third_party"
    if _matches(host, MAINTAINER_HOSTS):
        return "maintainer"
    if _matches(host, PAPER_HOSTS):
        return "unknown"  # Could be a benchmark paper or a developer tech report.
    return default


def is_permissive(url: str | None) -> bool:
    """True when the upstream host's data licence allows redistribution in our dataset."""
    host = host_of(url)
    return bool(host and _matches(host, PERMISSIVE_UPSTREAM_HOSTS))
