"""
Tests for the job-board Spider, against synthetic provider JSON and a faked fetch.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from listing_watch_feeds import job_board
from listing_watch_feeds.job_board import JobBoardSpider, UnexpectedJobBoardError, build_api_url


def _ashby() -> dict[str, Any]:
    return {
        "jobs": [
            {
                "title": "Python Engineer",
                "location": "Ljubljana, Slovenia",
                "secondaryLocations": [{"location": "Berlin, Germany"}, {"location": "Remote EMEA"}],
                "team": "Platform",
                "jobUrl": "https://jobs.example.test/acme/1",
                "compensation": {"compensationTierSummary": "EUR 80K - 100K"},
            },
            {"title": "Designer", "location": "Austin, USA", "jobUrl": "https://jobs.example.test/acme/2"},
        ]
    }


def _greenhouse() -> dict[str, Any]:
    return {
        "jobs": [
            {
                "title": "Go Developer",
                "absolute_url": "https://boards.example.test/acme/1",
                "location": {"name": "Remote - Europe"},
                "departments": [{"name": "Backend"}],
            },
            {"title": "Recruiter", "absolute_url": "https://boards.example.test/acme/2", "location": {"name": "NYC"}},
        ]
    }


def _lever() -> list[dict[str, Any]]:
    return [
        {
            "text": "Data Scientist",
            "hostedUrl": "https://lever.example.test/acme/1",
            "categories": {"location": "London", "allLocations": ["London", "Dublin"], "team": "Data"},
            "salaryRange": {"currency": "GBP", "min": 70000, "max": 90000, "interval": "per-year-salary"},
        },
        {"text": "Office Manager", "hostedUrl": "https://lever.example.test/acme/2", "categories": {}},
    ]


BODIES = {"ashby": _ashby(), "greenhouse": _greenhouse(), "lever": _lever()}
EMPTY = {"ashby": {"jobs": []}, "greenhouse": {"jobs": []}, "lever": []}
BAD = {"ashby": {"results": []}, "greenhouse": [], "lever": {"jobs": []}}


def _run_spider(provider: str, body: object, monkeypatch: pytest.MonkeyPatch, **config: str) -> list[dict[str, str]]:
    monkeypatch.setattr(job_board.http, "fetch_url", lambda url: json.dumps(body).encode())
    spider = JobBoardSpider(
        "q", "https://example.test/careers", config={"provider": provider, "board": "acme", **config}
    )
    return spider.run()


def test_ashby_posting_becomes_item(monkeypatch: pytest.MonkeyPatch) -> None:
    items = _run_spider("ashby", BODIES["ashby"], monkeypatch, title_keywords="python")
    assert items == [
        {
            "title": "Python Engineer",
            "url": "https://jobs.example.test/acme/1",
            "company": "acme",
            "location": "Ljubljana, Slovenia, Berlin, Germany, Remote EMEA",
            "team": "Platform",
            "compensation": "EUR 80K - 100K",
        }
    ]


def test_greenhouse_posting_becomes_item(monkeypatch: pytest.MonkeyPatch) -> None:
    items = _run_spider("greenhouse", BODIES["greenhouse"], monkeypatch, title_keywords="go")
    assert items == [
        {
            "title": "Go Developer",
            "url": "https://boards.example.test/acme/1",
            "company": "acme",
            "location": "Remote - Europe",
            "team": "Backend",
            "compensation": "",
        }
    ]


def test_lever_posting_becomes_item(monkeypatch: pytest.MonkeyPatch) -> None:
    items = _run_spider("lever", BODIES["lever"], monkeypatch, title_keywords="data scientist")
    assert items == [
        {
            "title": "Data Scientist",
            "url": "https://lever.example.test/acme/1",
            "company": "acme",
            "location": "London, Dublin",
            "team": "Data",
            "compensation": "GBP 70000-90000 per-year-salary",
        }
    ]


@pytest.mark.parametrize("provider", ["ashby", "greenhouse", "lever"])
def test_blank_filters_keep_all(provider: str, monkeypatch: pytest.MonkeyPatch) -> None:
    assert len(_run_spider(provider, BODIES[provider], monkeypatch)) == 2


def test_missing_optional_fields_are_blank(monkeypatch: pytest.MonkeyPatch) -> None:
    items = _run_spider("ashby", BODIES["ashby"], monkeypatch, title_keywords="designer")
    assert items[0]["team"] == ""
    assert items[0]["compensation"] == ""


def test_title_keywords_are_whole_word_and_case_insensitive(monkeypatch: pytest.MonkeyPatch) -> None:
    assert (
        _run_spider("greenhouse", BODIES["greenhouse"], monkeypatch, title_keywords="GO, nothing")[0]["title"]
        == "Go Developer"
    )
    assert _run_spider("greenhouse", BODIES["greenhouse"], monkeypatch, title_keywords="Dev") == []


def test_locations_match_a_secondary_location(monkeypatch: pytest.MonkeyPatch) -> None:
    items = _run_spider("ashby", BODIES["ashby"], monkeypatch, locations="germany")
    assert [item["title"] for item in items] == ["Python Engineer"]


def test_locations_match_primary_and_exclude_others(monkeypatch: pytest.MonkeyPatch) -> None:
    items = _run_spider("lever", BODIES["lever"], monkeypatch, locations="Slovenia, Dublin")
    assert [item["title"] for item in items] == ["Data Scientist"]


@pytest.mark.parametrize("provider", ["ashby", "greenhouse", "lever"])
def test_empty_board_returns_no_items(provider: str, monkeypatch: pytest.MonkeyPatch) -> None:
    assert _run_spider(provider, EMPTY[provider], monkeypatch) == []


@pytest.mark.parametrize("provider", ["ashby", "greenhouse", "lever"])
def test_unexpected_shape_names_provider_and_board(provider: str, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(UnexpectedJobBoardError, match=rf"{provider} board 'acme'"):
        _run_spider(provider, BAD[provider], monkeypatch)


def test_non_json_body_is_an_unexpected_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(job_board.http, "fetch_url", lambda url: b"<html>")
    with pytest.raises(UnexpectedJobBoardError, match="lever board 'acme'"):
        JobBoardSpider("q", "https://example.test", config={"provider": "lever", "board": "acme"}).run()


def test_posting_missing_its_title_is_an_unexpected_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(UnexpectedJobBoardError):
        _run_spider("lever", [{"hostedUrl": "https://x.test/1"}], monkeypatch)


def test_api_urls() -> None:
    assert build_api_url("ashby", "n8n") == "https://api.ashbyhq.com/posting-api/job-board/n8n?includeCompensation=true"
    assert (
        build_api_url("greenhouse", "gitlab") == "https://boards-api.greenhouse.io/v1/boards/gitlab/jobs?content=true"
    )
    assert build_api_url("lever", "a b") == "https://api.lever.co/v0/postings/a%20b?mode=json"


def test_unknown_provider_and_blank_board_are_errors() -> None:
    with pytest.raises(ValueError, match="Unknown provider"):
        build_api_url("workable", "acme")
    with pytest.raises(ValueError, match="board name"):
        build_api_url("lever", " ")
