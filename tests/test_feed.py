"""
Tests for the feed Spider, against synthetic feeds and a faked fetch.
"""

from __future__ import annotations

import pytest

from listing_watch_feeds import feed
from listing_watch_feeds.feed import FeedSpider, NotAFeedError, matches_keyword


def _rss(*items: tuple[str, str, str]) -> bytes:
    body = "".join(
        f"<item><title>{title}</title><link>{link}</link><description>{description}</description></item>"
        for title, link, description in items
    )
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>Demo</title>{body}</channel></rss>'.encode()


def _atom(*entries: tuple[str, str, str]) -> bytes:
    body = "".join(
        f'<entry><title>{title}</title><link rel="alternate" href="{link}"/><summary>{summary}</summary></entry>'
        for title, link, summary in entries
    )
    return f'<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>Demo</title>{body}</feed>'.encode()


def _run_spider(document: bytes, monkeypatch: pytest.MonkeyPatch, **config: str) -> list[dict[str, str]]:
    monkeypatch.setattr(feed.http, "fetch_url", lambda url: document)
    return FeedSpider("q", "https://example.test/feed", config=config).run()


ENTRIES = (
    ("Python developer", "https://example.test/1", "Build web services"),
    ("Go engineer", "https://example.test/2", "Work at Google on tooling"),
    ("Designer", "https://example.test/3", "Uses Python for scripts"),
)


def test_rss_entries_become_items(monkeypatch: pytest.MonkeyPatch) -> None:
    items = _run_spider(_rss(*ENTRIES[:1]), monkeypatch)
    assert items == [{"title": "Python developer", "url": "https://example.test/1", "summary": "Build web services"}]


def test_atom_entries_become_items(monkeypatch: pytest.MonkeyPatch) -> None:
    items = _run_spider(_atom(*ENTRIES[:1]), monkeypatch)
    assert items == [{"title": "Python developer", "url": "https://example.test/1", "summary": "Build web services"}]


def test_the_spider_is_named_feed_and_declares_its_item_fields() -> None:
    spider = FeedSpider("q", "https://example.test/feed")
    assert spider.name == "feed"
    assert {"title", "url", "summary"} <= set(spider.item_fields)


def test_summary_is_cut_back_to_the_last_whole_word_within_300_characters(monkeypatch: pytest.MonkeyPatch) -> None:
    items = _run_spider(_rss(("T", "https://example.test/1", "&lt;p&gt;" + "word " * 200 + "&lt;/p&gt;")), monkeypatch)
    # Items are deduplicated by content, so this is the exact text the private repo's feed Spider made.
    assert items[0]["summary"] == " ".join(["word"] * 60) + "…"


def test_summary_decodes_entities_even_when_the_feed_escapes_html_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    description = "&lt;p&gt;Django &amp;amp; PostgreSQL,&lt;br&gt;remote &amp;lt;EU&amp;gt;&lt;/p&gt;"
    items = _run_spider(_rss(("T", "https://example.test/1", description)), monkeypatch)
    assert items[0]["summary"] == "Django & PostgreSQL, remote <EU>"


def test_entries_without_a_title_or_a_link_are_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    items = _run_spider(_rss(("", "https://example.test/1", "x"), ("No link", "", "x"), ENTRIES[0]), monkeypatch)
    assert [i["title"] for i in items] == ["Python developer"]


def test_title_keeps_its_inner_spacing(monkeypatch: pytest.MonkeyPatch) -> None:
    items = _run_spider(_rss(("  Senior  Engineer ", "https://example.test/1", "x")), monkeypatch)
    assert items[0]["title"] == "Senior  Engineer"


@pytest.mark.parametrize(
    ("keyword", "text", "expected"),
    [
        ("go", "Google", False),
        ("go", "Learn GO today", True),
        ("C++", "Senior C++ developer", True),
        (".NET", "Senior .NET developer", True),
        ("python", "PYTHON", True),
    ],
)
def test_keywords_match_whole_words_ignoring_case(keyword: str, text: str, expected: bool) -> None:
    assert matches_keyword(keyword, text) is expected


def test_include_matches_the_title_only_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    items = _run_spider(_rss(*ENTRIES), monkeypatch, include="python")
    assert [i["title"] for i in items] == ["Python developer"]


def test_include_in_title_and_description_also_searches_the_description(monkeypatch: pytest.MonkeyPatch) -> None:
    items = _run_spider(_rss(*ENTRIES), monkeypatch, include="python", include_in="title and description")
    assert [i["title"] for i in items] == ["Python developer", "Designer"]


def test_include_in_keeps_the_option_names_saved_queries_use() -> None:
    include_in = next(field for field in FeedSpider.config_fields if field.key == "include_in")
    assert include_in.choices == ("title", "title and description")
    assert include_in.default == "title"


def test_include_in_title_ignores_the_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    items = _run_spider(_rss(*ENTRIES), monkeypatch, include="python", include_in="title")
    assert [i["title"] for i in items] == ["Python developer"]


def test_include_takes_several_comma_separated_keywords(monkeypatch: pytest.MonkeyPatch) -> None:
    items = _run_spider(_rss(*ENTRIES), monkeypatch, include="go, designer", include_in="title and description")
    assert [i["title"] for i in items] == ["Go engineer", "Designer"]


def test_exclude_looks_at_the_title_only(monkeypatch: pytest.MonkeyPatch) -> None:
    # "Google" is only in the Go engineer's description, so it doesn't exclude it.
    items = _run_spider(_rss(*ENTRIES), monkeypatch, exclude="google, designer")
    assert [i["title"] for i in items] == ["Python developer", "Go engineer"]


@pytest.mark.parametrize(
    "document",
    [b"<html><body>Not a feed</body></html>", b"<rss><channel><item>", b"<root/>", b""],
)
def test_a_document_that_is_not_a_feed_raises_a_clear_error(document: bytes, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(NotAFeedError, match="RSS or Atom feed"):
        _run_spider(document, monkeypatch)


def test_a_document_with_a_doctype_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    document = b'<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY a "aaaa">]><rss><channel/></rss>'
    with pytest.raises(NotAFeedError):
        _run_spider(document, monkeypatch)


def test_atom_xhtml_summary_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    document = (
        b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>T</title><link href="https://example.test/1"/>'
        b'<summary type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml">Hello <b>world</b></div></summary>'
        b"</entry></feed>"
    )
    assert _run_spider(document, monkeypatch)[0]["summary"] == "Hello world"
