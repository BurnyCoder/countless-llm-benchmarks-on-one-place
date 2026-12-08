"""Classify who produced a score from the URL it was taken from, and whether it may be redistributed.

Global context:
    Aggregated rows (notably Epoch AI's `*_external.csv` mirrors) cite a source URL per score.
    The host of that URL is the best available evidence of who ran the evaluation:
    a model developer's own site => self-reported ("developer"); the benchmark's leaderboard =>
    "maintainer"; an independent evaluator => "third_party". This matters because analyses use
    independent scores by default and the site labels self-reported numbers
    (reports/preregistration.md §2; reports/literature-review.md §5).

Local explanation:
    Host lists are explicit and conservative. arXiv links are ambiguous (benchmark paper vs a model
    developer's tech report), so they map to "unknown" rather than guessing. Hosts not listed fall
    back to the adapter's per-file default.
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
    if _matches(host, DEVELOPER_HOSTS):
        return "developer"
    if _matches(host, THIRD_PARTY_HOSTS):
        return "third_party"
    if host == "arxiv.org" or host.endswith(".arxiv.org"):
        return "unknown"  # Could be a benchmark paper or a developer tech report.
    return default


def is_permissive(url: str | None) -> bool:
    """True when the upstream host's data licence allows redistribution in our dataset."""
    host = host_of(url)
    return bool(host and _matches(host, PERMISSIVE_UPSTREAM_HOSTS))
