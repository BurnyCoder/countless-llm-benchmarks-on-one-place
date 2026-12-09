"""Http client: retry cap, response size limit and per-call headers on redirects (M1 review, finding 16).

Uses httpx.MockTransport (https://www.python-httpx.org/advanced/transports/#mock-transports), so no network.
"""

from __future__ import annotations

import gzip

import httpx
import pytest

from llmbench import http as http_mod
from llmbench.http import Http


def client(handler, **kw) -> Http:
    return Http("test-agent", min_interval_s=0, transport=httpx.MockTransport(handler), **kw)


def test_retry_after_is_capped(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr(http_mod.time, "sleep", sleeps.append)
    calls = iter([httpx.Response(503, headers={"Retry-After": "86400"}), httpx.Response(200, content=b"ok")])
    assert client(lambda req: next(calls)).get("https://a.example/x").content == b"ok"
    assert max(sleeps) <= http_mod.MAX_RETRY_AFTER_S


def test_oversized_response_is_refused():
    big = client(lambda req: httpx.Response(200, content=b"x" * 2000), max_bytes=1000)
    with pytest.raises(ValueError, match="too large"):
        big.get("https://a.example/x")


def test_per_call_headers_never_follow_a_cross_host_redirect():
    seen: dict[str, str | None] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "a.example" and req.url.path == "/start":
            return httpx.Response(302, headers={"Location": "/same"})
        if req.url.path == "/same":
            seen["same"] = req.headers.get("x-api-key")
            return httpx.Response(302, headers={"Location": "https://b.example/other"})
        seen["other"] = req.headers.get("x-api-key")
        return httpx.Response(200, content=b"done")

    resp = client(handler).get("https://a.example/start", headers={"x-api-key": "K"})
    assert resp.content == b"done" and seen == {"same": "K", "other": None}


def test_compressed_body_is_decoded_once():
    gz = client(
        lambda req: httpx.Response(200, headers={"Content-Encoding": "gzip"}, content=gzip.compress(b'{"a": 1}'))
    )
    assert gz.get("https://a.example/x").json() == {"a": 1}
