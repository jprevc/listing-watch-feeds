"""
Tests for the fetch helper, with HTTP faked.
"""

from __future__ import annotations

import io
import urllib.error
import urllib.request
from typing import Any

import pytest

from listing_watch_feeds import http
from listing_watch_feeds.http import USER_AGENT, fetch_url


class _Response:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *exception_details: Any) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        return self._body if size < 0 else self._body[:size]


class _FakeOpener:
    """Answers each call with the next outcome: bytes are a body, an int is an HTTP error status."""

    def __init__(self, *outcomes: bytes | int) -> None:
        self.outcomes = list(outcomes)
        self.requests: list[urllib.request.Request] = []

    def __call__(self, request: urllib.request.Request, timeout: float) -> _Response:
        self.requests.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, int):
            raise urllib.error.HTTPError(request.full_url, outcome, "error", {}, io.BytesIO())  # type: ignore[arg-type]
        return _Response(outcome)


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(http.time, "sleep", lambda _seconds: None)


def _fake_urlopen(monkeypatch: pytest.MonkeyPatch, *outcomes: bytes | int) -> _FakeOpener:
    opener = _FakeOpener(*outcomes)
    monkeypatch.setattr(http.urllib.request, "urlopen", opener)
    return opener


def test_request_user_agent_names_the_plugin_and_its_repo(monkeypatch: pytest.MonkeyPatch) -> None:
    opener = _fake_urlopen(monkeypatch, b"ok")
    assert fetch_url("https://example.test/feed") == b"ok"
    assert opener.requests[0].get_header("User-agent") == USER_AGENT
    assert "listing-watch-feeds" in USER_AGENT
    assert "https://github.com/jprevc/listing-watch-feeds" in USER_AGENT


@pytest.mark.parametrize("status", [502, 503, 504])
def test_transient_gateway_errors_are_retried(monkeypatch: pytest.MonkeyPatch, status: int) -> None:
    opener = _fake_urlopen(monkeypatch, status, status, b"ok")
    assert fetch_url("https://example.test/feed") == b"ok"
    assert len(opener.requests) == 3


@pytest.mark.parametrize("status", [400, 404, 500])
def test_other_errors_are_not_retried(monkeypatch: pytest.MonkeyPatch, status: int) -> None:
    opener = _fake_urlopen(monkeypatch, status, b"ok")
    with pytest.raises(urllib.error.HTTPError):
        fetch_url("https://example.test/feed")
    assert len(opener.requests) == 1


def test_a_persistent_transient_error_is_raised_after_the_last_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    opener = _fake_urlopen(monkeypatch, 503, 503, 503)
    with pytest.raises(urllib.error.HTTPError):
        fetch_url("https://example.test/feed")
    assert len(opener.requests) == 3


@pytest.mark.parametrize("url", ["file:///etc/hostname", "ftp://example.test/feed"])
def test_only_http_and_https_urls_are_fetched(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    opener = _fake_urlopen(monkeypatch, b"ok")
    with pytest.raises(ValueError, match="http"):
        fetch_url(url)
    assert not opener.requests


def test_connection_failures_are_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def fake_urlopen(*_args: object, **_kwargs: object) -> _Response:
        calls.append(1)
        if len(calls) < 2:
            raise urllib.error.URLError("reset")
        return _Response(b"ok")

    monkeypatch.setattr(http.urllib.request, "urlopen", fake_urlopen)
    assert fetch_url("https://example.test/feed") == b"ok"


def test_an_oversized_body_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_urlopen(monkeypatch, b"x" * 5_000_001)
    with pytest.raises(ValueError, match="larger"):
        fetch_url("https://example.test/feed")
