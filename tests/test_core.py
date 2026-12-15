"""
Checks that the Core this Plugin builds on is installed with the Spider interface the Plugin implements.
"""

from __future__ import annotations

import inspect

from listing_watch.spiders import REQUIRED_ITEM_FIELDS, Spider


def test_core_provides_the_spider_interface() -> None:
    assert inspect.isabstract(Spider)
    assert REQUIRED_ITEM_FIELDS == ("title", "url")
