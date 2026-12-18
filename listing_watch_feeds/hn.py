"""
The Hacker News "Who is hiring?" Spider: reads the latest monthly thread from HN's official search API.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Callable
from typing import Any

from listing_watch.config_field import ConfigField
from listing_watch.spiders import Spider, SpiderItem

from listing_watch_feeds import http
from listing_watch_feeds.feed import clean_text, matches_keyword, parse_keywords, trim_summary

THREADS_URL = "https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring&hitsPerPage=5"
COMMENTS_URL = (
    "https://hn.algolia.com/api/v1/search?tags=comment,story_{story_id}"
    "&numericFilters=parent_id={story_id}&hitsPerPage=1000"
)
ITEM_URL = "https://news.ycombinator.com/item?id={item_id}"
THREAD_TITLE_PREFIX = "Ask HN: Who is hiring?"
_BREAK_PATTERN = re.compile(r"<\s*(?:p|br)\b[^>]*>", flags=re.IGNORECASE)
_TAG_PATTERN = re.compile(r"<[^>]+>")


def _plain_lines(comment_html: str | None) -> list[str]:
    """Returns the non-blank lines of a comment's HTML as plain text; paragraphs and ``<br>`` start new lines."""
    text = _TAG_PATTERN.sub(" ", _BREAK_PATTERN.sub("\n", comment_html or ""))
    lines = (" ".join(html.unescape(line).split()) for line in text.split("\n"))
    return [line for line in lines if line]


def _search_hits(body: bytes) -> list[dict[str, Any]]:
    """Returns the ``hits`` of an Algolia response body."""
    hits_payload = json.loads(body).get("hits", [])
    return [search_hit for search_hit in hits_payload if isinstance(search_hit, dict)]


class HnWhoIsHiringSpider(Spider):
    """
    Returns the job posts of the latest "Ask HN: Who is hiring?" thread, optionally filtered by keywords.

    Config:

    - ``include``: comma-separated keywords; a post is kept if any of them matches.
    - ``exclude``: comma-separated keywords; a post is dropped if any of them matches.

    Keywords are matched against the whole post, whole-word and case-insensitive. The Query's URL is ignored.
    """

    item_fields = ("title", "url", "summary")
    config_fields = (
        ConfigField(key="include", label="Include keywords", help_text="Comma-separated; keep posts matching any."),
        ConfigField(
            key="exclude",
            label="Exclude keywords",
            help_text="Comma-separated; drop posts matching any.",
        ),
    )

    @property
    def name(self) -> str:
        """Returns the Spider's name, ``hn_whoishiring``, as Queries refer to it."""
        return "hn_whoishiring"

    def run(self, max_pages: int | None = None, should_stop: Callable[[], bool] | None = None) -> list[SpiderItem]:
        """
        Returns the latest thread's top-level posts that pass the keyword filters, as Items.

        :param max_pages: Ignored: the thread is read in one request.
        :param should_stop: Ignored: the thread is read in one request.
        """
        story_id = self._latest_story_id()
        if story_id is None:
            return []
        include = parse_keywords(self.config.get("include"))
        exclude = parse_keywords(self.config.get("exclude"))
        items: list[SpiderItem] = []
        for search_hit in _search_hits(http.fetch_url(COMMENTS_URL.format(story_id=story_id))):
            if str(search_hit.get("parent_id")) != story_id:
                continue
            lines = _plain_lines(search_hit.get("comment_text"))
            if not lines:
                continue
            post = "\n".join(lines)
            if include and not any(matches_keyword(word, post) for word in include):
                continue
            if any(matches_keyword(word, post) for word in exclude):
                continue
            items.append(
                {
                    "title": lines[0],
                    "url": ITEM_URL.format(item_id=search_hit.get("objectID")),
                    "summary": trim_summary(clean_text(" ".join(lines))),
                }
            )
        return items

    @staticmethod
    def _latest_story_id() -> str | None:
        """Returns the id of the newest "Who is hiring?" thread among the account's latest stories, if any."""
        for search_hit in _search_hits(http.fetch_url(THREADS_URL)):
            if str(search_hit.get("title", "")).startswith(THREAD_TITLE_PREFIX) and search_hit.get("objectID"):
                return str(search_hit["objectID"])
        return None
