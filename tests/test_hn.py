"""
Tests for the HN "Who is hiring?" Spider, against synthetic Algolia responses and a faked fetch.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from importlib.metadata import entry_points

import pytest

from listing_watch_feeds import hn
from listing_watch_feeds.hn import HnWhoIsHiringSpider

THREADS = {
    "hits": [
        {"objectID": "300", "title": "Ask HN: Who wants to be hired? (June 2030)"},
        {"objectID": "200", "title": "Ask HN: Who is hiring? (June 2030)"},
        {"objectID": "100", "title": "Ask HN: Who is hiring? (May 2030)"},
    ]
}


def _comment(object_id: str, text: str, parent: int = 200) -> dict[str, object]:
    return {"objectID": object_id, "parent_id": parent, "comment_text": text}


COMMENTS = {
    "hits": [
        _comment("11", "Acme | Python Developer | Remote<p>We build tools &amp; use Django.</p>"),
        _comment("12", "Replying to Acme", parent=11),
        _comment("13", "Globex | Go Engineer | Berlin<p>Kubernetes shop.</p>"),
    ]
}


def _run_spider(
    monkeypatch: pytest.MonkeyPatch,
    comments: Mapping[str, object] | None = None,
    threads: Mapping[str, object] | None = None,
    **config: str,
) -> list[dict[str, str]]:
    comment_body = COMMENTS if comments is None else comments
    thread_body = THREADS if threads is None else threads

    def fetch(url: str) -> bytes:
        if url == hn.THREADS_URL:
            return json.dumps(thread_body).encode()
        assert url == hn.COMMENTS_URL.format(story_id="200")
        return json.dumps(comment_body).encode()

    monkeypatch.setattr(hn.http, "fetch_url", fetch)
    return HnWhoIsHiringSpider("q", "https://example.test", config=config).run()


def test_top_level_comments_of_the_newest_hiring_thread_become_items(monkeypatch: pytest.MonkeyPatch) -> None:
    items = _run_spider(monkeypatch)
    assert [item["url"] for item in items] == [
        "https://news.ycombinator.com/item?id=11",
        "https://news.ycombinator.com/item?id=13",
    ]


def test_title_is_the_first_line_and_summary_is_plain_text(monkeypatch: pytest.MonkeyPatch) -> None:
    item = _run_spider(monkeypatch)[0]
    assert item["title"] == "Acme | Python Developer | Remote"
    assert item["summary"] == "Acme | Python Developer | Remote We build tools & use Django."


def test_summary_is_trimmed_to_300_characters(monkeypatch: pytest.MonkeyPatch) -> None:
    comments = {"hits": [_comment("11", "Acme | Dev<p>" + "word " * 200 + "</p>")]}
    assert len(_run_spider(monkeypatch, comments)[0]["summary"]) <= 300


def test_include_searches_the_whole_post(monkeypatch: pytest.MonkeyPatch) -> None:
    items = _run_spider(monkeypatch, include="django, rust")
    assert [item["url"] for item in items] == ["https://news.ycombinator.com/item?id=11"]


def test_exclude_searches_the_whole_post(monkeypatch: pytest.MonkeyPatch) -> None:
    items = _run_spider(monkeypatch, exclude="kubernetes")
    assert [item["url"] for item in items] == ["https://news.ycombinator.com/item?id=11"]


def test_a_thread_without_comments_gives_no_items(monkeypatch: pytest.MonkeyPatch) -> None:
    assert not _run_spider(monkeypatch, {"hits": []})


def test_no_hiring_thread_gives_no_items(monkeypatch: pytest.MonkeyPatch) -> None:
    threads = {"hits": [{"objectID": "300", "title": "Ask HN: Freelancer? Seeking freelancer? (June 2030)"}]}
    monkeypatch.setattr(hn.http, "fetch_url", lambda url: json.dumps(threads).encode())
    assert not HnWhoIsHiringSpider("q", "https://example.test").run()


def test_the_entry_point_resolves_to_the_spider() -> None:
    (point,) = (
        entry_point
        for entry_point in entry_points(group="listing_watch.spiders")
        if entry_point.name == "hn_whoishiring"
    )
    assert point.load() is HnWhoIsHiringSpider
    assert HnWhoIsHiringSpider("q", "u").name == "hn_whoishiring"
