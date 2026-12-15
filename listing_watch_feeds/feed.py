"""
The feed Spider: reads an RSS 2.0 or Atom feed and returns its entries as Items.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass

from listing_watch.config_field import ConfigField
from listing_watch.spiders import Spider, SpiderItem

from listing_watch_feeds import http

SUMMARY_MAX_LENGTH = 300
ATOM_NAMESPACE = "{http://www.w3.org/2005/Atom}"
INCLUDE_IN_TITLE = "title"
INCLUDE_IN_SUMMARY = "summary"
INCLUDE_IN_BOTH = "title and summary"
_TAG_PATTERN = re.compile(r"<[^>]+>")


class NotAFeedError(ValueError):
    """Raised when a document read from a URL isn't an RSS or Atom feed."""


@dataclass(frozen=True)
class _Entry:
    """One feed entry: its title, link and plain-text summary."""

    title: str
    url: str
    summary: str


def parse_keywords(text: str | None) -> list[str]:
    """
    Returns the comma-separated keywords in ``text``, trimmed, with blanks dropped.

    :param text: A config value such as ``"python, C++"``, or ``None`` when the field was left blank.
    """
    return [word.strip() for word in (text or "").split(",") if word.strip()]


def matches_keyword(keyword: str, text: str) -> bool:
    """
    Returns whether ``keyword`` appears in ``text`` as a whole word, ignoring case.

    The word must not touch a letter, digit or underscore on either side, so ``go`` doesn't match ``Google``
    while ``C++`` and ``.NET`` match.

    :param keyword: The word or phrase to look for.
    :param text: The text to search.
    """
    pattern = rf"(?<!\w){re.escape(keyword)}(?!\w)"
    return re.search(pattern, text, flags=re.IGNORECASE) is not None


def _clean_text(raw: str | None) -> str:
    """Returns ``raw`` with HTML tags removed and whitespace collapsed; empty when ``raw`` is ``None``."""
    return " ".join(_TAG_PATTERN.sub(" ", raw or "").split())


def _child_text(element: ET.Element, *tags: str) -> str:
    """Returns the cleaned text of the first of ``element``'s children named in ``tags`` that has any."""
    for tag in tags:
        child = element.find(tag)
        text = _clean_text("".join(child.itertext())) if child is not None else ""
        if text:
            return text
    return ""


def _atom_link(entry: ET.Element) -> str:
    """Returns the href of an Atom entry's alternate link, or of its first link; empty if it has none."""
    links = entry.findall(f"{ATOM_NAMESPACE}link")
    for link in links:
        if link.get("rel", "alternate") == "alternate" and link.get("href"):
            return link.get("href", "")
    return next((link.get("href", "") for link in links if link.get("href")), "")


def parse_feed(document: bytes) -> list[_Entry]:
    """
    Returns the entries of an RSS 2.0 or Atom document.

    :param document: The raw body fetched from the feed's URL.
    :raises NotAFeedError: If the document isn't well-formed XML or isn't an RSS or Atom feed.
    """
    if b"<!DOCTYPE" in document.upper() or b"<!ENTITY" in document.upper():
        raise NotAFeedError("The URL doesn't return an RSS or Atom feed: DOCTYPE declarations aren't accepted.")
    try:
        root = ET.fromstring(document)
    except ET.ParseError as error:
        raise NotAFeedError("The URL doesn't return an RSS or Atom feed: the document isn't valid XML.") from error
    if root.tag == "rss":
        return [
            _Entry(
                title=_child_text(item, "title"),
                url=_child_text(item, "link"),
                summary=_child_text(item, "description"),
            )
            for item in root.iterfind("./channel/item")
        ]
    if root.tag == f"{ATOM_NAMESPACE}feed":
        return [
            _Entry(
                title=_child_text(entry, f"{ATOM_NAMESPACE}title"),
                url=_atom_link(entry),
                summary=_child_text(entry, f"{ATOM_NAMESPACE}summary", f"{ATOM_NAMESPACE}content"),
            )
            for entry in root.iterfind(f"{ATOM_NAMESPACE}entry")
        ]
    raise NotAFeedError("The URL doesn't return an RSS or Atom feed: its root element is neither rss nor feed.")


def _trim_summary(summary: str) -> str:
    """Returns ``summary`` cut to ``SUMMARY_MAX_LENGTH`` characters, ending in an ellipsis when it was cut."""
    if len(summary) <= SUMMARY_MAX_LENGTH:
        return summary
    return summary[: SUMMARY_MAX_LENGTH - 1].rstrip() + "…"


class FeedSpider(Spider):
    """
    Returns the entries of an RSS 2.0 or Atom feed, optionally filtered by keywords.

    Config:

    - ``include``: comma-separated keywords; an entry is kept if any of them matches.
    - ``include_in``: which fields ``include`` is matched against: ``title``, ``summary`` or
      ``title and summary`` (the default).
    - ``exclude``: comma-separated keywords; an entry is dropped if any of them matches its title or summary.

    Matching is whole-word and case-insensitive.
    """

    item_fields = ("title", "url", "summary")
    config_fields = (
        ConfigField(key="include", label="Include keywords", help_text="Comma-separated; keep entries matching any."),
        ConfigField(
            key="include_in",
            label="Match include keywords in",
            choices=(INCLUDE_IN_BOTH, INCLUDE_IN_TITLE, INCLUDE_IN_SUMMARY),
            default=INCLUDE_IN_BOTH,
        ),
        ConfigField(
            key="exclude",
            label="Exclude keywords",
            help_text="Comma-separated; drop entries whose title or summary matches any.",
        ),
    )

    @property
    def name(self) -> str:
        return "feed"

    def run(self, max_pages: int | None = None, should_stop: Callable[[], bool] | None = None) -> list[SpiderItem]:
        """
        Returns the feed's entries that pass the keyword filters, as Items with ``title``, ``url`` and ``summary``.

        :param max_pages: Ignored: a feed is a single request.
        :param should_stop: Ignored: a feed is a single request.
        :raises NotAFeedError: If the URL doesn't return an RSS or Atom feed.
        """
        entries = parse_feed(http.fetch_url(self.url))
        return [
            {"title": entry.title, "url": entry.url, "summary": _trim_summary(entry.summary)}
            for entry in entries
            if self._passes_filters(entry)
        ]

    def _passes_filters(self, entry: _Entry) -> bool:
        """Returns whether ``entry`` matches an include keyword (if any are set) and no exclude keyword."""
        include = parse_keywords(self.config.get("include"))
        exclude = parse_keywords(self.config.get("exclude"))
        include_in = self.config.get("include_in", INCLUDE_IN_BOTH)
        searched = {
            INCLUDE_IN_TITLE: entry.title,
            INCLUDE_IN_SUMMARY: entry.summary,
        }.get(include_in, f"{entry.title}\n{entry.summary}")
        both = f"{entry.title}\n{entry.summary}"
        if include and not any(matches_keyword(word, searched) for word in include):
            return False
        return not any(matches_keyword(word, both) for word in exclude)
