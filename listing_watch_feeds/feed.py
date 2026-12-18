"""
The feed Spider: reads an RSS 2.0 or Atom feed and returns its entries as Items.
"""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass

import bs4
from listing_watch.config_field import ConfigField
from listing_watch.spiders import Spider, SpiderItem

from listing_watch_feeds import http

SUMMARY_MAX_LENGTH = 300
ATOM_NAMESPACE = "{http://www.w3.org/2005/Atom}"
# The setting's values are stored in Queries, so they keep the names the private Spiders repo gave them.
INCLUDE_IN_TITLE = "title"
INCLUDE_IN_TITLE_AND_DESCRIPTION = "title and description"


class NotAFeedError(ValueError):
    """Raised when a document read from a URL isn't an RSS or Atom feed."""


@dataclass(frozen=True)
class _Entry:
    """One feed entry: its title, its link, and its description as the feed gives it (usually HTML)."""

    title: str
    url: str
    description: str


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


def clean_text(raw: str | None) -> str:
    """
    Returns ``raw`` as plain text: HTML tags removed, entities decoded and whitespace collapsed; empty when
    ``raw`` is ``None``.

    Entities are decoded a second time after the markup is parsed, because feeds often escape HTML twice.
    Items are deduplicated by their content, so this must keep giving the same text for the same input:
    it matches what the feed Spider produced in the private Spiders repo.
    """
    text = bs4.BeautifulSoup(raw or "", "html.parser").get_text(" ")
    return " ".join(html.unescape(text).split())


def _atom_content(entry: ET.Element) -> str:
    """
    Returns an Atom entry's summary, or its content when the summary is empty, as markup; empty if it has neither.

    Text summaries hold escaped HTML, read as is. An XHTML summary holds child elements instead, so its text is
    read from them.
    """
    for tag_name in (f"{ATOM_NAMESPACE}summary", f"{ATOM_NAMESPACE}content"):
        child = entry.find(tag_name)
        if child is None:
            continue
        text = child.text if child.text and child.text.strip() else "".join(child.itertext())
        if text.strip():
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
                title=(item.findtext("title") or "").strip(),
                url=(item.findtext("link") or "").strip(),
                description=item.findtext("description") or "",
            )
            for item in root.iter("item")
        ]
    if root.tag == f"{ATOM_NAMESPACE}feed":
        return [
            _Entry(
                title=(entry.findtext(f"{ATOM_NAMESPACE}title") or "").strip(),
                url=_atom_link(entry).strip(),
                description=_atom_content(entry),
            )
            for entry in root.iter(f"{ATOM_NAMESPACE}entry")
        ]
    raise NotAFeedError("The URL doesn't return an RSS or Atom feed: its root element is neither rss nor feed.")


def trim_summary(summary: str) -> str:
    """
    Returns ``summary`` unchanged when it fits in ``SUMMARY_MAX_LENGTH`` characters; otherwise its first
    ``SUMMARY_MAX_LENGTH`` characters cut back to the last whole word, followed by an ellipsis.

    Items are deduplicated by their content, so the cut must stay where the private Spiders repo's feed Spider
    put it.
    """
    if len(summary) <= SUMMARY_MAX_LENGTH:
        return summary
    return summary[:SUMMARY_MAX_LENGTH].rsplit(" ", 1)[0] + "…"


class FeedSpider(Spider):
    """
    Returns the entries of an RSS 2.0 or Atom feed, optionally filtered by keywords.

    Config:

    - ``include``: comma-separated keywords; an entry is kept if any of them matches.
    - ``include_in``: where ``include`` is matched: ``title`` (the default) or ``title and description``.
    - ``exclude``: comma-separated keywords; an entry is dropped if any of them matches its title.

    Matching is whole-word and case-insensitive. Entries without a title or a link are skipped.
    """

    item_fields = ("title", "url", "summary")
    config_fields = (
        ConfigField(
            key="include",
            label="Include keywords",
            help_text="Comma-separated. Keep only entries that mention one of these. Blank keeps everything.",
        ),
        ConfigField(
            key="include_in",
            label="Include keywords match",
            help_text="Where Include keywords are looked for. Descriptions mention many technologies in passing, "
            "so the title alone is stricter; feeds with uninformative titles need the description.",
            choices=(INCLUDE_IN_TITLE, INCLUDE_IN_TITLE_AND_DESCRIPTION),
            default=INCLUDE_IN_TITLE,
        ),
        ConfigField(
            key="exclude",
            label="Exclude keywords",
            help_text="Comma-separated. Drop entries whose title mentions any of these.",
        ),
    )

    @property
    def name(self) -> str:
        """Returns the Spider's name, ``feed``, as Queries refer to it."""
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
            {"title": entry.title, "url": entry.url, "summary": trim_summary(clean_text(entry.description))}
            for entry in entries
            if entry.title and entry.url and self._passes_filters(entry)
        ]

    def _passes_filters(self, entry: _Entry) -> bool:
        """
        Returns whether ``entry`` matches an include keyword (if any are set) and its title no exclude keyword.

        Include keywords are looked for in the description as the feed gives it, markup included, as the private
        Spiders repo's feed Spider did, so a Query keeps matching the same entries.
        """
        include = parse_keywords(self.config.get("include"))
        exclude = parse_keywords(self.config.get("exclude"))
        if self.config.get("include_in", INCLUDE_IN_TITLE) == INCLUDE_IN_TITLE:
            searched = entry.title
        else:
            searched = f"{entry.title}\n{entry.description}"
        if include and not any(matches_keyword(word, searched) for word in include):
            return False
        return not any(matches_keyword(word, entry.title) for word in exclude)
