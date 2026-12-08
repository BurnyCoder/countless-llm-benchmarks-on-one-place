"""Shared HTTP client with retries, backoff and a polite per-host request interval.

Global context:
    All source adapters download through this one client so timeouts, User-Agent, retry policy
    and rate limiting are consistent (e.g. OpenRouter allows 30 requests/minute; GitHub's
    anonymous API 60/hour). Downloads are saved verbatim to data/raw/ before parsing.

Local explanation:
    Built on httpx (https://www.python-httpx.org/). Retries on connection errors, 429 and 5xx with
    exponential backoff, honouring a numeric `Retry-After` header when present
    (RFC 9110 §10.2.3). Auth headers are passed per call and never logged.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

log = logging.getLogger(__name__)
RETRY_STATUS = {429, 500, 502, 503, 504}


class Http:
    """Thin wrapper around httpx.Client with retry and per-host spacing."""

    def __init__(self, user_agent: str, timeout_s: float = 60.0, retries: int = 3, min_interval_s: float = 0.5):
        self.client = httpx.Client(
            headers={"User-Agent": user_agent}, timeout=timeout_s, follow_redirects=True
        )  # follow_redirects: HF `resolve` URLs and renamed GitHub repos redirect.
        self.retries = retries
        self.min_interval_s = min_interval_s
        self._last: dict[str, float] = {}  # host -> monotonic time of last request.

    def _wait_for_host(self, url: str) -> None:
        """Sleep so consecutive requests to one host are at least min_interval_s apart."""
        host = urlparse(url).netloc
        elapsed = time.monotonic() - self._last.get(host, 0.0)
        if elapsed < self.min_interval_s:
            time.sleep(self.min_interval_s - elapsed)
        self._last[host] = time.monotonic()

    def get(self, url: str, headers: dict[str, str] | None = None, params: dict | None = None) -> httpx.Response:
        """GET with retries; raises httpx.HTTPStatusError on final non-2xx."""
        delay = 2.0
        for attempt in range(1, self.retries + 2):
            self._wait_for_host(url)
            try:
                resp = self.client.get(url, headers=headers, params=params)
            except httpx.TransportError as exc:  # DNS, connect, read timeouts.
                if attempt > self.retries:
                    raise
                log.warning("GET %s failed (%s); retry %d in %.0fs", url, type(exc).__name__, attempt, delay)
            else:
                if resp.status_code not in RETRY_STATUS or attempt > self.retries:
                    resp.raise_for_status()
                    return resp
                retry_after = resp.headers.get("Retry-After", "")
                delay = float(retry_after) if retry_after.isdigit() else delay
                log.warning("GET %s -> %d; retry %d in %.0fs", url, resp.status_code, attempt, delay)
            time.sleep(delay)
            delay *= 2  # Exponential backoff.
        raise RuntimeError("unreachable")  # pragma: no cover

    def download(self, url: str, dest: Path, headers: dict[str, str] | None = None) -> Path:
        """Download url to dest (parent dirs created); return dest."""
        resp = self.get(url, headers=headers)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(resp.content)
        log.info("downloaded %s -> %s (%d bytes)", url, dest.name, len(resp.content))
        return dest

    def close(self) -> None:
        """Release the connection pool."""
        self.client.close()
