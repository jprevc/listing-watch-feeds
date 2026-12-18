"""
The job-board Spider: reads a company's open roles from the public posting API of Ashby, Greenhouse or Lever.
"""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from listing_watch.config_field import ConfigField
from listing_watch.spiders import Spider, SpiderItem

from listing_watch_feeds import http
from listing_watch_feeds.feed import matches_keyword, parse_keywords

PROVIDER_ASHBY = "ashby"
PROVIDER_GREENHOUSE = "greenhouse"
PROVIDER_LEVER = "lever"
LOCATION_SEPARATOR = ", "


class UnexpectedJobBoardError(ValueError):
    """Raised when a job board's response doesn't have the shape its provider documents."""


@dataclass(frozen=True)
class Posting:
    """
    One open role, as every provider reader returns it.

    Fields: ``title``; ``url``, the posting's public page; ``locations``, its primary location first;
    ``team``, empty when the provider gives none; ``compensation``, a summary, empty when none is published.
    """

    title: str
    url: str
    locations: tuple[str, ...]
    team: str = ""
    compensation: str = ""


def build_api_url(provider: str, board: str) -> str:
    """
    Returns the public posting API URL of ``board`` on ``provider``.

    :param provider: ``ashby``, ``greenhouse`` or ``lever``.
    :param board: The company's board name on that provider.
    :raises ValueError: If the provider is unknown or the board name is blank.
    """
    if not board.strip():
        raise ValueError("A board name is required.")
    name = urllib.parse.quote(board.strip(), safe="")
    urls = {
        PROVIDER_ASHBY: f"https://api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=true",
        PROVIDER_GREENHOUSE: f"https://boards-api.greenhouse.io/v1/boards/{name}/jobs?content=true",
        PROVIDER_LEVER: f"https://api.lever.co/v0/postings/{name}?mode=json",
    }
    if provider not in urls:
        raise ValueError(f"Unknown provider {provider!r}: choose one of {', '.join(urls)}.")
    return urls[provider]


def _read_text(value: Any, *, required: bool = False) -> str:  # Any: parsed JSON, not yet validated
    """Returns ``value`` stripped if a string, else ``""``; raises ``KeyError`` when ``required`` and empty."""
    text = value.strip() if isinstance(value, str) else ""
    if required and not text:
        raise KeyError("missing text")
    return text


def _unique_locations(locations: Sequence[str]) -> tuple[str, ...]:
    """Returns the non-blank ``locations`` in order, without repeats."""
    return tuple(dict.fromkeys(location for location in locations if location))


def _read_ashby(data: Any) -> list[Posting]:  # Any: parsed JSON, not yet validated
    """
    Returns the postings of an Ashby job-board response.

    :param data: The parsed JSON. :raises KeyError, TypeError, AttributeError: when its shape is unexpected.
    """
    postings = []
    for job in data["jobs"]:
        if job.get("isListed") is False:
            continue
        secondary = [_read_text(entry.get("location")) for entry in job.get("secondaryLocations") or []]
        compensation = job.get("compensation") or {}
        postings.append(
            Posting(
                title=_read_text(job["title"], required=True),
                url=_read_text(job["jobUrl"], required=True),
                locations=_unique_locations([_read_text(job.get("location")), *secondary]),
                team=_read_text(job.get("team")) or _read_text(job.get("department")),
                compensation=_read_text(compensation.get("scrapeableCompensationSalarySummary"))
                or _read_text(compensation.get("compensationTierSummary")),
            )
        )
    return postings


def _read_greenhouse(data: Any) -> list[Posting]:  # Any: parsed JSON, not yet validated
    """
    Returns the postings of a Greenhouse job-board response.

    :param data: The parsed JSON. :raises KeyError, TypeError, AttributeError: when its shape is unexpected.
    """
    postings = []
    for job in data["jobs"]:
        departments = job.get("departments") or []
        postings.append(
            Posting(
                title=_read_text(job["title"], required=True),
                url=_read_text(job["absolute_url"], required=True),
                locations=_unique_locations([_read_text((job.get("location") or {}).get("name"))]),
                team=_read_text(departments[0].get("name")) if departments else "",
            )
        )
    return postings


def _lever_compensation(salary_range: Mapping[str, Any] | None) -> str:
    """Returns a summary such as ``"USD 90000-120000 per-year-salary"`` of a Lever ``salaryRange``, or ``""``."""
    if not salary_range or salary_range.get("min") is None or salary_range.get("max") is None:
        return ""
    parts = [_read_text(salary_range.get("currency")), f"{salary_range['min']}-{salary_range['max']}"]
    parts.append(_read_text(salary_range.get("interval")))
    return " ".join(part for part in parts if part)


