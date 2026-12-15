# Listing Watch Feeds

[![Tests](https://github.com/jprevc/listing-watch-feeds/actions/workflows/main.yml/badge.svg)](https://github.com/jprevc/listing-watch-feeds/actions/workflows/main.yml)

A [Listing Watch](https://github.com/jprevc/listing-watch) Plugin with Spiders that read data sites publish for programs to read, rather than scraping their pages:

- **Feeds** (planned): any RSS 2.0 or Atom feed, such as a job board's, with include and exclude keyword filters.
- **Job boards** (planned): a company's open roles from its applicant-tracking system's public posting API (Ashby, Greenhouse, Lever), filtered by title keywords and location. Watch the careers pages of the companies you'd like to work for and get a notification when a matching role opens.

Install it next to the Core and its Spiders appear in the Query form.

## Development

    uv sync
    uv run pytest
    uv run ruff check . && uv run mypy . && uv run pylint listing_watch_feeds tests

Issues go through the [software factory](https://github.com/jprevc/software-factory): an issue labelled `ready-for-agent` comes back as a pull request.

## License

[MIT](LICENSE.txt)
