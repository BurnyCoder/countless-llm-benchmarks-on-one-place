"""Shared HTTP client with retries, backoff, a polite per-host request interval and a response size cap.

Global context:
    All source adapters download through this one client so timeouts, User-Agent, retry policy
    and rate limiting are consistent (e.g. OpenRouter allows 30 requests/minute; GitHub's
    anonymous API 60/hour). Downloads are saved verbatim to data/raw/ before parsing.

Local explanation:
    Built on httpx (https://www.python-httpx.org/). Retries on connection errors, 429 and 5xx with
    exponential backoff, honouring a numeric `Retry-After` header when present (RFC 9110 §10.2.3),
    capped at MAX_RETRY_AFTER_S so a hostile or broken server cannot stall the daily job.
    Bodies are streamed and refused beyond `max_bytes` (httpx streaming:
    https://www.python-httpx.org/quickstart/#streaming-responses), so a broken upstream cannot exhaust memory.
    Redirects are followed by hand: httpx strips only `Authorization` on a cross-origin redirect
    (httpx/_client.py `_redirect_headers`), so per-call headers such as an `x-api-key` are re-sent only while
    the host stays the same. Auth headers are passed per call and never logged.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

log = logging.getLogger(__name__)
RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_RETRY_AFTER_S = 120.0  # Upper bound on a server-requested wait before the next retry.
MAX_REDIRECTS = 5  # httpx's own default is 20; data endpoints need one or two hops at most.
DEFAULT_MAX_BYTES = 500 * 1024 * 1024  # 500 MiB: the Epoch zip is ~3 MB, so this only stops runaway bodies.
# iter_bytes() already decoded the body, so these headers no longer describe it; kept, they make httpx decode twice.
_ENCODING_HEADERS = {"content-encoding", "content-length", "transfer-encoding"}


class Http:
    """Thin wrapper around httpx.Client with retry, per-host spacing, a size cap and header-safe redirects."""

    def __init__(
        self,
        user_agent: str,
        timeout_s: float = 60.0,
        retries: int = 3,
        min_interval_s: float = 0.5,
        max_bytes: int = DEFAULT_MAX_BYTES,
        transport: httpx.BaseTransport | None = None,  # Tests pass httpx.MockTransport; None = real network.
    ):
        self.client = httpx.Client(headers={"User-Agent": user_agent}, timeout=timeout_s, transport=transport)
        self.retries = retries
        self.min_interval_s = min_interval_s
        self.max_bytes = max_bytes
        self._last: dict[str, float] = {}  # host -> monotonic time of last request.

    def _wait_for_host(self, url: str) -> None:
        """Sleep so consecutive requests to one host are at least min_interval_s apart."""
        host = urlparse(url).netloc
        elapsed = time.monotonic() - self._last.get(host, 0.0)
        if elapsed < self.min_interval_s:
            time.sleep(self.min_interval_s - elapsed)
        self._last[host] = time.monotonic()

    def _read_capped(self, resp: httpx.Response) -> bytes:
        """Read a streamed body, refusing anything larger than max_bytes (declared or actual)."""
        if int(resp.headers.get("Content-Length") or 0) > self.max_bytes:
            raise ValueError(f"response too large: Content-Length {resp.headers['Content-Length']} > {self.max_bytes}")
        body = bytearray()
        for chunk in resp.iter_bytes():
            body += chunk
            if len(body) > self.max_bytes:
                raise ValueError(f"response too large: more than {self.max_bytes} bytes")
        return bytes(body)

    def _send(self, url: str, headers: dict[str, str] | None, params: dict | None) -> httpx.Response:
        """One logical GET: follow redirects by hand (per-call headers only on the original host), cap the body."""
        origin = httpx.URL(url).host
        target: httpx.URL | str = url
        for _ in range(MAX_REDIRECTS + 1):
            same_host = httpx.URL(str(target)).host == origin
            req = self.client.build_request("GET", target, headers=headers if same_host else None, params=params)
            resp = self.client.send(req, stream=True, follow_redirects=False)
            try:
                if resp.has_redirect_location:
                    target, params = resp.url.join(resp.headers["Location"]), None  # The Location carries its query.
                    continue
                content = self._read_capped(resp)
            finally:
                resp.close()
            # A fresh, fully read Response (public constructor) so callers can use .content / .json() as usual.
            kept = [(k, v) for k, v in resp.headers.multi_items() if k.lower() not in _ENCODING_HEADERS]
            return httpx.Response(resp.status_code, headers=kept, content=content, request=req)
        raise httpx.TooManyRedirects(f"more than {MAX_REDIRECTS} redirects from {url}", request=req)

    def get(self, url: str, headers: dict[str, str] | None = None, params: dict | None = None) -> httpx.Response:
        """GET with retries; raises httpx.HTTPStatusError on final non-2xx."""
        delay = 2.0
        for attempt in range(1, self.retries + 2):
            self._wait_for_host(url)
            try:
                resp = self._send(url, headers, params)
            except httpx.TransportError as exc:  # DNS, connect, read timeouts.
                if attempt > self.retries:
                    raise
                log.warning("GET %s failed (%s); retry %d in %.0fs", url, type(exc).__name__, attempt, delay)
            else:
                if resp.status_code not in RETRY_STATUS or attempt > self.retries:
                    resp.raise_for_status()
                    return resp
                retry_after = resp.headers.get("Retry-After", "")
                delay = min(float(retry_after), MAX_RETRY_AFTER_S) if retry_after.isdigit() else delay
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