def _read_lever(data: Any) -> list[Posting]:  # Any: parsed JSON, not yet validated
    """
    Returns the postings of a Lever postings response.

    :param data: The parsed JSON. :raises KeyError, TypeError, AttributeError: when its shape is unexpected.
    """
    if not isinstance(data, list):
        raise TypeError("expected a list")
    postings = []
    for job in data:
        categories = job.get("categories") or {}
        postings.append(
            Posting(
                title=_read_text(job["text"], required=True),
                url=_read_text(job["hostedUrl"], required=True),
                locations=_unique_locations(
                    [_read_text(categories.get("location")), *map(_read_text, categories.get("allLocations") or [])]
                ),
                team=_read_text(categories.get("team")) or _read_text(categories.get("department")),
                compensation=_read_text(job.get("salaryDescriptionPlain"))
                or _lever_compensation(job.get("salaryRange")),
            )
        )
    return postings


READERS: Mapping[str, Callable[[Any], list[Posting]]] = {
    PROVIDER_ASHBY: _read_ashby,
    PROVIDER_GREENHOUSE: _read_greenhouse,
    PROVIDER_LEVER: _read_lever,
}


def read_postings(provider: str, board: str, document: bytes) -> list[Posting]:
    """
    Returns the postings in a provider's response; an empty board gives an empty list.

    :param provider: ``ashby``, ``greenhouse`` or ``lever``.
    :param board: The board name, used in error messages.
    :param document: The raw body fetched from the provider's API.
    :raises UnexpectedJobBoardError: If the body isn't JSON of the shape the provider documents.
    """
    try:
        return READERS[provider](json.loads(document))
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise UnexpectedJobBoardError(
            f"The {provider} board {board!r} returned an unexpected response ({type(error).__name__}: {error})."
        ) from error


class JobBoardSpider(Spider):
    """
    Returns a company's open roles from its Ashby, Greenhouse or Lever public posting API.

    Config:

    - ``provider``: ``ashby``, ``greenhouse`` or ``lever``.
    - ``board``: the company's board name on that provider.
    - ``title_keywords``: comma-separated; a role is kept only if its title matches one as a whole word,
      ignoring case. Blank keeps all.
    - ``locations``: comma-separated; a role is kept only if one of its locations contains one of these,
      ignoring case. Blank keeps all.

    The Query's URL is the careers page for people to click; it isn't fetched.
    """

    item_fields = ("title", "url", "company", "location", "team", "compensation")
    config_fields = (
        ConfigField(
            key="provider",
            label="Provider",
            choices=(PROVIDER_ASHBY, PROVIDER_GREENHOUSE, PROVIDER_LEVER),
            default=PROVIDER_ASHBY,
        ),
        ConfigField(key="board", label="Board name", help_text="The company's board name, such as gitlab."),
        ConfigField(
            key="title_keywords", label="Title keywords", help_text="Comma-separated; keep roles matching any."
        ),
        ConfigField(
            key="locations",
            label="Locations",
            help_text="Comma-separated, such as Slovenia, EMEA, Remote; keep roles in any.",
        ),
    )

    @property
    def name(self) -> str:
        """Returns the Spider's name, ``job_board``, as Queries refer to it."""
        return "job_board"

    def run(self, max_pages: int | None = None, should_stop: Callable[[], bool] | None = None) -> list[SpiderItem]:
        """
        Returns the board's roles that pass the filters, as Items.

        :param max_pages: Ignored: a board is a single request.
        :param should_stop: Ignored: a board is a single request.
        :raises UnexpectedJobBoardError: If the response doesn't have the provider's documented shape.
        :raises ValueError: If the provider or board is missing or unknown.
        """
        provider = str(self.config.get("provider") or "")
        board = str(self.config.get("board") or "")
        document = http.fetch_url(build_api_url(provider, board))
        keywords = parse_keywords(self.config.get("title_keywords"))
        locations = parse_keywords(self.config.get("locations"))
        return [
            {
                "title": posting.title,
                "url": posting.url,
                "company": board.strip(),
                "location": LOCATION_SEPARATOR.join(posting.locations),
                "team": posting.team,
                "compensation": posting.compensation,
            }
            for posting in read_postings(provider, board, document)
            if _passes_filters(posting, keywords, locations)
        ]


def _passes_filters(posting: Posting, keywords: Sequence[str], locations: Sequence[str]) -> bool:
    """Returns whether the title matches a keyword and a location contains a wanted place; an empty filter passes."""
    if keywords and not any(matches_keyword(word, posting.title) for word in keywords):
        return False
    if not locations:
        return True
    return any(wanted.lower() in location.lower() for wanted in locations for location in posting.locations)
