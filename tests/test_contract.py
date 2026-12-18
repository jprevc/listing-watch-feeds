"""
Checks the Plugin against the Core's Plugin contract.
"""

from __future__ import annotations

from importlib.metadata import entry_points

from listing_watch.contract import check_plugin


def test_plugin_satisfies_the_core_contract() -> None:
    check_plugin("listing-watch-feeds")


def test_registered_spider_names_are_exactly_feed_hn_whoishiring_and_job_board() -> None:
    names = sorted(
        entry_point.name
        for entry_point in entry_points(group="listing_watch.spiders")
        if entry_point.dist and entry_point.dist.name == "listing-watch-feeds"
    )
    assert names == ["feed", "hn_whoishiring", "job_board"]
